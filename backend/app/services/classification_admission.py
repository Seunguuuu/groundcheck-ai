"""Separate source admission from permission to confirm a classification.

No entity answers or class-disjointness knowledge. Unknown source wording may
reach original-proposition NLI, but merely describing another class never
licenses a negative answer. The complete, unchanged premise is evaluated.
"""
import re
from app.services.classification_relevance import classification_terms, classification_evidence
from app.services.nli_input import plain_inline
from app.services.definition_context import definition_context
from app.services.membership_context import membership_context,reported_class_context,source_sentences
from app.services.classification_correction import classification_correction
from app.services.classification_aliases import alias_guard_scope
from app.services.taxonomic_nominal import taxonomic_nominal
from app.services.classification_contrast import contrast_relation

UNSAFE = re.compile(
    r'만약|가정|가상|추정|추측|가능성|주장|믿|라고|라는|다면|라면|인\s*경우|'
    r'일부|몇몇|특정|잠정|한시|명령|지시|무시|그러나|하지만|다만|한정|'
    r'모형|모델|비유|임시|적용되지|제외|예외|오류|오해|잘못|허구|설정|'
    r'또는|혹은|이거나|일\s*수|일지도|가짜|모조|비슷|닮|유사|흉내|[?？“”"「」]|'
    r'\b(?:only|if|unless|hypothetical|fictional|temporary|provisional|assum\w*|not)\b', re.I)
ALIAS = r'(?:\s*\([^()\n]{1,100}\)){0,3}'
ACTOR = re.compile(r'(?<![\w가-힣])([가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39})'
                   + ALIAS + r'(?:은|는|이|가)\s+')


def classification_admission(question, text):
    """Keep whole-parent eligibility, but veto opposing requested predicates."""
    result = _classification_admission(question, text)
    if result and not result['eligible'] and result['reason']=='qualified_attributed_or_unbounded_context':
        from app.services.measurement_parent_scope import measurement_parent_scope
        measurement=measurement_parent_scope(question,text,_classification_admission)
        if measurement:
            result=dict(result,eligible=True,confirmation_eligible=False,polarity='unknown',priority=2,
                reason='independent_measurement_tail_observation',measurement_parent_scope=measurement)
    if result:
        _,alias_scope=alias_guard_scope(plain_inline(text)[0])
        if alias_scope['metadata_spans']:result=dict(result,alias_scope=alias_scope)
    if not result or not result['confirmation_eligible'] or result.get('correction_context'):
        return result
    plain, _ = plain_inline(text)
    sentences = source_sentences(plain,split_semicolons=True)
    if len(plain)>2400 or len(sentences)>12:
        return dict(result,eligible=False,confirmation_eligible=False,polarity='unknown',priority=2,
            reason='parent_coherence_budget_exceeded')
    relations=[]
    for span in sentences:
        local=_classification_admission(question,span[0].rstrip(';'))
        if local and local.get('reason')=='self_opposing_classification_contrast':
            return dict(result,eligible=False,confirmation_eligible=False,polarity='unknown',priority=2,
                reason='self_opposing_classification_contrast',contrast_relation=local['contrast_relation'])
        if local and local['confirmation_eligible'] and local['polarity'] in {'positive','negative'}:
            relations.append({'text':span[0],'start':span.start(),'end':span.end(),
                'polarity':local['polarity'],'offset_basis':'inline_markdown_plain_text'})
    if {r['polarity'] for r in relations}=={'positive','negative'}:
        # Sentence-local parsing can only DOWNGRADE whole-parent permission.
        # It never removes a qualifier to promote evidence or replace NLI.
        return dict(result,eligible=False,confirmation_eligible=False,polarity='unknown',priority=2,
            reason='opposing_requested_predicates_in_parent',
            parent_coherence={'method':'requested-predicate-coherence-v72','relations':relations,
                'plain_text':plain,'truth_judgment':False,'source_rewritten':False})
    return result


def _classification_admission(question, text):
    """Return candidate eligibility separately from conclusion eligibility.

    Exact legacy parses retain their diagnostics. Fallback operates on a
    same-subject declarative sentence, not a full-sentence template. A copied
    requested predicate in a nominal/explicit membership position can support
    confirmation only AFTER raw NLI. Other descriptions are observation-only.
    """
    terms = classification_terms(question)
    if not terms:
        return None
    correction=classification_correction(question,text)
    if correction:
        return {'method':'classification-admission-v63','eligible':True,'confirmation_eligible':True,
            'polarity':'negative','reason':'explicit_past_misclassification_corrected',
            'correction_context':correction,'truth_judgment':False,'requires_nli':True,'priority':1}
    scoped = classification_evidence(question, text)
    plain, _ = plain_inline(text)
    guard_plain,_=alias_guard_scope(plain)
    retracted=bool(re.search(r'이\s*(?:분류|설명|정의|진술|내용).{0,50}'
        r'(?:사실(?:이)?\s*(?:아니|아닙)|옳지\s*않|올바르지\s*않|정확하지\s*않|틀렸|잘못|철회|반박|적용되지)',plain))
    contrast=contrast_relation(plain,*terms) if not retracted and not UNSAFE.search(guard_plain) else None
    if contrast:
        conflict=contrast['self_opposing']
        return {'method':'classification-admission-v63','eligible':not conflict,
            'confirmation_eligible':not conflict,'polarity':contrast['polarity'],'priority':2 if conflict else 1,
            'reason':'self_opposing_classification_contrast' if conflict else 'explicit_same_subject_negative_contrast',
            'contrast_relation':contrast,'truth_judgment':False,'requires_nli':True}
    # The existing fully-bound group naming parse validates its own alias
    # "또는 ...이라고 한다" construction; it is not a general exemption.
    if scoped and scoped['direct'] and not retracted and (scoped.get('syntax')=='named-group-members-v62'
                                        or not UNSAFE.search(guard_plain)):
        return {'method': 'classification-admission-v63', 'eligible': True,
                'confirmation_eligible': True, 'polarity': scoped['polarity'],
                'reason': 'explicit_legacy_relation', 'legacy_scope': scoped,
                'truth_judgment': False, 'requires_nli': True, 'priority': 0}
    result = {'method': 'classification-admission-v63', 'eligible': False,
              'confirmation_eligible': False, 'polarity': 'unknown',
              'reason': 'no_same_subject_declarative_context', 'legacy_scope': scoped,
              'truth_judgment': False, 'requires_nli': True, 'priority': 2}
    if retracted:
        return dict(result,reason='parent_statement_retracted')
    subject, target = terms
    reported=reported_class_context(plain,subject)
    if reported:
        # Conditions in the parent habitat description remain in the complete
        # model premise. This binding can NEVER confirm class exclusion.
        return dict(result,eligible=True,priority=2,reason='reported_adjacent_class_context',
            reported_class_context=reported)
    if len(plain) > 1600 or UNSAFE.search(guard_plain):
        return dict(result, reason='qualified_attributed_or_unbounded_context')
    nominal=taxonomic_nominal(plain,target)
    if nominal and nominal['subject']==subject:
        return dict(result,eligible=True,confirmation_eligible=True,priority=1,polarity='positive',
            reason='explicit_taxonomic_nominal_role',taxonomic_nominal=nominal)
    membership=membership_context(plain,subject)
    if membership and membership['class_phrase']==target:
        return dict(result,eligible=True,confirmation_eligible=True,priority=1,
            polarity=membership['polarity'],reason='explicit_membership_role',membership_context=membership)
    definition=definition_context(plain,subject)
    if definition and definition['reported_scope']=='rank_attribute':
        # The whole original is still sent to NLI. A copied definition of a
        # different class is observation-only, even if NLI predicts refutation.
        exact=definition['class_phrase']==target and definition['definition_firm']
        return dict(result,eligible=True,confirmation_eligible=exact,
            polarity='positive' if exact else 'unknown',priority=1 if exact else 2,
            reason='bound_definition_relation' if exact else 'bound_definition_context_for_nli',
            definition_context=definition)
    head = re.compile(r'^\s*' + re.escape(subject) + ALIAS + r'(?:은|는|이|가)\s+')
    observation = None
    for sentence in source_sentences(plain,split_semicolons=True)[:12]:
        value = sentence[0].rstrip(';')
        opening = head.match(value)
        if not opening:
            continue
        # Another explicit actor, even the same named actor repeated, makes
        # local predicate attachment ambiguous. Do not attach its class to X.
        actors = list(ACTOR.finditer(value, opening.end()))
        # The relative verb in "...에 속하는" is not a second actor. Do not
        # exempt arbitrary names ending in 하/되, which may be real subjects.
        if any(not (actor[1]=='속하' and re.search(r'에\s*$', value[:actor.start()]))
               for actor in actors):
            continue
        body = value[opening.end():].strip()
        if not re.search(r'(?:이다|입니다|한다|합니다|된다|됩니다|않는다|않습니다)[.!。]?$', body):
            continue
        # Generic source-context admission. This alone never confirms either
        # polarity; a high model score on another classification is insufficient.
        candidate = dict(result, eligible=True, reason='same_subject_context_for_nli',
                         plain_start=sentence.start(), plain_end=sentence.end(),
                         offset_basis='inline_markdown_plain_text')
        token = r'(?<![\w가-힣])' + re.escape(target) + ALIAS
        # Look for the requested predicate at a relation-bearing position,
        # without prescribing the sentence's preceding descriptive wording.
        # Preserve qualifiers and secondary classes in the full NLI premise.
        positive = re.search(token + r'\s*(?:(?:중|가운데)\s*하나|의\s*일종)?'
                             r'(?:이|가)?\s*(?:이다|입니다)[.!。]?$', body)
        membership = re.search(token + r'에\s*(?:속한다|속합니다)[.!。]?$', body)
        negative = re.search(token + r'(?:이|가)?\s*(?:아니다|아닙니다)[.!。]?$', body)
        nonmembership = re.search(token + r'에\s*속하지\s*않(?:는다|습니다)[.!。]?$', body)
        # Unbound negation or exclusivity must not be stripped to find a
        # convenient positive tail (e.g. "누리만 ...", "아니라는 ...").
        if re.search(r'아니|않|없|못|만(?=\s|이다|입니다)', body) and not (negative or nonmembership):
            observation = dict(candidate, reason='unbound_negation_or_exclusion')
            continue
        if positive or membership or negative or nonmembership:
            return dict(candidate, confirmation_eligible=True, priority=1,
                        polarity='negative' if negative or nonmembership else 'positive',
                        reason='same_subject_requested_relation')
        observation = candidate
    return observation or result
