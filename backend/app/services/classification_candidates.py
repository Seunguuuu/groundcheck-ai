"""Budget priority for copied source relations, never truth or NLI permission.

Only narrow classification questions use this policy. Other forms retain their
existing allocation. Context may mention another class; that does NOT establish
that the requested class is excluded. Full, unchanged passages go downstream.
"""
import re
from app.services.classification_relevance import classification_terms
from app.services.nli_input import plain_inline
from app.services.definition_context import named_head, ACTORS
from app.services.membership_context import source_sentences


def nominal_list(text):
    plain,_=plain_inline(text)
    lines=[s.strip() for s in plain.splitlines() if s.strip()]
    return bool(lines and all(re.match(r'^[-*+]\s+',s) and not re.search(
        r'(?:이다|입니다|아니다|아닙니다|한다|합니다|된다|됩니다|있다|있습니다|없다|없습니다|않는다|않습니다)(?=[.!。](?:\s|$)|\s*$)',s)
        for s in lines))


def subject_relation_context(subject,text):
    """Same-subject classification syntax for DISCOVERY priority only.

    Keep qualifications in the original parent. No relation is inferred from
    bare negation, a habitat description, another actor, or an infobox label.
    """
    plain,_=plain_inline(text)
    if len(plain)>1600:return False
    sentences=source_sentences(plain)
    if not sentences:return False
    first=sentences[0][0];head=named_head(first)
    if not head or head['subject']!=subject:return False
    body=first[head.end():]
    actors=list(ACTORS.finditer(body))
    if any(not (m[1]=='속하' and re.search(r'에\s*$',body[:m.start()])) for m in actors):return False
    # Grammatical relation markers, not a list of entity answers/classes.
    return bool(re.search(r'에\s*속(?:하|한)|(?:으로|로)\s*분류|의\s*(?:일종|총칭|한\s*종류)',body))


def classification_candidate_role(question,text):
    terms=classification_terms(question)
    result={'priority':0,'role':'background','truth_judgment':False,
        'changes_completion_policy':False,'source_rewritten':False}
    if not terms:return dict(result,role='legacy_question_form')
    if nominal_list(text):return dict(result,priority=-1,role='nominal_list')
    # Reuse the existing whole-parent guard. Relevance must not manufacture
    # conclusion permission, relax thresholds or interpret model scores.
    from app.services.classification_admission import classification_admission
    gate=classification_admission(question,text)
    if gate and gate['confirmation_eligible']:
        return dict(result,priority=3,role='requested_relation')
    if subject_relation_context(terms[0],text):
        return dict(result,priority=2,role='subject_classification_context')
    return result
