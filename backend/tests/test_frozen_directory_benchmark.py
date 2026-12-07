import json
from hashlib import sha256

import pytest

from app.services.completion_benchmark import summarize_completion
from scripts.compare_completion_cohorts import load


def write_json(path,value):
    raw=json.dumps(value,ensure_ascii=False).encode();path.write_bytes(raw)
    return sha256(raw).hexdigest()


def cohort(tmp):
    cases=[{'id':'N001','question':'가람은 누리인가요?'},{'id':'N002','question':'다온은 누리인가요?'}]
    plan={'schema':'final-evaluation-plan-v1','cases':cases,'planned_cases':2,'pipeline_version':'v1','code_sha256':'abc'}
    plan['plan_sha256']=sha256(json.dumps(plan,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    write_json(tmp/'plan-before-inference.json',plan)
    result={'status':'completed','completion_kind':'automatic_verified','verdicts':[{'label':'supported'}],
        'question':cases[0]['question'],'answer':'가람은 누리입니다.','pipeline_version':'v1'}
    record={**cases[0],'pipelineVersion':'v1','plan_sha256':plan['plan_sha256'],'code_sha256':'abc','result':result}
    digest=write_json(tmp/'N001.json',record)
    ledger={'plan_sha256':plan['plan_sha256'],'code_sha256':'abc','records':{'N001':digest},'jobs':{'N002':{'state':'running'}}}
    write_json(tmp/'ledger.json',ledger)
    return plan,ledger,record


def test_pending_planned_case_is_not_removed_from_cohort(tmp_path):
    cohort(tmp_path)
    metrics=summarize_completion(load(tmp_path))
    assert metrics['planned']==2 and metrics['executed']==1 and metrics['automatic_completed']==1
    assert metrics['automatic_rate'] is None


def test_legacy_case_archive_is_still_readable(tmp_path):
    write_json(tmp_path/'plan-before-inference.json',{'schema':'legacy'})
    row={'id':'R001','question':'질문입니다.'}
    write_json(tmp_path/'R001.json',row)
    assert load(tmp_path)==[row]


@pytest.mark.parametrize('mutation',['plan','record','version','uncommitted'])
def test_invalid_or_uncommitted_frozen_result_cannot_be_counted(tmp_path,mutation):
    plan,ledger,record=cohort(tmp_path)
    if mutation=='plan':
        plan['cases'][1]['question']='바뀐 질문';write_json(tmp_path/'plan-before-inference.json',plan)
    elif mutation=='record':
        record['result']['answer']='바뀐 답변';write_json(tmp_path/'N001.json',record)
    elif mutation=='version':
        record['result']['pipeline_version']='v2'
        ledger['records']['N001']=write_json(tmp_path/'N001.json',record);write_json(tmp_path/'ledger.json',ledger)
    else:write_json(tmp_path/'N002.json',{})
    with pytest.raises(ValueError):load(tmp_path)
