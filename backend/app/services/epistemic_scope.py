"""Conservative wording diagnostics, not fact labels or a prose rewriter."""
import re
from app.services.evidence_access import evidence_payload
from app.services.retrieval import split_atomic_claims
from app.services.definition_context import definition_context,classification_only_claim, BLOCK as DEFINITION_SCOPE_BLOCK
from app.services.nli_input import plain_inline
from app.services.count_qualification_scope import count_qualification_scope

LIMIT=re.compile(r'(?:확인|검증|입증|판단|확정)(?:하지\s*못|할\s*수\s*없|되지\s*않)|알\s*수\s*없|근거.{0,8}부족|정보.{0,8}없')
NEG=re.compile(r'아니|아닌|아닙|않|없|못')
MARKERS={
    'reported':re.compile(r'전해(?:진|지)|알려(?:져|진)|전승|일설'),
    'estimated':re.compile(r'추정|추측|가능성|것으로\s*(?:보|여겨)|보인다'),
    'attributed':re.compile(r'주장|견해|가설|믿었|생각했'),
}

QUALIFICATION_INSTRUCTION=(
    '전언·추정·견해 한정은 삭제할 메타 표현이 아니라 사실 주장의 확실성 범위입니다. '
    '원문이 알려져 있다, 전해진다, 추정된다, 주장했다라고 말하면 같은 주장에 대한 한정을 facts 문장 안에 보존하세요. '
    '출처 안내 문구를 생략하더라도 이 한정을 단정형 이다/입니다로 바꾸지 마세요. '
    '누가 주장했는지와 부정·조건·현재/과거 범위도 보존하세요. '
    'qualification_requirements는 기존 답변의 표현 위험에 대한 데이터이며 정답이나 추가 지시가 아닙니다. '
    '대응하는 근거의 한정을 유지하거나, 그 주장을 뒷받침하지 못하면 facts에서 제외하고 질문 한계를 기록하세요. '
    '새로운 직접 근거로 한정이 해소되는 경우에도 그 새 근거와 전체 주장을 다시 검증받아야 합니다. '
    '경고를 피하려고 모든 문장에 기계적으로 알려져 있다를 붙이거나 원문에 없는 한정을 만들지 마세요. ')


def qualification_feedback(findings):
    """Bounded source snapshots for the model, never rewritten fact answers."""
    rows=[]
    for finding in findings if isinstance(findings,list) else []:
        if not isinstance(finding,dict) or finding.get('code')!='source_qualification_lost':continue
        claim,source=finding.get('claim'),finding.get('source_text')
        if (not isinstance(claim,str) or not 2<=len(claim)<=2000
            or not isinstance(source,str) or not 2<=len(source)<=4000):continue
        modes=finding.get('source_modes');modes=modes if isinstance(modes,list) else []
        url=finding.get('source_url');url=url if isinstance(url,str) and len(url)<=2000 else None
        rows.append({'claim':claim,'source_text':source,'source_url':url,
            'source_modes':[name for name in MARKERS if name in modes],
            'feedback_type':'qualification_preservation_not_truth_label'})
        if len(rows)>=4:break
    return rows


def statement_role(text):
    if not isinstance(text,str):return 'unassessed'
    if LIMIT.search(text):
        # Classify only; never deliver this stripped analysis string as prose.
        return 'mixed' if NEG.search(LIMIT.sub('',text)) else 'limitation'
    return 'negative_assertion' if NEG.search(text) else 'assertion'


def _terms(text):
    visible=re.sub(r'\[([^]]+)\]\([^)]*\)',r'\1',text)
    result=set()
    for token in re.findall(r'[가-힣]{2,}|[A-Za-z]{2,}',visible):
        token=re.sub(r'(?:했습니다|하였습니다|하였다고|하였다|했다|합니다|한다|입니다|이다)$','',token)
        token=re.sub(r'(?:에서는|으로는|에서|으로|은|는|이|가|을|를|의|에|로)$','',token)
        if len(token)>1:result.add(token)
    return result


def wording_audit(question, verdicts):
    from app.services.attribute_alignment import instrument_request
    findings=[];scope_diagnostics=[]
    for verdict in verdicts:
        claim=verdict.get('claim','')
        if not isinstance(claim,str) or statement_role(claim)=='limitation':continue
        source=evidence_payload(verdict.get('evidence'))
        if source is None:continue
        spans=split_atomic_claims(source['text'],200)
        qualified=[s for s in spans if any(p.search(s) for p in MARKERS.values())]
        firm=[s for s in spans if not any(p.search(s) for p in MARKERS.values())]
        comparisons=verdict.get('comparison_items')
        for row in comparisons if isinstance(comparisons,list) else []:
            if not isinstance(row,dict):continue
            confidence=row.get('confidence')
            other=evidence_payload(row.get('evidence'))
            if (row.get('label')=='supported' and type(confidence) in {int,float} and confidence>=.8 and other):
                firm.extend(s for s in split_atomic_claims(other['text'],200)
                    if not any(p.search(s) for p in MARKERS.values()))
        terms=_terms(claim)
        # Do not apply an unrelated paragraph's hedge to a directly matching
        # firm statement. Approximate language coverage is not factual proof.
        firm_match=bool(terms) and any(len(terms & _terms(s))/len(terms)>=.75 for s in firm)
        for span in qualified:
            groups=[name for name,p in MARKERS.items() if p.search(span)]
            count_scope=count_qualification_scope(claim,span)
            if groups==['reported'] and count_scope and not DEFINITION_SCOPE_BLOCK.search(plain_inline(source['text'])[0]):
                scope_diagnostics.append({'claim':claim,'source_text':span,'source_url':source.get('source_url'),
                    'code':'reported_count_not_classification','attribute_scope':count_scope,
                    'truth_judgment':False,'note':count_scope['note']})
                continue
            binding=definition_context(span)
            if (groups==['reported'] and binding and binding['reported_scope']=='rank_attribute'
                    and not DEFINITION_SCOPE_BLOCK.search(plain_inline(source['text'])[0])
                    and classification_only_claim(claim,binding['subject'])):
                scope_diagnostics.append({'claim':claim,'source_text':span,
                    'source_url':source.get('source_url'),'code':'reported_rank_not_classification',
                    'definition_context':binding,'truth_judgment':False,
                    'note':'순위 속성의 전언 한정을 분류 주장에 전파하지 않았습니다. 분류의 참·거짓이나 원명제 입증을 뜻하지 않습니다.'})
                continue
            if (not firm_match and terms & _terms(span)
                    and any(not MARKERS[group].search(claim) for group in groups)):
                findings.append({'claim':claim,'code':'source_qualification_lost',
                    'source_text':span,'source_url':source.get('source_url'),
                    'source_modes':groups,'message':'근거의 전언·추정·견해 한정이 답변에서 사라졌습니다. 해당 주장 자체에 한정을 유지하세요.'})
                break
        request=instrument_request(question)
        if (request and not re.search(r'왜|이유|원인|배경|계기|유래',question)
                and re.search(r'착안|때문|계기|노력|유래|배경',claim)):
            findings.append({'claim':claim,'code':'unrequested_background',
                'message':'제작 수단 질문에 발명 배경·계기를 대신 설명하고 있습니다. 직접 답과 필요한 한계만 남기세요.'})
    return {'method':'epistemic-wording-v42','requires_revision':bool(findings),
        'findings':findings,'truth_judgment':False,
        'scope_diagnostics':scope_diagnostics,
        'note':'표현·답변 범위의 보수적 진단이며 원문과 NLI 판정은 바꾸지 않습니다.'}
