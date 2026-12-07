"""Bounded source-atomic relation proofs; never join premises for NLI.

Only explicit member -> subclass* -> target or explicit disjointness chains.
Context hints, sibling categories and model prior knowledge are not edges.
"""
import math
import re
from app.services.classification_relations import relation_candidates,DEFINITION_SCOPE_BLOCK,APPOSITION_SCOPE_HOLD
from app.services.completion_policy import source_tier,evidence_quality_reason
from app.services.tavily_search import classify_url
from app.services.nli_input import plain_inline
from app.services.nli import safe_prediction
from app.services.evidence_trace import input_snapshot,text_hash


def _particle(name):
    n=ord(name[-1]);return '은' if 0xAC00<=n<=0xD7A3 and (n-0xAC00)%28 else '는'


def _hypothesis(edge):
    a,b=edge['subject'],edge['object'];kind=edge['relation']
    if kind=='member_of':return f'{a}{_particle(a)} {b}에 속합니다'
    if kind=='subclass_of':return f'{a}{_particle(a)} {b}의 하위 분류입니다'
    if kind=='disjoint_with':return f'{a}{"과" if _particle(a)=="은" else "와"} {b}{_particle(b)} 서로 겹치지 않는 분류입니다'
    return None


def _prediction_valid(raw):
    if not isinstance(raw,dict) or raw.get('requires_review') or not raw.get('model'):return False
    p=raw.get('probabilities')
    return (raw.get('label')=='supported' and type(raw.get('confidence')) in {float,int}
        and math.isfinite(raw['confidence']) and .9<=raw['confidence']<=1
        and isinstance(p,dict) and set(p)=={'supported','refuted','neutral'}
        and all(type(v) in {float,int} and math.isfinite(v) and 0<=v<=1 for v in p.values())
        and abs(sum(p.values())-1)<.001 and abs(p['supported']-raw['confidence'])<.001)


def verify_relation_paths(question,items,predictor,cache=None):
    audit={'method':'atomic-source-relation-path-v83','question_sha256':text_hash(question),'status':'no_path',
        'verified_direct_answer':'unconfirmed','paths':[],'comparisons':[],
        'max_model_calls':6,'new_model_calls':0,'cache_hits':0,'requires_review':True,
        'source_consistency_is_truth':False,'synthetic_premise_allowed':False,
        'note':'각 원문 관계를 별도로 NLI 대조한 제한적 논리 경로입니다. 독립적 사실 보증·출처 독립성 검증이 아닙니다.'}
    cache=dict(cache or {});data=relation_candidates(question,items)
    if data.get('truncated') or data.get('status')=='conflicting_paths':
        audit['status']='conflict_or_truncation_hold';return audit,cache
    edges={e['id']:e for e in data['edges']};candidates=[p for p in data['paths'] if 2<=len(p['edge_ids'])<=3]
    if not candidates:return audit,cache
    if len(candidates)>2:audit['status']='path_budget_hold';return audit,cache
    # Opposing explicit membership for any used relation vetoes a proof.
    opposing={(e['subject'],e['object']) for e in edges.values() if e['relation']=='not_member_of'}
    pool={(x.get('source_url') or x.get('url'),x.get('text')):x for x in items if isinstance(x,dict)}
    accepted=[];failed=False;failed_legs={}
    for candidate in candidates:
        chain=[edges.get(id) for id in candidate['edge_ids']]
        if any(e is None for e in chain) or chain[0]['relation']!='member_of':
            audit['status']='unsupported_path_shape';return audit,cache
        current=data['subject'];negative=False
        for i,edge in enumerate(chain):
            kind=edge['relation']
            if any(not re.fullmatch(r'[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39}',edge[k]) for k in ['subject','object']):
                audit['status']='ambiguous_node_phrase';return audit,cache
            if edge.get('discovery_only') or kind not in {'member_of','subclass_of','disjoint_with'}:
                audit['status']='discovery_or_unbound_edge_hold';return audit,cache
            if kind=='disjoint_with':
                if i!=len(chain)-1 or {current,data['target']}!={edge['subject'],edge['object']}:
                    audit['status']='invalid_disjoint_binding';return audit,cache
                plain,_=plain_inline(edge['quote'])
                if not re.search(re.escape(edge['subject'])+r'(?:와|과)\s+'+re.escape(edge['object']),plain):
                    audit['status']='ambiguous_coordination';return audit,cache
                negative=True
            elif edge['subject']!=current or (i>0 and kind!='subclass_of'):
                audit['status']='invalid_transitivity';return audit,cache
            else:current=edge['object']
            if kind=='member_of' and (edge['subject'],edge['object']) in opposing:
                audit['status']='opposing_source_relation';return audit,cache
        if not negative and current!=data['target']:
            audit['status']='target_not_reached';return audit,cache
        path_ok=True;leg_ids=[]
        for edge in chain:
            text=edge['quote'];url=edge['source_url'];plain,_=plain_inline(text)
            item=pool.get((url,text));checked=classify_url(url)
            if (not item or not checked or checked[1] not in {'government','academic','encyclopedia'}
                or source_tier(item)<2 or item.get('content_kind','body') not in {'body','abstract'}
                or evidence_quality_reason(text,url,item.get('content_kind','body'))
                or plain.strip()!=edge['extracted_sentence'].strip()
                or DEFINITION_SCOPE_BLOCK.search(plain) or APPOSITION_SCOPE_HOLD.search(plain)):
                audit['status']='non_atomic_or_unqualified_source_hold';return audit,cache
            hypothesis=_hypothesis(edge);snapshot=input_snapshot(text,hypothesis)
            key='relation-path:'+snapshot['input_sha256'];leg_ids.append(key)
            if key in cache:raw=cache[key];audit['cache_hits']+=1
            elif key in failed_legs:raw=failed_legs[key]
            else:
                if audit['new_model_calls']>=6:audit['status']='model_budget_hold';return audit,cache
                raw=safe_prediction(predictor,text,hypothesis,allow_retry=audit['new_model_calls']<5)
                audit['new_model_calls']+=(raw.get('retry') or {}).get('attempts',1)
                if raw.get('processing_failed'):
                    failed=True
                    failed_legs[key]=raw
                elif not raw.get('requires_review'):cache[key]=raw
            audit['comparisons'].append({'edge_id':edge['id'],'source_url':url,
                'relation':edge['relation'],'input_snapshot':snapshot,'raw_prediction':raw,
                'leg_supported':_prediction_valid(raw)})
            if not _prediction_valid(raw):path_ok=False
        direction='no' if negative else 'yes'
        audit['paths'].append({'edge_ids':candidate['edge_ids'],'direction':direction,
            'leg_keys':leg_ids,'all_legs_supported':path_ok})
        if path_ok:accepted.append(direction)
    # Do not pick a favorable path while another candidate could not be checked.
    if failed or len(accepted)!=len(candidates):audit['status']='unverified_leg';return audit,cache
    if len(set(accepted))!=1:audit['status']='conflicting_verified_paths';return audit,cache
    audit.update(status='verified_path',verified_direct_answer=accepted[0],requires_review=False)
    return audit,cache


def apply_path_confirmation(polarity,proof):
    """Keep the direct NLI audit intact and name the alternate proof method."""
    if polarity.get('status')!='unconfirmed' or proof.get('status')!='verified_path':return polarity
    if (proof.get('method')!='atomic-source-relation-path-v83' or proof.get('requires_review') is not False
        or proof.get('synthetic_premise_allowed') is not False or not proof.get('paths')
        or not all(p.get('all_legs_supported') for p in proof['paths']) or not proof.get('comparisons')
        or not all(_prediction_valid(c.get('raw_prediction')) for c in proof['comparisons'])):return polarity
    expected=polarity.get('proposed_answer')
    direction=proof['verified_direct_answer']
    if expected in {'yes','no'} and expected!=direction:return polarity
    return {**polarity,'direct_nli_audit':dict(polarity),'method':'original-proposition-with-source-path-v83',
        'status':'confirmed_relation','requires_review':False,
        'expected_relation':'refuted' if direction=='no' else 'supported',
        'confirmation_method':'atomic_source_relation_path','relation_path_proof':proof,
        'verified_direct_answer':direction,'lead':'아니요' if direction=='no' else '예',
        'note':'직접 원명제 NLI와 별도로, 명시적 원문 관계를 단계별 NLI로 검사한 경로를 확인했습니다. 원문·단계별 확률을 보존하며 전체 경로 확률을 만들지 않습니다.'}
