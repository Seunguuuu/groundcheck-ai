"""Conservative response-scope filter, applied before every generated draft is verified."""
import re

from app.services.claim_coverage import answer_span_inventory
from app.services.event_comparison_scope import dated_event_years, requested_dated_event
from app.services.question_coverage import ATTRIBUTES, answer_scope_issues, focus_matches, question_requirements
from app.services.question_planning import literal_subject
from app.services.reference_sources import claim_subject
from app.services.structured_answer import AnswerText, build_structure, structure_of, validated_structure


_DEPENDENT=re.compile(r'^(?:따라서|그러므로|그러나|하지만|그 결과|그 이유|그중|이때|이 경우|이 조건|이에 따라|그 후|이후|이로 인해|이를|이는|이러한|그러한|반면)\b')
_MULTI=re.compile(r'[?？,，;\r\n]\s*\S|(?:및|그리고|또한|또는|아니면|혹은)\s|'
    r'(?<=[가-힣A-Za-z0-9])(?:와|과|이랑|랑|하고)\s+\S|둘 다|각각|비교|왜|어떻게|이유|원리|원인')
_TYPED={'orbit','composition','shape','capital','satellite_presence','unit'}


def scope_generated_answer(question, requirements, answer, saved_structure=None):
    """Exclude only whole, demonstrably unrelated facts once a focused one exists.

    Never clip clauses, preserve relations/conditions, and leave any ambiguous
    or empty result to ordinary verification. No label or evidence is reused.
    """
    if (not isinstance(answer,str) or not question or len(requirements)!=1
            or _MULTI.search(question)):
        return answer,None
    req=requirements[0]
    # A checked plan is not necessarily complete. Consult the original
    # question independently before dropping facts; this is only a veto,
    # not a replacement plan or a claim that all requirements were detected.
    from_question=question_requirements(question)
    typed=req.get('attribute')
    if len(from_question)>1 or (typed in _TYPED and any(
            r['attribute'] in _TYPED and r['attribute']!=typed for r in from_question)):
        return answer,None
    subject=req.get('subject')
    if (not subject or not literal_subject(subject,question) or req.get('attribute') not in ATTRIBUTES
            or req['attribute']=='planned_fact' and not all(key in req for key in ('plan_kind','focus_terms'))):
        return answer,None
    metadata=structure_of(answer) or saved_structure
    structured=validated_structure(question,answer,metadata)
    if metadata is not None and structured is None:return answer,None
    if structured:
        facts=structured['facts']
    else:
        inventory=answer_span_inventory(answer)
        if inventory['excluded']:return answer,None
        facts=[r['text'] for r in inventory['required']]
        if re.sub(r'\s+',' ',answer.strip())!=' '.join(re.sub(r'\s+',' ',f) for f in facts):return answer,None
    if not 2<=len(facts)<=20 or any(
            _DEPENDENT.match(f) or len(answer_span_inventory(f)['required'])!=1
            or not re.search(r'[.!。]$',f) for f in facts):
        return answer,None
    wanted_event=requested_dated_event(question)
    dated=[dated_event_years(f) if wanted_event else {} for f in facts]
    has_focus=any(literal_subject(subject,f) and (
        set(years)=={wanted_event} if wanted_event else focus_matches(req,f))
        for f,years in zip(facts,dated))
    if not has_focus:return answer,None
    kept=[];excluded=[]
    for fact,years in zip(facts,dated):
        same_subject=literal_subject(subject,fact)
        reason=None
        if wanted_event and same_subject and years and wanted_event not in years:
            reason='different_dated_event'
        elif (not same_subject and (other:=claim_subject(fact))
                and not literal_subject(other,question) and answer_scope_issues(question,[fact],requirements)):
            reason='different_subject'
        elif same_subject and req.get('attribute') in _TYPED:
            properties={r['attribute'] for r in question_requirements(fact)}
            if len(properties)==1 and properties<=_TYPED and req['attribute'] not in properties and not focus_matches(req,fact):
                reason='different_scoped_attribute'
        if reason:excluded.append({'text':fact,'reason':reason})
        else:kept.append(fact)
    if not excluded or not kept:return answer,None
    if structured:
        payload={'facts':kept,'limitations':structured['limitations'],
                 'direct_answer':structured['direct_answer']['effective_proposal']}
        updated,structure=build_structure(question,payload)
        result=AnswerText(updated,structure)
    else:
        result=' '.join(kept)
    return result,{'method':'whole-draft-question-scope-v142','original_draft':str(answer),
        **({'original_provider_payload':structured['provider_payload']} if structured else {}),
        'excluded':excluded,'requires_fresh_verification':True}
