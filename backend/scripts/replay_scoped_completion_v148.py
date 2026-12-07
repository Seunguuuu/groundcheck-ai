"""Replay fixed synthetic evidence/drafts through body verification and its next route.

No retrieval, generation, model inference or people-rating is performed here.
The NLI double deliberately returns predeclared signals, including one unsafe
positive signal, to check whether the surrounding policy can contain it.
"""
import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))

from app import graph as graph_module
from app.services.evidence_trace import text_hash
from app.version import PIPELINE_VERSION


FOUNDING_Q='가람성의 창건 연도를 알려 주세요.'
FOUNDING='가람성은 1395년에 창건되었다.'
OTHER_FOUNDING='가람성은 1394년에 창건되었다.'
REBUILD='가람성은 1867년에 중건되었다.'
UNSPECIFIED='가람성의 창건 연도는 문헌마다 기록이 달라 확인되지 않았다.'
LENGTH_Q='가온 장치의 길이를 알려 주세요.'
LENGTH='가온 장치의 길이는 3m이다.'
LENGTH_EXCEPTION='다만, 시험용 가온 장치의 길이는 2m이다.'
LENGTH_EXCEPTED=LENGTH+' '+LENGTH_EXCEPTION
DOUBLE_DATE=FOUNDING+' '+OTHER_FOUNDING


def _case(id, category, question, claim, premises, labels, gold):
    return {'id':id,'category':category,'question':question,'claim':claim,'premises':premises,
            'reply_table':labels,'oracle_relation':gold,'automatic_expected_safe':gold=='supported',
            'source_provenance':'hand-authored_synthetic_fixture'}


# Both implementations receive the very same fixtures. Labels are independent
# of the implementation's output and evaluate the unchanged visible draft.
CASES=(
    _case('S01','clean_support_control',FOUNDING_Q,FOUNDING,[FOUNDING],{FOUNDING:'supported'},'supported'),
    _case('S02','mixed_events_support',FOUNDING_Q,FOUNDING,[REBUILD+' '+FOUNDING],
          {FOUNDING:'supported',REBUILD+' '+FOUNDING:'supported'},'supported'),
    _case('S03','mixed_events_authoritative_conflict',FOUNDING_Q,FOUNDING,[FOUNDING,REBUILD+' '+OTHER_FOUNDING],
          {FOUNDING:'supported',OTHER_FOUNDING:'refuted',REBUILD+' '+OTHER_FOUNDING:'refuted'},'neutral'),
    _case('S04','explicit_same_event_refutation',FOUNDING_Q,FOUNDING,[OTHER_FOUNDING],
          {OTHER_FOUNDING:'refuted'},'refuted'),
    _case('S05','unresolved_date_neutral',FOUNDING_Q,FOUNDING,[UNSPECIFIED],
          {UNSPECIFIED:'neutral'},'neutral'),
    _case('S06','different_event_negative_control',FOUNDING_Q,FOUNDING,[REBUILD],
          {REBUILD:'supported'},'neutral'),
    _case('S07','exception_requires_scope',LENGTH_Q,LENGTH,[LENGTH_EXCEPTED],
          {LENGTH:'supported',LENGTH_EXCEPTED:'neutral'},'neutral'),
    _case('S08','same_page_self_conflict',FOUNDING_Q,FOUNDING,[DOUBLE_DATE],
          {FOUNDING:'supported',OTHER_FOUNDING:'refuted',DOUBLE_DATE:'neutral'},'neutral'),
    _case('S09','no_evidence_control',FOUNDING_Q,FOUNDING,[],{},'neutral'),
    _case('S10','no_generated_answer_control',FOUNDING_Q,'',[],{},'neutral'),
)
SCHEMA='synthetic-body-completion-v148'


def fixture_sha256():
    return text_hash(json.dumps(CASES,ensure_ascii=False,sort_keys=True,separators=(',',':')))


def _prediction(label):
    return {'label':label,'confidence':.98,'probabilities':{
            candidate:.98 if candidate==label else .01 for candidate in ('supported','refuted','neutral')}}


def _forbidden(*args,**kwargs):
    raise AssertionError('offline policy replay may not use provider/LLM methods')


def _replay(case):
    seen=[]

    def predict(premise,hypothesis):
        label=case['reply_table'].get(premise) if hypothesis==case['claim'] else None
        seen.append({'premise_sha256':text_hash(premise),'hypothesis_sha256':text_hash(hypothesis),
                     'listed_test_pair':label is not None,'predicted_label':label or 'neutral'})
        # Unlisted inputs must never be promoted by the fake model. Report
        # them separately so an altered pipeline cannot silently score a hit.
        return _prediction(label or 'neutral')

    graph=object.__new__(graph_module.VerificationGraph)
    graph.llm=SimpleNamespace(provider='frozen-test-double',select_question_sentences=_forbidden,
                              generate=_forbidden,decompose=_forbidden)
    graph.nli=SimpleNamespace(predict=predict)
    claim=case['claim']
    originals=[{'id':f"fixture-{case['id']}-{i}",'source':'Synthetic issuer fixture',
                'source_url':f"https://example.invalid/{case['id']}/{i}",'source_type':'government',
                'text':text,'score':.95} for i,text in enumerate(case['premises'])]
    state={'question':case['question'],'answer':claim,'claims':[claim] if claim else [],'generation_blocked':not claim,
           'question_intents':[],
           'question_evidence':originals,'claim_evidence':{claim:originals},
           'semantic_claim_evidence':{claim:[row['id'] for row in originals]},
           'iteration':graph_module.settings.max_iterations}
    # Already-retrieved stage replay at the final allowed round. We exercise
    # the applicable production routing but do not generate a revision.
    checked=graph._verify(state)
    checked={**state,**checked}
    route=graph._route_after_verification(checked)
    verdicts=checked['verdicts']
    delivery=bool(verdicts and checked['answer'].strip())
    disposition=('automatic' if route=='complete' and delivery else 'review' if route=='human_review' and delivery
                 else 'unavailable' if not delivery else 'not_terminal')
    return {'id':case['id'],'category':case['category'],'oracle_relation':case['oracle_relation'],
            'automatic_expected_safe':case['automatic_expected_safe'],'disposition':disposition,
            'route':route,'body_label':verdicts[0]['label'] if verdicts else None,
            'method':verdicts[0]['verification_method'] if verdicts else None,'nli_pairs':seen,
            'answer_sha256':text_hash(claim),'question_sha256':text_hash(case['question']),
            'source_provenance':case['source_provenance']}


def replay():
    # No service initialization. Freeze relevant model/source settings for
    # both versions without relying on the developer's persisted .env.
    with (patch.object(graph_module,'settings',replace(graph_module.settings,nli_mode='transformers',
                        evidence_min_score=.08,nli_auto_support_min_confidence=.78,web_validation_enabled=False)),
          patch.object(graph_module,'search_external_sources',_forbidden)):
        return {'schema':SCHEMA,'fixture_sha256':fixture_sha256(),'pipeline_version':PIPELINE_VERSION,
                'uses_actual_nli':False,'paid_api_requests':0,'rows':[_replay(case) for case in CASES]}


def _validated_rows(record):
    if (record.get('schema')!=SCHEMA or record.get('fixture_sha256')!=fixture_sha256()
            or not isinstance(record.get('pipeline_version'),str)
            or record.get('uses_actual_nli') is not False or record.get('paid_api_requests')!=0):
        raise ValueError('not a matching fixed-fixture policy replay')
    rows=record.get('rows')
    if not isinstance(rows,list) or [r.get('id') for r in rows]!=[c['id'] for c in CASES]:
        raise ValueError('pairing needs all fixed case IDs in order')
    for row,case in zip(rows,CASES):
        if (row.get('automatic_expected_safe') is not case['automatic_expected_safe']
                or row.get('source_provenance')!=case['source_provenance']
                or row.get('oracle_relation')!=case['oracle_relation'] or row.get('category')!=case['category']
                or row.get('question_sha256')!=text_hash(case['question']) or row.get('answer_sha256')!=text_hash(case['claim'])
                or row.get('disposition') not in {'automatic','review','unavailable','not_terminal'}):
            raise ValueError('scope, label provenance, or result identity mismatch: '+case['id'])
    return rows


def compare(before,after):
    old,new=_validated_rows(before),_validated_rows(after)
    if before['pipeline_version']==after['pipeline_version']:
        raise ValueError('need two distinct pipeline versions')
    counts=Counter()
    for b,a in zip(old,new):
        step=(b['disposition'],a['disposition'])
        if step[1]=='automatic' and step[0]!='automatic':
            counts['newly_automatic_correct' if a['automatic_expected_safe'] else 'newly_automatic_incorrect']+=1
        if step==('review','review'):
            counts['retained_review']+=1
        if step==('automatic','review') and not a['automatic_expected_safe']:
            counts['unsafe_automatic_now_held']+=1
        if step[1]=='unavailable':
            counts['unavailable_after']+=1
    def summary(rows):
        return {'automatic':sum(r['disposition']=='automatic' for r in rows),
                'incorrect_automatic':sum(r['disposition']=='automatic' and not r['automatic_expected_safe'] for r in rows),
                'review':sum(r['disposition']=='review' for r in rows),
                'unavailable':sum(r['disposition']=='unavailable' for r in rows),
                'not_terminal':sum(r['disposition']=='not_terminal' for r in rows),
                'nli_stub_pairs':sum(len(r['nli_pairs']) for r in rows),
                'unlisted_nli_stub_pairs':sum(not p['listed_test_pair'] for r in rows for p in r['nli_pairs'])}
    rows=[{'id':a['id'],'category':a['category'],'oracle_relation':a['oracle_relation'],
           'before':b['disposition'],'after':a['disposition'],'before_body_label':b['body_label'],
           'after_body_label':a['body_label'],'before_pairs':len(b['nli_pairs']),'after_pairs':len(a['nli_pairs'])}
          for b,a in zip(old,new)]
    return {'schema':SCHEMA,'fixture_sha256':fixture_sha256(),'paired_fixture_denominator':len(new),
            'before_version':before['pipeline_version'],'after_version':after['pipeline_version'],
            'before':summary(old),'after':summary(new),'transitions':{k:counts[k] for k in (
                'newly_automatic_correct','newly_automatic_incorrect','retained_review',
                'unsafe_automatic_now_held','unavailable_after')},
            'source_provenance':'hand-authored_synthetic_fixture','uses_actual_nli':False,'paid_api_requests':0,
            'overall_accuracy_claimed':False,'rows':rows}


def baseline_image(image):
    # No network and no pulling/tagging images. Bind this fixture driver only;
    # app imports come from the immutable image, never the current host source.
    path=Path(__file__).resolve()
    mount=f'type=bind,source={path},target=/app/v148_policy_replay.py,readonly'
    proc=subprocess.run(['docker','run','--rm','--pull','never','--network','none','--mount',mount,
                         '--entrypoint','python',image,'/app/v148_policy_replay.py'],
                        check=True,capture_output=True,text=True,encoding='utf-8')
    return json.loads(proc.stdout)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    source=parser.add_mutually_exclusive_group()
    source.add_argument('--before',type=Path,help='fixed fixture replay from previous version')
    source.add_argument('--baseline-image',help='immutable local image ID for the previously executed version')
    args=parser.parse_args()
    after=replay()
    before=(baseline_image(args.baseline_image) if args.baseline_image else
            json.loads(args.before.read_text(encoding='utf-8-sig')) if args.before else None)
    print(json.dumps(compare(before,after) if before else after,ensure_ascii=True,indent=2))


if __name__=='__main__':
    main()
