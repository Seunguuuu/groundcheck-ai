"""Conservative same-subject exclusion in a pinned taxonomic backbone.

The records are public GBIF Backbone class metadata, not entity answers. A
published lineage, identity binding and a raw supported body claim are each
required. This path never changes a body NLI label or a model confidence.
"""
import re

from app.services.classification_relevance import classification_terms, _qualified_subject
from app.services.completion_policy import evidence_quality_reason, source_tier
from app.services.evidence_trace import valid_input_snapshot
from app.services.nli_input import plain_inline
from app.services.tavily_search import classify_url


_DATASET='d7dddbf4-2cf0-4f39-9b2a-bb099caae36c'
# Verified accepted, CLASS, parentKey=phylumKey=44 for every entry in this
# particular backbone; do not infer that every authority uses the same ranks.
_CLASSES={'Actinopterygii':(204,{'조기어강'}),'Mammalia':(359,{'포유류','포유강'}),
          'Aves':(212,{'조강'}),'Amphibia':(131,{'양서류','양서강'})}
_BLOCK=re.compile(r'가상|가정|만약|비유|추측|추정|가능성|다만|제외|반면|정정|철회|오류|혼동|아닌|아니다|아닙|않|\b(?:fictional|hypothetical)\b|[?？]')
_NODE=r'[가-힣]{2,30}\([A-Za-z][A-Za-z -]{2,60}\)'
_CHAIN=re.compile(rf'분류학적으로\s+(?P<phylum>[가-힣]+문)\((?P<p>[A-Za-z]+)\)\s*>\s*'
       rf'(?P<class>[가-힣]+강)\((?P<c>[A-Za-z]+)\)\s*>\s*'
       rf'(?:{_NODE}\s*>\s*){{0,4}}(?P<family>[가-힣]+과)\((?P<f>[A-Za-z]+)\)에\s*속하는\s+'
       r'(?P<form>[가-힣]{2,24})(?:이다|입니다)[.!。]?\s*$')


def _source(evidence, *, primary):
    url=evidence.get('source_url') or ''; text=evidence.get('text') or ''
    checked=classify_url(url)
    return (checked and checked[1] in ({'government','academic'} if primary else {'government','academic','encyclopedia'})
        and source_tier(evidence)>=(3 if primary else 2) and 20<=len(text)<=1200
        and evidence.get('content_kind','body')=='body' and not evidence_quality_reason(text,url))


def _class(name):
    for scientific,(key,local) in _CLASSES.items():
        if name==scientific or name in local:
            return {'name':scientific,'rank':'CLASS','parent_key':44,'dataset_key':_DATASET,
                    'record_id':key,'url':f'https://www.gbif.org/species/{key}'}
    return None


def _identity(scope,family,evidence):
    """Require the requested habitat, exact head and shared family in one body."""
    text=evidence.get('text','')
    if not _source(evidence,primary=False) or _BLOCK.search(text):return None
    plain,_=plain_inline(text)
    anchored=rf'(?:^|[.!。]\s+)(?:[가-힣]{{2,16}}\s+){{0,2}}{re.escape(scope["setting"].strip())}'\
             rf'(?:에서|에)\s*(?:사는|서식하는|자라는|거주하는|분포하는)\s+{re.escape(scope["head"])}'\
             r'(?:\([^()\n]{1,80}\))?(?=은|는|이|가|란|이란)'
    match=re.search(anchored,plain)
    if not match:return None
    body=re.split(r'(?<=[.!?。])\s+',plain[match.end():],maxsplit=1)[0]
    prefix=r'(?:(?:란|이란)\s*명칭(?:은|이)\s*(?:넓은\s+의미로는\s*)?|(?:은|는|이|가)\s*)'
    direct=re.match(prefix+rf'{re.escape(family)}(?:\([A-Za-z]+\))?에\s*속하는',body)
    lineage=re.match(r'(?:은|는|이|가)\s+',body)
    listed=_CHAIN.fullmatch(body[lineage.end():]) if lineage else None
    if not direct and not (listed and listed['family']==family):return None
    return {'source_url':evidence['source_url'],'quote':text,'basis':'same_name_explicit_habitat_and_shared_family'}


def verify_taxonomic_exclusion(question, answer, polarity, verdicts, items):
    scope=_qualified_subject(question); terms=classification_terms(question)
    if (not scope or not terms or polarity.get('status')!='unconfirmed' or not polarity.get('requires_review')
            or polarity.get('proposed_answer')=='yes' or polarity.get('expected_relation')=='supported'
            or any(v.get('label')=='refuted' or v.get('evidence_conflict') or
                   v.get('verification_method')=='conflicting_evidence' for v in verdicts)):
        return None
    target=_class(terms[1])
    if not target:return None
    # An admitted opposing direct source or a held/failed direct model input
    # must not be silently replaced by a registry comparison.
    if any(r.get('status')=='processing_failed' or (r.get('raw_prediction') or {}).get('requires_review')
            or (r.get('raw_prediction') or {}).get('label')=='supported' for r in polarity.get('comparisons',[])):
        return None
    head=scope['head']; name=rf'(?:{re.escape(scope["subject"])}|{re.escape(head)})'
    from app.services.classification_admission import classification_admission
    for item in items:
        if not _source(item,primary=True):continue
        for form in (question,f'{head}는 {terms[1]}이다.'):
            admission=classification_admission(form,item['text']) or {}
            if admission.get('confirmation_eligible') and admission.get('polarity')=='positive':return None
    candidates=[]
    for v in verdicts:
        claim=v.get('claim') or ''; item=v.get('evidence') or {}; text=item.get('text') or ''
        if (v.get('verification_method')!='nli' or v.get('label')!='supported' or v.get('human_reviewed')
                or v.get('confidence',0)<.9 or not claim or claim not in answer or not _source(item,primary=True)
                or _BLOCK.search(text)):
            continue
        if any(e.get('source_url')==item.get('source_url') and text in e.get('text','') and
                len(e['text'])<=2400 and _BLOCK.search(e['text']) for e in items):continue
        anchor=re.match(rf'\s*{name}(?:\([^()\n]{{1,80}}\))?(?:은|는|이|가)\s+',text)
        if not anchor or not (lineage:=_CHAIN.fullmatch(text[anchor.end():])) or lineage['p']!='Chordata':continue
        actual=_class(lineage['c'])
        if not actual or lineage['class'] not in _CLASSES[lineage['c']][1]:continue
        if actual['record_id']==target['record_id']:return None
        family_scope=rf'(?:{re.escape(lineage["family"])}에\s*속하는\s+)?'
        if not re.fullmatch(rf'{name}(?:은|는|이|가)\s+{family_scope}{re.escape(lineage["form"])}(?:이다|입니다)[.!。]?',claim):continue
        raw_row=next((r for r in v.get('relation_checks',[]) if not r.get('held') and
            (raw:=r.get('raw_prediction') or {}).get('model') and raw.get('label')=='supported'
            and raw.get('confidence',0)>=.9 and not raw.get('requires_review') and
            valid_input_snapshot(snap:=r.get('input_snapshot')) and snap['premise']==text and snap['hypothesis']==claim),None)
        if not raw_row:continue
        binding=next((b for e in items if (b:=_identity(scope,lineage['family'],e))),None)
        if not binding:continue
        candidates.append({'method':'same-backbone-class-exclusion-v134','verified_direct_answer':'no',
            'subject':scope['subject'],'shared_family':lineage['family'],'identity':binding,
            'observed_class':actual,'requested_class':target,'source_url':item['source_url'],'original_quote':text,
            'supported_claim':claim,'membership_input_sha256':raw_row['input_snapshot']['input_sha256'],
            'is_nli_verdict':False,'changes_body_verdicts':False,'truth_judgment':False})
    if len({p['observed_class']['record_id'] for p in candidates})!=1:return None
    return candidates[0]


def apply_taxonomic_exclusion(polarity, proof):
    if not proof:return polarity
    return {**polarity,'direct_nli_audit':dict(polarity),'status':'confirmed_relation','requires_review':False,
            'lead':'아니요','expected_relation':'refuted','verified_direct_answer':'no',
            'confirmation_method':proof['method'],'taxonomic_exclusion_proof':proof,
            'note':'원래 문장의 직접 NLI와 별도로, 같은 대상을 연결한 뒤 같은 분류 목록에서 서로 다른 강을 확인했습니다. 답변 본문의 NLI 판정은 바꾸지 않았습니다.'}
