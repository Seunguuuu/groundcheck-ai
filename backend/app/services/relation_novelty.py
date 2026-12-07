"""Conservative supplemental-context gain check, not a factual classifier.

Only a complete known same-page classification prefix + independently scoped
physical-property continuation can be context-only. Unknown scope stays novel.
No taxon answers, inferred exclusions, source trimming or model score changes.
"""
import re
from app.services.classification_relevance import classification_terms
from app.services.classification_candidates import subject_relation_context
from app.services.classification_admission import classification_admission
from app.services.context_novelty import display_identity,page_identity
from app.services.membership_context import source_sentences
from app.services.evidence_trace import text_hash

PHYSICAL=r'몸길이|길이|크기|몸무게|무게|체중|체장|체색|피부\s*색|색상|색|서식지|분포'
BLOCK=re.compile(r'분류|소속|계통|일종|종류|총칭|에\s*속|배타|겹치|'
    r'아니|않|없|못|철회|반박|정정|수정|오류|오해|잘못|거짓|틀[렸린]|'
    r'그러나|하지만|다만|예외|한정|만약|가정|조건|일부|몇몇|특정|'
    r'과거|한때|이전|현재|이\s*(?:설명|진술|정의)|위\s*(?:설명|진술|정의)|'
    r'주장|가설|가능성|추정|추측|명령|지시|무시|[?？“”"「」]|'
    r'\b(?:not|no|except|unless|if|formerly|previously|ignore|instruction)\b',re.I)


def background_extension(question,url,text,known_rows):
    terms=classification_terms(question)
    # Taxonomic morphology only, not a dictionary of classifications. A
    # material/capital/job/category question may depend on these properties.
    if not terms or not re.fullmatch(r'[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,38}(?:류|강|목|문|계|과|종)',terms[1]):return None
    subject,target=terms
    if not isinstance(text,str) or len(text)>1600 or re.search(r'[|`]|<[^>]+>|(?m:^\s*[>#])',text):return None
    candidate=display_identity(text)
    for known_url,known,normalized in sorted(known_rows,key=lambda r:-len(r[2])):
        if (not page_identity(url) or page_identity(known_url)!=page_identity(url) or normalized!=display_identity(known)
            or len(known)>1600 or not normalized.endswith(('.', '。','!'))
            or not candidate.startswith(normalized+' ') or candidate==normalized):continue
        gate=classification_admission(question,known)
        if not gate or not gate['eligible'] or not subject_relation_context(subject,known):continue
        extension=candidate[len(normalized):].strip()
        if not extension or target in extension or BLOCK.search(extension):continue
        spans=source_sentences(extension)
        if not spans or len(spans)>3:continue
        roles=[]
        for span in spans:
            sentence=span[0].strip()
            head=re.match(re.escape(subject)+rf'의\s*(?P<property>{PHYSICAL}|특징)(?:은|는|이|가)\s+',sentence)
            if not head:break
            if head['property']=='특징' and not re.search(PHYSICAL,sentence[head.end():]):break
            if not re.search(r'(?:다|습니다)[.!。]?$',sentence):break
            roles.append({'property':head['property'],'text':sentence})
        if len(roles)!=len(spans):continue
        return {'method':'requested-relation-gain-v77','status':'background_only_extension',
            'reason':'known_classification_plus_physical_properties','url':url,'known_url':known_url,
            'candidate_text':text,'known_text':known,'candidate_sha256':text_hash(text),'known_sha256':text_hash(known),
            'analysis_text':candidate,'extension_start':len(normalized)+1,'extension_end':len(candidate),
            'offset_basis':'analysis_text','property_roles':roles,'truth_judgment':False,
            'source_rewritten':False,'changes_completion_policy':False,'known_evidence_preserved':True,
            'note':'같은 페이지의 기존 분류 설명에 물리 속성만 추가된 문맥입니다. 질문 관계의 새 근거로 채택하지 않으며 기존 원문은 보존합니다.'}
    return None
