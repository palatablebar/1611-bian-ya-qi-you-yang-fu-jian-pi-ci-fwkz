from math import isclose

from oilguard.lab_reference.calibration import conformal_radius,fit_adjustment
from oilguard.lab_reference.contracts import ValidationPoint
from oilguard.lab_reference.metrics import average_precision,classification,confusion,regression
from oilguard.lab_reference.service import forward_error,regional_adjustments,usable


def point(k,score,outcome,confirmed=True,region='站点'):
    return ValidationPoint(str(k),region,k,score,outcome,confirmed)


# TRAP-43
def test_no_positive_average_precision():
    assert average_precision([(.8,0),(.2,0)]) is None
    assert average_precision([]) is None
    assert average_precision([(.6,1),(.3,1)])==1


def test_score_ties_metrics_are_order_invariant():
    scores=[(.7,0),(.9,0),(.7,1),(.4,1)]
    assert average_precision(scores)==average_precision(list(reversed(scores)))
    assert isclose(average_precision(scores),(1/3 + 2/4)/2)


def test_conformal_skips_censored_and_uses_finite_sample_rank():
    evidence = [point(i,i,0) for i in range(1,9)]
    evidence.append(point(9,214,0,False))
    assert conformal_radius(evidence,.82)==8
    band = fit_adjustment(evidence,True,False)
    assert band.samples==8 and band.interval(3)==(0,11)


def test_isotonic_never_inverts_sort_order():
    source=[point(i,i/36, i%4==0 if i<19 else i%4!=0) for i in range(36)]
    curve = fit_adjustment(source,False,True)
    outputs = [curve.apply(i/35) for i in range(36)]
    assert min(outputs)>=0 and max(outputs)<=1
    assert outputs==sorted(outputs)


def test_one_class_residual_has_empirical_fallback():
    source=[point(i,i/2,0) for i in range(20)]
    curve=fit_adjustment(source,False,False)
    assert curve.apply(10)>curve.apply(3)
    measured=classification(source,curve,0.1,.5)
    assert measured['status']=='单一类别' and measured['average_precision'] is None


def test_censoring_report_separates_failed_lower_bound():
    sample=[point(1,5,6),point(2,5,7),point(3,2,10,False)]
    interval=fit_adjustment(sample,True,False)
    metrics=regression(sample,interval,2)
    assert metrics['count']==2 and metrics['right_censored']==1 and metrics['too_short_for_observed_censor']==1
    assert metrics['mae']==1.5 and metrics['baseline_mae']==4.5


def test_threshold_equality_is_selected():
    assert confusion([(.5,1),(.49999,1),(.9,0),(.2,0)],.5)=={'tp':1,'tn':1,'fp':1,'fn':1}


def test_real_replay_has_disjoint_calibration_and_holdout(prepared):
    evidence=prepared.replay.report()
    span=prepared.vintage
    assert evidence['calibration_window_population'] <= len(span.calibration.evaluated)
    assert evidence['calibration_origin'] == 'rolling_training_windows'
    rolling = set(prepared.replay.rolling_keys)
    assert len(rolling) == evidence['calibration_count']
    assert rolling <= {row.key for row in span.train.evaluated}
    assert rolling.isdisjoint(row.key for row in span.holdout.evaluated)
    assert rolling.isdisjoint(row.key for row in span.calibration.evaluated)
    assert evidence['holdout']['count'] <= len(span.holdout.evaluated)
    assert all(span.holdout.lower<=item.day<span.holdout.upper for item in prepared.replay.points)


def test_zero_positive_calibration_uses_causal_scores(prepared):
    from oilguard.gas_signature.service import prepare_all
    from oilguard.lab_reference.service import valid_points
    untouched = prepare_all(prepared.profile,prepared.vintage.calibration.evaluated)
    incoming = valid_points(prepared.fitted,untouched)
    assert incoming and not any(row.observed for row in incoming)
    assert prepared.replay.holdout_metrics['brier'] < prepared.replay.holdout_metrics['baseline_brier']
    assert prepared.replay.holdout_metrics['average_precision']>.7


def test_late_retest_never_enters_earlier_forward_fold(prepared):
    from oilguard.gas_signature.service import prepare_all
    from oilguard.lab_reference.service import fold_scores
    span=prepared.vintage
    tagged,excluded=fold_scores(prepare_all(prepared.profile,span.train.evaluated))
    rows=span.train.evaluated
    assert excluded and set(excluded) <= {row.key for row in rows}
    assert not (set(excluded) & {point.key for _,point in tagged})
    end=max(row.day for row in rows)+1
    expected=set()
    for start,stop in ((31,43),(43,54),(54,end)):
        for row in rows:
            if start<=row.day<stop and row.received<stop \
               and (row.outcome_day is None or row.outcome_day>=stop):
                expected.add(row.key)
    assert set(excluded) == expected
    scored={point.key:point for _,point in tagged}
    end=max(row.day for row in rows)+1
    windows: dict[str,tuple[int,int]] = {}
    for start,stop in ((31,43),(43,54),(54,end)):
        for row in rows:
            if start<=row.day<stop and row.received<stop:
                windows.setdefault(row.key,(start,stop))
    for signal in prepare_all(prepared.profile,rows):
        row=signal.record
        if row.key not in windows or row.outcome_day is None or not signal.can_score():
            continue
        start,stop=windows[row.key]
        if row.outcome_day>=stop:
            assert row.key not in scored
        else:
            assert scored[row.key].observed == row.target


def test_regional_calibration_only_when_supported_and_forward_better(prepared):
    report=prepared.replay.report()
    regions={entry['region']:entry for entry in report['regional_calibration']}
    assert set(regions) <= set(prepared.profile.regions)
    adopted=[entry for entry in report['regional_calibration'] if entry['adopted']]
    assert adopted, '样本片区应有片区经验证的后向误差更优'
    for entry in report['regional_calibration']:
        if entry['adopted']:
            assert entry['samples']>=15 and entry['positives']>=2
            assert entry['calibration_blocks']
            assert entry['regional_error'] < entry['unified_error']
        else:
            assert not entry['calibration_blocks'] and entry['reason']


def test_single_positive_region_stays_on_unified_queue(prepared):
    from oilguard.lab_slots.contracts import Scenario
    from oilguard.process import preview
    from pathlib import Path
    from oilguard.settings import SAMPLE_NAME
    content=(Path(__file__).resolve().parent.parent/'sample_data'/SAMPLE_NAME).read_bytes()
    payload=preview(content,Scenario(11)).payload
    report=prepared.replay.report()
    adopted={entry['region'] for entry in report['regional_calibration'] if entry['adopted']}
    for decision in payload['decisions']:
        note=decision['calibration']
        assert note['regional_calibration'] == (decision['region'] in adopted)
        if note['regional_calibration']:
            assert note['calibration_origin']=='regional_forward_replay'
        else:
            assert note['calibration_origin']==report['calibration_origin']
            assert note['adjustment'] is None


def tag(fold, region, k, score, outcome):
    return (fold, ValidationPoint(str(k), region, k, score, outcome, True))


def test_single_positive_region_never_adopted_even_if_locally_better():
    tagged=[]
    for cluster in range(3):
        base=cluster*10
        for index in range(20):
            frail = cluster == 0 and index == 3
            tagged.append(tag(cluster,'零星',base+index,index/20, 1 if frail else 0))
        for index in range(5):
            tagged.append(tag(cluster,'充足',base+100+index,index/5, 1 if (cluster>0 and index==4) else 0))
    unified=fit_adjustment([p for _,p in tagged],False,False)
    assert usable(unified)
    entries={entry.region:entry for entry in regional_adjustments(tagged,unified)}
    sparse=entries['零星']
    assert not sparse.adopted
    assert sparse.positives==1 and sparse.samples>=15
    assert sparse.adjustment is unified and '单一' in sparse.reason


def test_region_with_consistent_forward_error_can_stay_local():
    tagged=[]
    for fold in range(3):
        for index in range(20):
            tagged.append(tag(fold,'稳定',fold*100+index,index/20,1 if index>=15 else 0))
    unified=fit_adjustment([p for _,p in tagged],False,False)
    assert usable(unified)
    entry=next(entry for entry in regional_adjustments(tagged,unified) if entry.region=='稳定')
    local_error,unified_error,count=forward_error(tagged,'稳定')
    assert count>=6 and local_error is not None and unified_error is not None
    assert entry.adopted == (local_error < unified_error)


def test_insufficient_region_shares_unified_curve():
    tagged=[tag(0,'少数',i,i/10,1 if i==9 else 0) for i in range(4)]
    unified=fit_adjustment([p for _,p in tagged],False,False)
    entry=next(entry for entry in regional_adjustments(tagged,unified) if entry.region=='少数')
    assert not entry.adopted and entry.adjustment is unified
    assert '样本不足' in entry.reason
