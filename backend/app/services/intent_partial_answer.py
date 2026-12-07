"""Retain only unambiguous, independently admitted excerpts on mixed intent conflict."""
from app.schemas import Evidence
from app.services.answer_extraction import choose_quote
from app.services.claim_coverage import answer_span_inventory
from app.services.completion_policy import evidence_quality_reason, source_tier
from app.services.question_coverage import focus_matches
from app.services.search_discovery import intent_identity


METHOD='intent-conflict-partial-v143'


def scoped_research_conflict_rows(existing, logs, comparisons):
    """Bind a supplemental conflict to exactly one recorded intent or leave it global."""
    from collections import defaultdict
    ids=defaultdict(set)
    for row in existing:
        if row.get('status')=='ready' and row.get('intent_key'):
            for evidence_id in row.get('selected_evidence_ids',[]):ids[evidence_id].add(row['intent_key'])
    supplemental=[]
    conflicts=[]
    for row in logs:
        key=row.get('intent_key')
        if not key:continue
        if row.get('status')=='new_evidence' and row.get('evidence'):
            evidence_ids=[e['id'] for e in row['evidence']]
            for evidence_id in evidence_ids:ids[evidence_id].add(key)
            supplemental.append({'status':'ready','intent_key':key,'selected_evidence_ids':evidence_ids})
        if (row.get('web_corroboration') or {}).get('status')=='conflict':
            conflicts.append({'status':'conflict','intent_key':key})
    for pair in comparisons:
        if not pair.get('conflict'):continue
        left=pair.get('left_evidence') or {}
        right=pair.get('right_evidence') or {}
        a,b=ids.get(left.get('id')),ids.get(right.get('id'))
        if not a or a!=b or len(a)!=1:return []
        conflicts.append({'status':'conflict','intent_key':next(iter(a)),'conflicting_evidence':[left,right]})
    return [*existing,*supplemental,*conflicts] if conflicts else []


def intent_partial_answer(state, *, rows=None, sources=None):
    intents=state.get('question_intents') or []
    from app.services.question_coverage import ATTRIBUTES
    if (not 2<=len(intents)<=3 or state.get('document_text') or state.get('refusal_reason')
            or any(not r.get('subject') or r.get('attribute') not in ATTRIBUTES or
                r['attribute']=='planned_fact' and not all(k in r for k in ('plan_kind','focus_terms')) for r in intents)):
        return None
    by_key={intent_identity(r):r for r in intents}
    if len(by_key)!=len(intents):return None
    rows=state.get('question_retrieval',[]) if rows is None else rows
    conflicts=[r for r in rows if r.get('status')=='conflict']
    if not conflicts or any(r.get('intent_key') not in by_key for r in conflicts):return None
    held={r['intent_key'] for r in conflicts}
    ready={key:r for key in by_key if (r:=next((row for row in rows
        if row.get('intent_key')==key and row.get('status')=='ready'
        and row.get('selected_evidence_ids') and not row.get('comparison_uncertain')
        and not row.get('infrastructure_blocked')),None)) and key not in held}
    if not ready:return None
    blocked={(e.get('source_url'),e.get('text')) for row in conflicts for e in row.get('conflicting_evidence',[])}
    sources=state.get('question_evidence',[]) if sources is None else sources
    snippets=[]
    for key,req in by_key.items():
        if key not in ready:continue
        pool=[Evidence.model_validate(e) for e in sources if e['id'] in ready[key]['selected_evidence_ids']
            and (e.get('source_url'),e['text']) not in blocked
            and source_tier(e)>=2 and e.get('source_url') and not evidence_quality_reason(e['text'],e['source_url'])
            and len(answer_span_inventory(e['text'])['required'])==1 and focus_matches(req,e['text'])
            and not any(focus_matches(by_key[other],e['text']) for other in held)]
        quote=choose_quote(pool,req,question=state.get('question',''))
        if quote and not any(row['quote']==quote.text for row in snippets):
            snippets.append({'quote':quote.text,'source_id':quote.id,'source_url':quote.source_url,'intent_key':key})
    if not snippets:return None
    def label(req):
        terms=req.get('focus_terms') or [ATTRIBUTES.get(req['attribute'],('',req['attribute']))[1]]
        return ' · '.join(dict.fromkeys([req['subject'],*terms[:4]]))
    return {'answer':' '.join(row['quote'] for row in snippets),'answer_structure':None,
        'generation_blocked':False,'answer_mode':'source_quote',
        'answer_source_ids':[r['source_id'] for r in snippets],'quoted_claims':[r['quote'] for r in snippets],
        'answer_recovery':{'method':METHOD,'quotes':snippets,'requires_review':True,
            'held_intents':[{'intent_key':key,'label':label(req)} for key,req in by_key.items() if key in held]}}
