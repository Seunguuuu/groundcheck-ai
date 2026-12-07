"""Explicit past-misclassification correction, not class disjointness knowledge.

Only one bounded, full source statement with an explicit subject and a firm
current reclassification is admitted. The unchanged parent still goes to NLI.
"""
import re
from app.services.classification_relevance import classification_terms
from app.services.definition_context import named_head,_safe_aliases
from app.services.nli_input import plain_inline

GUARD=re.compile(r'만약|가정|가상|일부|몇몇|특정|추정|추측|가능|주장|믿|라고|라는|다면|라면|'
    r'일\s*수|일지도|모형|비유|허구|명령|지시|무시|철회|반박|예외|제외|한정|'
    r'알려|전해|않|없|못|아니|[?？“”"「」]')
CLASS=r'[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39}'


def classification_correction(question,text):
    terms=classification_terms(question)
    if not terms:return None
    subject,target=terms;plain,steps=plain_inline(text)
    if len(plain)>500 or GUARD.search(plain):return None
    head=named_head(plain)
    if not head or head['subject']!=subject or not _safe_aliases(plain[:head.end()]):return None
    # No sentence cherry-picking or inherited subject across unrelated prose.
    found=re.fullmatch(r'(?:과거(?:에는?)?|예전(?:에는?)?|한때)\s*'
        +r'(?P<old>'+CLASS+r')(?:으?로)\s*오인(?:되었으나|됐으나|되었지만|됐지만)\s*[,，]?\s*'
        +r'현재(?:에는?|는)?\s*(?P<new>'+CLASS+r')(?:으?로)\s*분류(?:된다|됩니다)[.!。]?\s*',plain[head.end():])
    if not found or found['old']!=target or found['new'] in {subject,target}:return None
    return {'method':'explicit-classification-correction-v69','subject':subject,'requested_class':target,
        'current_class':found['new'],'polarity':'negative','plain_text':plain,
        'old_class_start':head.end()+found.start('old'),'old_class_end':head.end()+found.end('old'),
        'new_class_start':head.end()+found.start('new'),'new_class_end':head.end()+found.end('new'),
        'offset_basis':'correction_context.plain_text','preprocessing_steps':steps,
        'requires_nli':True,'truth_judgment':False,'synthetic_premise_allowed':False}
