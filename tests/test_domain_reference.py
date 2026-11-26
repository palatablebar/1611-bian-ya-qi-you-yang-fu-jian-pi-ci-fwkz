from dataclasses import replace
from math import isclose, isfinite
from csv import DictReader
from io import StringIO

import numpy as np
import pytest
from fastapi.testclient import TestClient

from oilguard.covariance_screen.contracts import Probe
from oilguard.gas_signature.indicators import derive
from oilguard.lab_slots.contracts import Scenario
from oilguard.lab_slots.calendar import WindowBook
from oilguard.oil_release.service import manifest
from oilguard.api import application
from oilguard.process import preview
from oilguard.settings import DEFAULT_BUDGET, FIELDS, SAMPLE_NAME

COUNTER = (118.0, 45.0, 31.0, 65.0, 52.0, 19.0)
VARY_AXIS = 2
VARY_FACTOR = 1.7


def test_native_domain_estimator_against_reference(prepared):
    model = prepared.fitted.estimator
    basis = model.describe()
    assert basis['covariance_condition'] >= 1
    assert 9 <= basis['retained_oil_samples'] < prepared.fitted.rows
    precision = np.asarray(basis['quadratic_precision'])
    assert np.allclose(precision, precision.T)
    assert all(np.linalg.eigvalsh(precision)>0)
    origin = np.array(basis['global_center'])
    gas = np.array([.2,-.6,.18,-.5,1.3])
    reference = np.log1p((gas-origin) @ precision @ (gas-origin))
    instance=Probe(tuple(gas),COUNTER,'培训实验室','瓶-1',125,'counter')
    assert np.log1p(model.radical_distance(instance)) == pytest.approx(reference)
    assert model.predict(instance) == pytest.approx(basis['physical_gas_weight']*model.signed_gas_stress(instance)+(1-basis['physical_gas_weight'])*reference)
    raised=replace(instance,raw=(170.,COUNTER[1],59.,*COUNTER[3:]))
    assert model.predict(raised)>model.predict(instance)


def test_raw_observation_moves_domain_signals():
    before = derive(COUNTER)
    setback = list(COUNTER)
    setback[VARY_AXIS] *= VARY_FACTOR
    after = derive(tuple(setback))
    assert len(before)==len(after)==5
    assert before!=after
    assert all(map(isfinite,(*before,*after)))


def test_case_brief_uses_measurement_and_native_units(source_bytes):
    approved = preview(source_bytes,Scenario(DEFAULT_BUDGET)).payload
    complete = [row for row in approved['decisions'] if not row['missing']]
    assert complete and all(len(row['business_evidence']['checks'])==4 for row in complete)
    for row in complete:
        evidence = row['business_evidence']
        values = evidence['checks']
        assert len({point['field'] for point in values})==4
        assert all(point['unit'] and point['label'] and isfinite(point['value']) for point in values)
        if row['status']=='booked':
            assert evidence['work']>0
    assert any(point['exceeded'] for row in complete for point in row['business_evidence']['checks'])


def test_case_brief_export_round_trip(source_bytes):
    approved = preview(source_bytes,Scenario(DEFAULT_BUDGET))
    lookup = {row['key']:row for row in approved.payload['decisions']}
    reader = DictReader(StringIO(manifest(approved.payload)))
    exported = list(reader)
    assert {row['key'] for row in exported} == lookup.keys()
    for row in exported:
        assert row['source_sha256']==approved.source
        business = lookup[row['key']]['business_evidence']
        if business['exposure'] is None:
            assert row['exposure_quantity']==''
        else:
            assert isclose(float(row['exposure_quantity']),business['exposure'])


def test_limited_service_can_still_use_mature_replays(source_bytes):
    earliest=preview(source_bytes,Scenario(DEFAULT_BUDGET,start=440,stop=470))
    control=preview(source_bytes,Scenario(DEFAULT_BUDGET))
    assert earliest.identifier!=control.identifier
    assert earliest.model==control.model
    assert earliest.payload['replay']==control.payload['replay']
    assert earliest.payload['ledger']['booked_units']<=control.payload['ledger']['booked_units']
    assert all(440<=item['start']<item['end']<=470 for item in earliest.payload['decisions'] if item['start'] is not None)


def test_compare_http_returns_business_impact(tmp_path):
    from pathlib import Path
    source = Path(__file__).resolve().parent.parent/'sample_data'/SAMPLE_NAME
    with TestClient(application(source,tmp_path)) as client:
        base = client.get('/api/briefing').json()
        assert base['work']['exposure_unit']
        assert len(base['coverage']['regional_coverage'])>=4
        conditions = {'baseline':{'budget':DEFAULT_BUDGET},'proposal':{'budget':0}}
        reduced = client.post('/api/compare',json=conditions)
        assert reduced.status_code==200
        result = reduced.json()
        assert result['booked_delta']<0
        assert result['metric_unit']==base['work']['exposure_unit']
        assert all(item['region'] and item['key'] for item in result['changes'])


def test_feed_uses_domain_fields_and_iso_interpretation(source,prepared):
    known = prepared.vintage.live[0]
    assert len(known.raw)==len(FIELDS)
    assert len({field.key for field in FIELDS}) == len(FIELDS)
    assert all(field.allowed(value) for field,value in zip(FIELDS,known.raw,strict=True) if value is not None)
    assert {row.code for row in source.rejected} >= {'nonfinite_reading','live_outcome'}


def test_live_decisions_have_one_reflectable_reason(source_bytes):
    result=preview(source_bytes,Scenario(DEFAULT_BUDGET)).payload
    from collections import Counter
    counts=Counter(row['status'] for row in result['decisions'])
    assert len(counts)>=4
    for case in result['decisions']:
        assert len(case['reason'])>=5
        if case['units']:
            assert case['status']=='booked' and case['resource'] and case['end']>case['start']
        if case['status']=='locked':
            assert case['units']==0 and case['start'] is None


def test_cli_compare_returns_same_business_transition_as_web(prepared,capfd,tmp_path):
    from pathlib import Path
    from json import loads
    from oilguard.cli import run
    source = Path(__file__).resolve().parent.parent/'sample_data'/SAMPLE_NAME
    assert run(['--source',str(source),'compare','--to-budget','0'])==0
    result = loads(capfd.readouterr().out)
    assert result['model']==prepared.fitted.signature
    with TestClient(application(source,tmp_path)) as client:
        condition = {'baseline':{},'proposal':{'budget':0}}
        assert result==client.post('/api/compare',json=condition).json()


def test_archive_mutation_cannot_start_a_new_history(tmp_path):
    from oilguard.oil_release.service import freeze, publish, latest
    entry = freeze('weak-identifier','reference-model','ready',{'planned':7})
    entry.payload['planned']=14
    with pytest.raises(RuntimeError,match='不同内容'):
        publish(tmp_path,entry,0)
    assert latest(tmp_path) is None


def test_canonical_digest_is_order_invariant_for_receipt():
    from oilguard.oil_release.service import canonical
    key = {'model':'特征版','window':[87,98],'footprint':'单据源'}
    fixed = canonical(key)
    assert '单据源' in fixed and fixed == canonical(dict(reversed(list(key.items()))))


def test_unallocated_oil_exposure_balances_reassignment(source_bytes):
    baseline = preview(source_bytes,Scenario(DEFAULT_BUDGET)).payload
    dismissed = preview(source_bytes,Scenario(0)).payload
    assert dismissed['business']['exposure'] > baseline['business']['exposure']
    assert all(row['business_evidence']['exposure']==0 for row in baseline['decisions']
               if row['status']=='booked' and row['business_evidence']['exposure'] is not None)
