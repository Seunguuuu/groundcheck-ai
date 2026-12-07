"""Bound explicit taxonomic noun modifier, not arbitrary possessive nouns."""
import re
from app.services.definition_context import named_head, BLOCK
from app.services.membership_context import TEMPORAL
from app.services.classification_aliases import alias_guard_scope


def taxonomic_nominal(plain, target):
    guarded,_=alias_guard_scope(plain)
    if len(plain)>500 or BLOCK.search(guarded) or TEMPORAL.search(guarded):return None
    head=named_head(plain)
    # Morphological class markers, not a named-class or answer dictionary.
    if not head or not re.fullmatch(r'[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,38}(?:류|강|목|문|계|과|군|종)',target):return None
    parent=r'[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39}'
    found=re.fullmatch(r'(?:(?P<parent>'+parent+r')에\s*속하는\s+)?'
        +r'(?P<class>'+re.escape(target)+r')의\s*(?P<head>동물|식물|생물|분류군)'
        +r'(?:이다|입니다)[.!。]?\s*',plain[head.end():])
    if not found:return None
    return {'method':'taxonomic-nominal-role-v73','subject':head['subject'],
        'requested_class':target,'nominal_head':found['head'],'polarity':'positive',
        'class_start':head.end()+found.start('class'),'class_end':head.end()+found.end('class'),
        'plain_text':plain,'offset_basis':'taxonomic_nominal.plain_text',
        'requires_nli':True,'truth_judgment':False,'source_rewritten':False}
