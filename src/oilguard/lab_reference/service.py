from collections import defaultdict
from dataclasses import replace

from ..settings import MODE
from ..covariance_screen.contracts import FittedModel
from ..covariance_screen.service import estimate, fit_model, outcome_for
from ..gas_signature.contracts import Prepared
from ..gas_signature.service import fit, prepare_all
from .calibration import fit_adjustment
from .contracts import Adjustment, Block, Validation, ValidationPoint
from .metrics import classification, regression


QUANTITIES = {'regression', 'time', 'rate'}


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


def shadow_predictions(trained: tuple[Prepared, ...]) -> list[ValidationPoint]:
    tickets = [row.record for row in trained]
    end = max(ticket.day for ticket in tickets)+1
    folds = ((31,43),(43,54),(54,end))
    points = []
    for start,stop in folds:
        history=tuple(ticket for ticket in tickets if ticket.day<start and ticket.received<start
                      and ticket.outcome_day is not None and ticket.outcome_day<start)
        validation=tuple(ticket for ticket in tickets if start<=ticket.day<stop and ticket.received<stop)
        if len(history)<24 or not validation:
            continue
        profile=fit(history)
        evidence=fit_model(prepare_all(profile,history),profile)
        points.extend(valid_points(evidence,prepare_all(profile,validation)))
    return points


def backcheck(model: FittedModel, calibration: tuple[Prepared, ...], holdout: tuple[Prepared, ...],
              trained: tuple[Prepared, ...] = ()) -> Validation:
    cal_points = valid_points(model, calibration)
    positive = sum(point.observed for point in cal_points)
    calibration_origin = 'assigned_window'
    extra = []
    if trained and (positive == 0 or positive == len(cal_points)):
        extra = shadow_predictions(trained)
        transfer = fit_adjustment(extra,False,False)
        if transfer.buckets and transfer.name != '历史异常百分位':
            adjusted = replace(transfer,name='训练期前向回放校准')
            calibration_origin = 'rolling_training_windows'
        else:
            total = len(extra)+len(cal_points)
            conservative_prior = (sum(row.observed for row in extra)+positive+1)/(total+2)
            adjusted = Adjustment('样本不足，采用历史先验',(Block(50.,1,conservative_prior),),0.,total,False)
            calibration_origin = 'historical_prior'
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
                      calibration_origin,len(cal_points),tuple(point.key for point in extra))
