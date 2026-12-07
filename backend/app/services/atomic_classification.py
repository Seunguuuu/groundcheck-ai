"""Bounded equivalent split of generated nominal assertions, never premises."""
import re
from app.services.definition_context import named_head,BLOCK


def atomic_classification_facts(text):
    head=named_head(text)
    if not head or BLOCK.search(text):return [text]
    found=re.fullmatch(r'(?P<class>[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39})(?P<particle>이|가)\s*아닌\s+'
        r'(?P<other>[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,69}?)'
        r'(?P<ending>이다|입니다|(?:으?로)\s*알려져\s*(?:있다|있습니다))[.!。]?\s*',text[head.end():])
    if not found:return [text]
    other=found['other'];ending=found['ending']
    if re.search(r'아니|않|없|못|이며|이고|때문|따라|이라고|이라는|의|또는|혹은',other):return [text]
    prefix=text[:head.end()];old=found['class']+found['particle']
    if '알려져' in ending:
        report=re.search(r'알려져\s*(?:있다|있습니다)',ending)[0]
        return [prefix+old+' 아닌 것으로 '+report+'.',prefix+other+ending+'.']
    return [prefix+old+(' 아닙니다.' if ending=='입니다' else ' 아니다.'),prefix+other+ending+'.']
