"""Validate offline diagnostic extraction; no model or API calls in these tests."""
import importlib.util
import json
from pathlib import Path

spec=importlib.util.spec_from_file_location('offline_log_nli_v17',Path(__file__).resolve().parents[1]/'scripts/offline_log_nli_v17.py')
runner=importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def logs(tmp_path,result):
    for version,directory in runner.RUNS.items():
        base=tmp_path/directory;base.mkdir()
        (base/'plan-before-inference.json').write_text(json.dumps({'plan':{'cases':[
            {'id':'R001','question':'새 대상은 베타형인가요?','category':'classification','expected_draft':'NEVER_USE_DRAFT'}]}}),encoding='utf-8')
        (base/'R001.json').write_text(json.dumps({'httpStatus':200,'result':result}),encoding='utf-8')
    return tmp_path


def prediction():
    return {'label':'supported','confidence':.99,'probabilities':{'supported':.99,'refuted':.005,'neutral':.005},'model':'local-model'}


def test_placeholder_neutral_is_not_claimed_as_model_inference(tmp_path):
    result={'status':'needs_review','verdicts':[{'claim':'새 대상은 베타형이다.','verification_method':'insufficient_evidence',
        'comparison_items':[{'evidence':{'id':'e','text':'알 수 없다.'},'label':'neutral'}]}]}
    prepared=runner.prepare(logs(tmp_path,result))
    assert not prepared['pairs']
    assert prepared['skipped']['insufficient_evidence_not_a_model_prediction']==3


def test_exact_pairs_deduplicated_but_all_original_occurrences_preserved(tmp_path):
    p=prediction();text='새 대상은 베타형이다.'
    result={'status':'completed','verdicts':[{'claim':text,'verification_method':'nli',
        'relation_checks':[{'evidence_id':'e','raw_prediction':p}],
        'comparison_items':[{'evidence':{'id':'e','text':text,'source_url':'https://example.org'},'label':'supported'}]}]}
    prepared=runner.prepare(logs(tmp_path,result))
    assert len(prepared['pairs'])==1
    row=next(iter(prepared['pairs'].values()))
    assert len(row['occurrences'])==3
    assert 'NEVER_USE_DRAFT' not in json.dumps(row)
    assert row['premise']==text


def test_ambiguous_source_window_is_never_guessed(tmp_path):
    p=prediction()
    result={'status':'needs_review','question_evidence':[
        {'source':'same-source','text':'첫 문단입니다.'},
        {'source':'same-source','text':'다른 문단입니다.'},
        {'source':'right','text':'비교할 문단입니다.'}],
        'answer_coverage':{'retrieval':[{'comparisons':[{'left':'same-source','right':'right',
            'forward':p,'reverse':p,'conflict':False,'directional_disagreement':False}]}]}}
    prepared=runner.prepare(logs(tmp_path,result))
    assert not prepared['source_pairs']
    assert prepared['skipped']['ambiguous_or_missing_source_text']==3


def test_context_probe_is_original_contiguous_text_from_same_url(tmp_path):
    p=prediction();p.update(label='neutral',confidence=.9,probabilities={'supported':.05,'refuted':.05,'neutral':.9})
    text='1998년에 문을 열었다.'
    context='새 대상은 공동 연구시설이다. '+text
    result={'status':'needs_review','question_evidence':[{'source':'원문','source_url':'https://example.org','text':context}],
        'verdicts':[{'claim':'새 대상은 1998년에 개관했다.','verification_method':'nli',
        'relation_checks':[{'evidence_id':'e','raw_prediction':p}],
        'comparison_items':[{'evidence':{'id':'e','text':text,'source_url':'https://example.org'},'label':'neutral'}]}]}
    prepared=runner.prepare(logs(tmp_path,result))
    assert len(prepared['context_probes'])==1
    probe=prepared['context_probes'][0]
    assert prepared['pairs'][probe['context_pair_id']]['premise']==context
    assert text in context


def test_duplicate_parent_ids_preserve_ordered_fragment_predictions(tmp_path):
    supported=prediction()
    neutral={**prediction(),'label':'neutral','confidence':.9,'probabilities':{'supported':.05,'refuted':.05,'neutral':.9}}
    verdict={'claim':'새 대상은 베타형이다.','verification_method':'nli',
        'relation_checks':[{'evidence_id':'parent','source':'원문','raw_prediction':supported},
            {'evidence_id':'parent','source':'원문','raw_prediction':neutral}],
        'comparison_items':[{'evidence':{'id':'parent','source':'원문','text':'정의 문장이다.'}},
            {'evidence':{'id':'parent','source':'원문','text':'다른 속성 문장이다.'}}]}
    aligned=runner.aligned_raw_predictions(verdict)
    assert [x[0]['label'] for x in aligned]==['supported','neutral']
    assert all(x[1]=='ordered_same_evidence_id' for x in aligned)
    result={'status':'needs_review','verdicts':[verdict]}
    prepared=runner.prepare(logs(tmp_path,result))
    assert len(prepared['pairs'])==2
    assert prepared['skipped']['evidence_id_collision_verdicts']==3


def test_unaligned_duplicate_ids_are_excluded_not_guessed():
    verdict={'relation_checks':[{'evidence_id':'parent','source':'unexpected','raw_prediction':prediction()},
        {'evidence_id':'parent','source':'unexpected','raw_prediction':prediction()}],
        'comparison_items':[{'evidence':{'id':'parent','source':'원문','text':'정의 문장이다.'}}]}
    assert runner.aligned_raw_predictions(verdict)==[(None,'unresolved')]


def test_new_input_snapshot_aligns_reordered_checks_and_rejects_corruption():
    from app.services.evidence_trace import input_snapshot
    def check(eid, text):
        return {'evidence_id':eid,'source':'원문','raw_prediction':prediction(),
                'input_snapshot':input_snapshot(text,'주장')}
    a,b=check('a','첫 문장'),check('b','둘째 문장')
    verdict={'claim':'주장','relation_checks':[b,a], 'comparison_items':[
        {'evidence':{'id':'a','source':'원문','text':'첫 문장'}},
        {'evidence':{'id':'b','source':'원문','text':'둘째 문장'}}]}
    assert all(row[1]=='verified_input_snapshot' for row in runner.aligned_raw_predictions(verdict))
    a['input_snapshot']['premise']='변조된 문장'
    assert runner.aligned_raw_predictions(verdict)[0][0] is None


def test_new_source_snapshot_replays_even_when_source_names_collide(tmp_path):
    from app.services.evidence_trace import source_pair_snapshot
    pair=source_pair_snapshot({'id':'a','source':'동일','text':'첫 원문'},
                              {'id':'b','source':'동일','text':'둘째 원문'})
    pair.update(forward=prediction(),reverse=prediction())
    result={'status':'needs_review','answer_coverage':{'retrieval':[{'comparisons':[pair]}]}}
    prepared=runner.prepare(logs(tmp_path,result))
    assert len(prepared['source_pairs'])==3
    assert len(prepared['pairs'])==2
