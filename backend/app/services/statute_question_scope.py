"""Conservative question-to-article comparison; never a neural model score."""
import re
from urllib.parse import urlsplit

from app.schemas import Evidence
from app.services.statute_exception_nli import exception_scope

_CIRCLED='①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'
_HEADER=r'(?P<law>[가-힣]{2,40})\s+(?P<article>제\d+조(?:의\d+)?)(?:\s*제(?P<paragraph>\d+)항)?(?:에\s*따르면|에서는|은|는|에서)\s*'


def _paragraph(text, official, number):
    heading=official['law']+' '+official['article']
    matched=re.match(re.escape(heading)+r'(?:\([^\n()]{1,60}\))?(?=\s|['+_CIRCLED+r'])\s*',text)
    if not matched:return None
    body=text[matched.end():]
    if number is None:return body if not any(c in body for c in _CIRCLED) else None
    if not 1<=number<=len(_CIRCLED):return None
    tag=_CIRCLED[number-1]
    spans=re.split(r'(?:^|\n)\s*(['+_CIRCLED+r'])\s*',body)
    parts=[spans[i+1].strip() for i in range(1,len(spans),2) if spans[i]==tag]
    return parts[0] if len(parts)==1 else None


def exact_requested_paragraph(question,evidence,official):
    """Return a verbatim numbered paragraph for the shared comparison path."""
    if not isinstance(official,dict) or official.get('status')!='exact_article_found':return None
    url=urlsplit(official.get('url') or '')
    if (url.scheme,url.netloc)!=('https','www.law.go.kr'):return None
    q=re.match(_HEADER,question.strip())
    if (not q or not q['paragraph'] or (q['law'],q['article'])!=(official.get('law'),official.get('article'))
        or evidence.get('source_type')!='government' or evidence.get('source_url')!=official.get('url')
        or evidence.get('text')!=official.get('text') or not str(evidence.get('source','')).startswith('국가법령정보센터 · ')):
        return None
    return _paragraph(evidence['text'],official,int(q['paragraph']))


def claim_paragraph(question,claim,evidence,official):
    """NLI input only: a claim must cite the identical law/article/paragraph."""
    q=re.match(_HEADER,question.strip()); c=re.match(_HEADER,claim.strip())
    if not q or not c or q.groupdict()!=c.groupdict():return None
    return exact_requested_paragraph(question,evidence,official)


def _scope_names(value):
    value=re.sub(r'의$','',value.strip())
    return frozenset(re.split(r'\s*(?:및|과|와|ㆍ|·)\s*',value))


def _minutes(number,unit):
    return int(number)*(60 if unit=='시간' else 1)


def _compare_scope(question, paragraph, evidence, official):
    # A threshold question asks for the statutory threshold, not eligibility
    # of a named person: other franchise restrictions remain relevant.
    if q:=re.fullmatch(r'(?P<scope>[가-힣 ]{2,35})\s+선거권의\s*나이\s*기준을\s*(?P<n>\d{1,3})세\s*이상으로\s*정하고\s*있나요',question):
        statement,dot,_=paragraph.partition('.')
        clause=statement.strip()+dot
        s=re.fullmatch(r'(?P<n>\d{1,3})세\s*이상의\s*국민은\s*(?P<scope>[가-힣 ㆍ·]{2,35})\s+선거권이\s*있다\.',clause)
        if s and _scope_names(q['scope'])==_scope_names(s['scope']):
            return 'minimum_age',int(q['n'])==int(s['n']),clause,{'proposed':int(q['n']),'required':int(s['n']),'unit':'세'}

    # Parse the entire sentence so another work-duration clause cannot be used
    # for the requested condition. Do not guess when a proviso is present.
    q=re.fullmatch(r'근로시간이\s*(?P<work>\d{1,3})시간인\s*경우\s*휴게시간은\s*(?P<value>\d{1,3})(?P<unit>분|시간)\s*이상이면\s*되나요',question)
    if q and not re.search(r'다만|예외|제외|불구하고|아니한다',paragraph):
        statement,dot,_=paragraph.partition('.')
        clause=statement.strip()+dot
        if (s:=re.fullmatch(r'사용자는\s*근로시간이\s*(?P<rules>.+?)\s*이상의\s*휴게시간을\s*근로시간\s*도중에\s*주어야\s*한다\.',clause)):
            rows=re.split(r'\s*이상,\s*',s['rules'])
            rules=[re.fullmatch(r'(\d{1,3})시간인\s*경우에는\s*(\d{1,3})(분|시간)',row) for row in rows]
            if rules and all(rules) and len({r[1] for r in rules})==len(rules):
                mins=next((_minutes(r[2],r[3]) for r in rules if int(r[1])==int(q['work'])),None)
                amount=_minutes(q['value'],q['unit'])
                if mins is not None:return 'conditioned_minimum',amount>=mins,clause,{'condition_hours':int(q['work']),'proposed':amount,'required':mins,'unit':'분'}

    if re.fullmatch(r'기간이\s*오전\s*(?:0|영)시부터\s*시작하는\s*경우에도\s*첫날은\s*(?:무조건\s*)?빼나요',question):
        # Use the already validated two-clause pattern, never an answer string
        # that merely mentions midnight or a statute number.
        h=f"{official['law']} {official['article']}상 기간이 오전 영시로부터 시작하는 때에는 초일을 산입하지 아니한다."
        check=exception_scope(evidence,h,official)
        if check and check[1]=='refuted':return 'explicit_midnight_exception',False,evidence.text,{}
    return None


def apply_statute_question_scope(question,polarity,verdicts,evidence_candidates,official):
    diagnostic_inputs=[x.get('raw_prediction') or {} for x in polarity.get('comparisons',[]) if isinstance(x,dict)]
    held=[x for x in diagnostic_inputs if x.get('requires_review') or x.get('input_limit_exceeded')]
    # A synthetic whole-article result from the NLI length guard is not an
    # opposing verdict. We may compare a complete scoped clause independently.
    length_only=(polarity.get('status')=='input_diagnostic_review' and bool(held)
                 and all(x.get('input_limit_exceeded') is True for x in held))
    if ((polarity.get('status') not in {'unconfirmed','not_applicable'} and not length_only) or not verdicts
        or any(v.get('label')!='supported' or v.get('verification_method')!='nli' or v.get('confidence',0)<.8 for v in verdicts)
        or not isinstance(official,dict) or official.get('status')!='exact_article_found'):
        return polarity
    q=re.match(_HEADER,question.strip())
    if not q or (q['law'],q['article'])!=(official.get('law'),official.get('article')):return polarity
    url=official.get('url') or ''
    parsed=urlsplit(url)
    if (parsed.scheme,parsed.netloc)!=('https','www.law.go.kr'):return polarity
    try:
        evidence=next(Evidence.model_validate(e) for e in evidence_candidates if e.get('source_url')==url and
                      e.get('source_type')=='government' and e.get('text')==official.get('text') and
                      e.get('source','').startswith('국가법령정보센터 · '))
    except (StopIteration,ValueError):return polarity
    if not any((m:=v.get('evidence') or {}).get('source_url')==url and isinstance(t:=m.get('text'),str)
               and t.strip() and t in evidence.text for v in verdicts):return polarity
    part=_paragraph(evidence.text,official,int(q['paragraph']) if q['paragraph'] else None)
    if not part:return polarity
    scope=_compare_scope(question.strip()[q.end():].rstrip('?？ '),part,evidence,official)
    if not scope:return polarity
    kind,supported,quote,values=scope
    answer='yes' if supported else 'no'
    if polarity.get('proposed_answer') in {'yes','no'} and polarity['proposed_answer']!=answer:return polarity
    if polarity.get('lead') in {'예','아니요','아니오','네'} and (polarity['lead'] in {'예','네'})!=supported:return polarity
    return {**polarity,'status':'confirmed_relation','requires_review':False,'verified_direct_answer':answer,
            'lead':'예' if supported else '아니요','expected_relation':'supported' if supported else 'refuted',
            'note':'공식 조문의 같은 대상·조건을 원래 질문과 직접 대조했습니다. 원시 NLI 판정과 별개입니다.',
            'statute_scope_proof':{'method':'exact-article-question-scope-v124','kind':kind,'source_url':url,
                'original_quote':quote,'article':official['article'],'paragraph':q['paragraph'],'comparison_values':values,
                'uses_answer_as_proof':False,'is_nli_verdict':False,'truth_judgment':False}}
