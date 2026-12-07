"""Bound a deictic exception to its immediately preceding rule.

Only an exact, directly fetched article is eligible. The derived premise is
used for one extra local model comparison, never stored as an original quote.
"""
import re

from app.services.evidence_trace import input_snapshot
from app.services.nli import safe_prediction


_HEADER=r'[가-힣]{2,40}\s+제\d+조(?:의\d+)?'
_CONDITION=r'(?P<when>[^.!?;]{3,100}?)\s*때에는\s*'
_BINARY_OPERATIONS={'산입','포함','제외'}


def _normal(value):
    return ' '.join(value.split())


def _object(value):
    return re.sub(r'(?:은|는|을|를)$','',value.strip())


def exception_scope(evidence,claim,official):
    if (not isinstance(official,dict) or official.get('status')!='exact_article_found'
        or evidence.source_type!='government' or not evidence.source_url
        or evidence.source_url!=official.get('url') or evidence.text!=official.get('text')):
        return None
    # No different subsections, nested exceptions, conjunction of obligations,
    # obligation inversions, or cross-law inference.
    source=re.fullmatch(rf'(?P<header>{_HEADER})(?:\([^().]{{1,40}}\))?\s+{_CONDITION}'
        r'(?P<object>[가-힣]+(?:\s+[가-힣]+){0,3})\s+(?P<verb>[가-힣]{2,10})하지\s+아니한다\.\s*'
        r'(?:그러나|다만)\s+(?:그\s+)?(?P<exception>[^.!?;]{3,100}?)\s*때에는\s+그러하지\s+아니하다\.',
        _normal(evidence.text))
    if (not source or source['verb'] not in _BINARY_OPERATIONS
          or re.search(r'또한|및|이외|제외|아니|않|미만|초과|이상|이하',source['exception'])):
        return None
    h=re.fullmatch(rf'(?P<header>{_HEADER})(?:상|에\s+따르면|에\s+따라)\s+(?P<when>[^.!?;]{{3,100}}?)\s*때에는\s+'
        r'(?P<object>[가-힣]+(?:\s+[가-힣]+){0,3})\s+(?P<verb>산입|포함|제외)(?P<end>한다|하지\s+(?:아니한다|않는다))\.',_normal(claim))
    owner=_object(source['object'])
    unqualified=re.sub(r'^\S+의\s+','',owner)
    if (not h or h['header']!=source['header'] or h['when']!=source['exception']
        or _object(h['object']) not in {owner,unqualified} or h['verb']!=source['verb']):
        return None
    return (f"{source['header']}에서 {source['when']} 때, "
            f"{source['exception']} 때에는 {source['object']} {source['verb']}한다.",
            'supported' if h['end']=='한다' else 'refuted')


def recheck(nli,evidence,claim,official,raw):
    if raw.get('label') not in {'supported','refuted','neutral'} or raw.get('requires_review') or not raw.get('model'):
        return raw,None
    scoped=exception_scope(evidence,claim,official)
    if not scoped:return raw,None
    derived,expected=scoped
    if raw['label']==expected:return raw,None
    check=safe_prediction(nli.predict,derived,claim,require_probabilities=False)
    accepted=(check.get('model')==raw['model'] and check.get('label')==expected and
              check.get('confidence',0)>=.8 and not check.get('requires_review'))
    receipt={'method':'exact-article-exception-scope-v122','status':'confirmed_by_second_nli' if accepted else 'review',
             'input_snapshot':input_snapshot(derived,claim),'prediction':check,
             'source_url':evidence.source_url,'derived_input_is_original':False,'scoped_relation':expected}
    if accepted:return check,receipt
    return {**raw,'label':'neutral','confidence':0.,'probabilities':{'supported':0.,'refuted':0.,'neutral':1.},
            'requires_review':True},receipt
