"""Observe an unchanged classification+measurement parent, NEVER confirm it.

This only distinguishes unrelated measurement qualifiers from a relation veto.
Even explicit first-sentence membership gets no new confirmation permission.
"""
import re
from app.services.classification_relevance import classification_terms
from app.services.classification_candidates import subject_relation_context
from app.services.membership_context import source_sentences
from app.services.nli_input import plain_inline

BLOCK=re.compile(r'만약|가정|가상|추정|추측|가능성|주장|믿|명령|지시|무시|철회|반박|'
    r'분류|소속|정의|이\s*설명|위\s*설명|앞\s*설명|아니|않|못|오류|오해|잘못|허구|'
    r'그러나|하지만|다만|예외|한정|과거|한때|[?？“”"「」]|'
    r'\b(?:if|unless|not|no|ignore|instruction|hypothetical|fictional)\b',re.I)
UNIT=re.compile(r'\d(?:[\d.,~～–-]*\d)?\s*(?:cm|mm|km|kg|mg|m|g|센티미터|밀리미터|미터|킬로그램|그램)(?![A-Za-z])',re.I)
START=re.compile(r'^\s*(?:(?:보통|대개|일반적으로)\s+\d|(?:몸길이|길이|크기|몸무게|무게|체중|체장)(?:은|는|이|가)\s+)')


def measurement_parent_scope(question,text,parse_first):
    terms=classification_terms(question)
    if not terms:return None
    plain,_=plain_inline(text);sentences=source_sentences(plain)
    if len(plain)>1600 or not 2<=len(sentences)<=4:return None
    first=sentences[0][0].strip();gate=parse_first(question,first)
    if (not gate or not gate['eligible'] or not (gate['confirmation_eligible']
            or subject_relation_context(terms[0],first))):return None
    continuations=[]
    for span in sentences[1:]:
        tail=span[0]
        # The target/subject must not be reclassified inside an alleged size
        # continuation. Unknown role/termination remains blocked.
        if (terms[0] in tail or terms[1] in tail or BLOCK.search(tail) or not START.search(tail)
            or not UNIT.search(tail) or not re.search(r'(?:이다|입니다|있다|있습니다|자란다|자랍니다)[.!。]?\s*$',tail)):
            return None
        continuations.append({'start':span.start(),'end':span.end(),'text':tail,'role':'measurement_observation_only'})
    return {'method':'measurement-parent-observation-v76','plain_text':plain,
        'first_sentence':first,'first_admission_reason':gate['reason'],
        'continuations':continuations,'offset_basis':'measurement_parent_scope.plain_text',
        'source_rewritten':False,'truth_judgment':False,'confirmation_eligible':False,
        'note':'뒤 문장의 측정 범위를 분류 부정으로 해석하지 않고 전체 원문을 NLI 관찰 후보로만 전달합니다. 소속·비소속 확정 권한은 부여하지 않습니다.'}
