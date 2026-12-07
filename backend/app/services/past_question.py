"""Bounded past-tense question inflection, never answer/event substitution."""
import re


def past_polar_proposition(question):
    if not isinstance(question,str):return None
    value=question.strip()
    if not 5<=len(value)<=350:return None
    # Negative/tag/compound/conditional questions are not a single safe yes/no
    # assertion. Retain the old held behavior rather than stripping their scope.
    if re.search(r'[\n;,，"“”{}<>]|그리고|아니면|또는|혹은|만약|다면|라면|경우|'
                 r'아니었나요|않았나요|못했나요|없었나요|'
                 r'언제|몇\s*(?:년|번|개)|어느|어디|무엇|무슨|어떤|누가|누구|왜|어떻게|얼마|'
                 r'(?<![가-힣])(?:안|못)\s+',value):return None
    # Keep the entire inflected stem. A syllable with final ㅆ followed by
    # 나요 covers contracted past forms too (e.g. 졌/왔/웠/셨), without a
    # dictionary of events or an ever-growing list of expected questions.
    # 있 is present existential and 겠 is modal/future: neither is past.
    match=re.fullmatch(r'(?P<stem>.{2,330})(?P<last>[가-힣])나요[?？]?\s*',value)
    if match and match['last'] not in {'있','겠'} and (ord(match['last'])-0xAC00)%28==20:
        return match['stem']+match['last']+'습니다'
    return None
