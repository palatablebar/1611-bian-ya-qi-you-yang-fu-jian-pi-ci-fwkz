from collections import defaultdict
from dataclasses import replace

from ..settings import MODE
from ..covariance_screen.contracts import FittedModel
from ..covariance_screen.service import estimate, fit_model, outcome_for
from ..gas_signature.contracts import Prepared
from ..gas_signature.service import fit, prepare_all
from .calibration import fit_adjustment
from .contracts import Adjustment, Block, RegionalAdjustment, Validation, ValidationPoint
from .metrics import classification, regression


QUANTITIES = {'regression', 'time', 'rate'}

# 片区独立校准的最低证据门槛：样本量、阳性数、可比较的前向评估点与折数。
REGION_MIN_SAMPLES = 15
REGION_MIN_POSITIVES = 2
REGION_MIN_FORWARD = 6
REGION_MIN_EARLIER = 2


def usable(adjustment: Adjustment) -> bool:
    return (not adjustment.native_scale and adjustment.name == '留窗单调概率校准'
            and len(adjustment.buckets) >= 2)


def valid_points(model: FittedModel, signals: tuple[Prepared, ...]) -> list[ValidationPoint]:
    results = []
    for signal in signals:
        if not signal.can_score():
            continue
        record = signal.record
        observed = outcome_for(signal)
        is_confirmed = observed is not None
        if MODE == 'time' and not is_confirmed:
            observed = record.target
        if observed is not None:
            results.append(ValidationPoint(record.key,record.region,record.day,estimate(model,signal),
                                           observed,is_confirmed))
    return results


def causal(tickets: tuple, stop: int) -> tuple:
    """剔除截止日之后才可见的复检结果，迟到回报不得参与该折的前向回放。"""
    return tuple(ticket for ticket in tickets
                 if ticket.outcome_day is not None and ticket.outcome_day < stop)


def shadow_predictions(trained: tuple[Prepared, ...]) -> tuple[list[ValidationPoint], list[str]]:
    tagged, excluded = fold_scores(trained)
    return [point for _, point in tagged], excluded


def fold_scores(trained: tuple[Prepared, ...]) -> tuple[list[tuple[int, ValidationPoint]], list[str]]:
    """按折保存前向回放点；每折只用该折截止日前可见的复检结果，迟到回报留到后续窗口。"""
    tickets = [row.record for row in trained]
    end = max(ticket.day for ticket in tickets)+1
    folds = ((31,43),(43,54),(54,end))
    tagged: list[tuple[int, ValidationPoint]] = []
    excluded: list[str] = []
    for index,(start,stop) in enumerate(folds):
        history=tuple(ticket for ticket in tickets if ticket.day<start and ticket.received<start
                      and ticket.outcome_day is not None and ticket.outcome_day<start)
        window=tuple(ticket for ticket in tickets if start<=ticket.day<stop and ticket.received<stop)
        visible=causal(window,stop)
        excluded.extend(ticket.key for ticket in window if ticket not in visible)
        if len(history)<24 or not visible:
            continue
        profile=fit(history)
        evidence=fit_model(prepare_all(profile,history),profile)
        tagged.extend((index,point) for point in valid_points(evidence,prepare_all(profile,visible)))
    return tagged, sorted(excluded)


def forward_error(tagged: list[tuple[int, ValidationPoint]],
                  region: str) -> tuple[float | None, float | None, int]:
    """在较早折上拟合，比较片区与统一校准对后续折的平方误差。"""
    local_error = unified_error = 0.0
    count = earlier = 0
    folds = sorted({index for index, _ in tagged})
    for position, fold in enumerate(folds):
        past = [point for index, point in tagged if index < fold]
        if position < REGION_MIN_EARLIER or not past:
            continue
        local = fit_adjustment([point for point in past if point.region == region],False,False)
        pooled = fit_adjustment(past,False,False)
        test = [point for index, point in tagged if index == fold and point.region == region]
        if not (usable(local) and usable(pooled) and test):
            continue
        local_error += sum((local.apply(point.estimate)-point.observed)**2 for point in test)
        unified_error += sum((pooled.apply(point.estimate)-point.observed)**2 for point in test)
        count += len(test)
        earlier += 1
    if count < REGION_MIN_FORWARD or earlier < 1:
        return None, None, count
    return local_error/count, unified_error/count, count


def regional_adjustments(tagged: list[tuple[int, ValidationPoint]],
                         unified: Adjustment) -> tuple[RegionalAdjustment, ...]:
    """只有证据充足且前向误差低于统一校准的片区，才让校正后的风险参与派工。"""
    if not tagged:
        return ()
    groups: dict[str, list[ValidationPoint]] = defaultdict(list)
    for _, point in tagged:
        groups[point.region].append(point)
    entries = []
    for region, points in sorted(groups.items()):
        positives = sum(point.observed for point in points)
        local = fit_adjustment(points,False,False)
        local_error, unified_error, samples = forward_error(tagged,region)
        if len(points) < REGION_MIN_SAMPLES:
            reason = '片区前向回放样本不足'
        elif not REGION_MIN_POSITIVES <= positives < len(points):
            reason = '片区复检结果过于单一，独立校准不稳定'
        elif local_error is None or unified_error is None:
            reason = '片区缺少可比较的前向评估点'
        elif not usable(local):
            reason = '片区校准未形成单调概率分块'
        else:
            reason = ''
        adopted = not reason and local_error < unified_error
        if reason == '' and not adopted:
            reason = '片区前向误差未低于统一校准'
        entries.append(RegionalAdjustment(region,local if adopted else unified,len(points),int(positives),
                                          samples,local_error,unified_error,adopted,reason))
    return tuple(entries)


def backcheck(model: FittedModel, calibration: tuple[Prepared, ...], holdout: tuple[Prepared, ...],
              trained: tuple[Prepared, ...] = ()) -> Validation:
    cal_points = valid_points(model, calibration)
    positive = sum(point.observed for point in cal_points)
    calibration_origin = 'assigned_window'
    extra: list[ValidationPoint] = []
    excluded: list[str] = []
    regional: tuple[RegionalAdjustment, ...] = ()
    if trained and (positive == 0 or positive == len(cal_points)):
        extra, excluded = shadow_predictions(trained)
        transfer = fit_adjustment(extra,False,False)
        if transfer.buckets and transfer.name != '历史异常百分位':
            adjusted = replace(transfer,name='训练期前向回放校准')
            calibration_origin = 'rolling_training_windows'
        else:
            total = len(extra)+len(cal_points)
            conservative_prior = (sum(row.observed for row in extra)+positive+1)/(total+2)
            adjusted = Adjustment('样本不足，采用历史先验',(Block(50.,1,conservative_prior),),0.,total,False)
            calibration_origin = 'historical_prior'
        if transfer.buckets and transfer.name == '留窗单调概率校准' and len(transfer.buckets) >= 2:
            tagged, _ = fold_scores(trained)
            regional = regional_adjustments(tagged,adjusted)
    else:
        adjusted = fit_adjustment(cal_points, MODE in QUANTITIES, MODE == 'classification')
    hold_points = valid_points(model, holdout)

    def metrics(points: list[ValidationPoint]):
        if MODE in QUANTITIES:
            return regression(points,adjusted,model.baseline)
        return classification(points,adjusted,model.baseline,.5)

    cohorts: dict[str,list[ValidationPoint]] = defaultdict(list)
    for point in hold_points:
        cohorts[point.region].append(point)
    per_region = {region: metrics(points) for region, points in sorted(cohorts.items())}
    counts = (('calibration',len(calibration)-len(cal_points)),('holdout',len(holdout)-len(hold_points)))
    return Validation(adjusted,metrics(hold_points),per_region,counts,tuple(hold_points),
                      calibration_origin,len(cal_points),tuple(point.key for point in extra),
                      regional,tuple(excluded))
