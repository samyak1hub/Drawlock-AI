from copy import deepcopy
import json
import pytest
from timing_log_backup import encode_timing_log, parse_timing_log


def source():
    event={'version':1,'problem':{'courts':['A'],'rest':10,'horizon':100,
        'matches':[{'id':'a','players':['x','y'],'duration':20},{'id':'b','players':['x','z'],'duration':20}]},
        'published':[{'id':'a','court':'A','start':0,'end':20},{'id':'b','court':'A','start':30,'end':50}],'started':[]}
    rows=[dict(id='a',court='A',actual_start=0.,actual_end=25.),dict(id='b',court='A',actual_start=None,actual_end=None)]
    return event,rows


def test_partial_backup_round_trips_without_changing_reference_or_observations():
    event,rows=source();before=deepcopy((event,rows))
    encoded=encode_timing_log(event,rows)
    restored=parse_timing_log(encoded)
    assert (event,rows)==before
    assert restored['event']==event
    assert restored['rows']==rows
    assert type(restored['rows'][0]['actual_end']) is int
    assert restored['rows'][1]['actual_start'] is None
    restored['rows'][0]['actual_end']=40
    assert rows[0]['actual_end']==25.


def test_rejects_corrupt_reference_rows_and_nonstandard_json():
    event,rows=source();base=json.loads(encode_timing_log(event,rows))
    invalid=[]
    for changes in ({'version':True},{'version':2},{'extra':1},{'rows':None},{'rows':rows[:1]}):
        invalid.append(json.dumps(dict(base,**changes)).encode())
    bad=deepcopy(base);bad['reference']['published'][0]['end']=21
    invalid.append(json.dumps(bad).encode())
    for changes in ({'id':'unknown'},{'court':'B'},{'actual_end':.5},{'actual_start':float('nan')}):
        bad=deepcopy(base);bad['rows'][0].update(changes)
        invalid.append(json.dumps(bad).encode())
    invalid.extend((b'{',b'\xff',b'['*1100+b']'*1100))
    for data in invalid:
        with pytest.raises(ValueError):
            parse_timing_log(data)


def test_limits_apply_to_export_and_import(monkeypatch):
    event,rows=source()
    monkeypatch.setattr('timing_log_backup.MAX_LOG_BYTES',1)
    with pytest.raises(ValueError,match='5 MB'):
        encode_timing_log(event,rows)
    with pytest.raises(ValueError,match='5 MB'):
        parse_timing_log(b'{}')
