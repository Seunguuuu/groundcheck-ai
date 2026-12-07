"""Bind a trailing reported count, not all predicates of a paragraph."""
import re
from app.services.definition_context import named_head,classification_only_claim,BLOCK
from app.services.nli_input import plain_inline

COUNT=re.compile(r'[,，]\s*(?:(?:현재|지금|약|대략|모두|총)\s*)*'
    r'(?P<count>\d[\d,]*(?:\.\d+)?\s*(?:종|개|명|건|곳|대|마리))'
    r'\s*(?:정도|가량|이상|이하)?(?:가|이|는|은)?\s*알려져\s*있(?:다|습니다)[.!。]?\s*$')


def count_qualification_scope(claim,source):
    plain,steps=plain_inline(source);head=named_head(plain);match=COUNT.search(plain)
    if not head or not match or not classification_only_claim(claim,head['subject']):return None
    if re.search(r'\d|종수|개수|수량|몇|수천|수만|한\s*종|두\s*종|세\s*종',claim):return None
    prefix=plain[:match.start()]
    if (BLOCK.search(prefix) or re.search(r'알려|전해|전승|일설|주장|견해|추정|추측|가설',prefix)
        or not re.search(r'(?:로서|으로서|이며|이고|이자|이다|입니다)\s*$',prefix)):return None
    return {'method':'count-qualification-scope-v68','attribute':'count','subject':head['subject'],
        'count_text':match['count'],'count_start':match.start('count'),'count_end':match.end('count'),
        'qualification_start':match.start(),'qualification_end':match.end(),
        'plain_text':plain,'offset_basis':'attribute_scope.plain_text','preprocessing_steps':steps,
        'truth_judgment':False,'note':'종수·개수의 전언 한정을 분류 주장에 전파하지 않았습니다. 해당 분류의 진위는 별도 검증 대상입니다.'}
