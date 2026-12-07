"""Treat explicit dates of different events as non-comparable, not as agreement."""
import re

from app.services.nli_input import plain_inline


_YEAR=re.compile(r'(?<!\d)(?:1[0-9]{3}|20[0-9]{2})\s*년(?!대|째|간)')
_EVENTS={
    'first_construction':r'창건|(?:최초|처음)\s*(?:으로\s*)?(?:건설|건립|지어|지었|세워|세웠|만들)',
    'reconstruction':r'중건|재건|복원|다시\s*(?:건설|건립|지어|지었|세워|세웠|만들)',
    'destruction':r'소실|전소|파괴|불(?:타|탄)',
    'announcement':r'발표|공표|공고',
    'effective_start':r'시행|발효|효력(?:이)?\s*(?:발생|시작)',
    'discovery':r'발견|발굴',
    'public_release':r'공개|출시|공개되',
}
_UNCERTAIN=re.compile(r'추정|추측|가정|미정|논란|설에 따르면|예정|연기되|하려다|아닌|(?:않|아니|미뤄|없)(?:았|었|다|음|는다|습니다)|[?？]')


def _events(text):
    return {key for key,pattern in _EVENTS.items() if re.search(pattern,text)}


def _dated_events(text):
    return set(dated_event_years(text))


def dated_event_years(text):
    plain,_=plain_inline(text)
    if not 10<=len(plain)<=1600 or _UNCERTAIN.search(plain):return {}
    years={}
    for sentence in re.split(r'(?<=[.!?。])\s+|\n',plain):
        dates=list(_YEAR.finditer(sentence))
        if not dates:continue
        parts=[]
        for idx,date in enumerate(dates):
            right=sentence[date.end():dates[idx+1].start() if idx+1<len(dates) else len(sentence)]
            parts.append(_events(right))
        # A single dated event may appear before the date (e.g. ... 것은 1395년).
        # Never resolve multiple competing events just by nearest keywords.
        if len(dates)==1:
            parts[0]|=_events(sentence[:dates[0].start()])
        if any(len(part)!=1 for part in parts):return {}
        for date,part in zip(dates,parts):
            years.setdefault(next(iter(part)),set()).add(int(date.group()[:4]))
    # If an unbound event is mentioned, don't use the heuristic to hide an
    # actual contradiction involving that event in another part of this window.
    return years if set(years)==_events(plain) else {}


def requested_dated_event(question):
    if not (_YEAR.search(question) or re.search(r'연도|언제|시점|몇\s*년',question)):return None
    requested=_events(question)
    return next(iter(requested)) if len(requested)==1 else None


def distinct_date_events(question,left,right):
    if not (requested:=requested_dated_event(question)):return None
    a,b=dated_event_years(left),dated_event_years(right)
    if not a or not b or (requested in a)==(requested in b):return None
    shared=set(a)&set(b)
    return {'method':'dated-event-scope-v141' if shared else 'dated-event-scope-v133','action':'distinct_dated_events',
            'requested_event':requested,'left_events':sorted(a),'right_events':sorted(b),
            'background_date_disagreements':[{'event':e,'left_years':sorted(a[e]),'right_years':sorted(b[e])}
                for e in sorted(shared) if a[e]!=b[e]],
            'truth_judgment':False,'agreement_assessed':False,'raw_prediction_rewritten':False}


def event_answer_sources(question, requirements, passages):
    """Use a whole, bounded institutional statement only for the requested event."""
    from app.services.completion_policy import evidence_quality_reason, source_tier
    from app.services.answer_extraction import direct_named_subject
    from app.services.question_planning import literal_subject
    if len(requirements)!=1 or not (event:=requested_dated_event(question)):return []
    subject=requirements[0].get('subject')
    if not subject or not literal_subject(subject,question):return []
    clean=[]; seen_years=set()
    for item in passages:
        raw=item['text']
        if not literal_subject(subject,raw):continue
        dates=dated_event_years(raw)
        if event not in dates:continue
        seen_years.update(dates[event])
        if (set(dates)=={event} and source_tier(item)>=3 and item.get('source_url')
                and direct_named_subject(subject,raw,'year',question) and not evidence_quality_reason(raw,item['source_url'])):
            clean.append(item)
    return clean if len(seen_years)==1 else []
