"""One explicit subject's negative/positive contrast, never class disjointness."""
import re
from app.services.definition_context import named_head,BLOCK,ALIAS,_safe_aliases
from app.services.membership_context import TEMPORAL
from app.services.classification_aliases import alias_guard_scope

CLASS=r'[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39}'


def contrast_relation(plain,subject,target):
    guard,_=alias_guard_scope(plain)
    if len(plain)>500 or BLOCK.search(guard) or TEMPORAL.search(guard):return None
    head=named_head(plain)
    if not head or head['subject']!=subject:return None
    requested=r'(?P<negative>'+re.escape(target)+r')(?P<negative_aliases>'+ALIAS+r')'
    other=r'(?P<positive>'+CLASS+r')(?P<positive_aliases>'+ALIAS+r')'
    patterns=[
        ('copular_contrast',requested+r'(?:이|가)?\s*아니(?:고|며|라)\s+'+other+r'(?:이다|입니다)'),
        ('membership_contrast',requested+r'에\s*속하지\s*않(?:고|으며)\s+'+other+r'에\s*속(?:한다|합니다)'),
        ('classification_contrast',requested+r'(?:으로|로)\s*분류되지\s*않(?:고|으며)\s+'
            +other+r'(?:으로|로)\s*분류(?:된다|됩니다)')]
    for form,pattern in patterns:
        match=re.fullmatch(pattern+r'[.!。]?\s*',plain[head.end():])
        if not match or not _safe_aliases(match['negative_aliases']+match['positive_aliases']):continue
        conflict=match['positive']==target
        return {'method':'explicit-negative-contrast-v74','form':form,'subject':subject,
            'requested_class':target,'other_class':match['positive'],
            'polarity':'unknown' if conflict else 'negative','self_opposing':conflict,
            'negative_class_start':head.end()+match.start('negative'),
            'negative_class_end':head.end()+match.end('negative'),
            'positive_class_start':head.end()+match.start('positive'),
            'positive_class_end':head.end()+match.end('positive'),
            'plain_text':plain,'offset_basis':'contrast_relation.plain_text',
            'requires_nli':True,'truth_judgment':False,'source_rewritten':False}
    return None
