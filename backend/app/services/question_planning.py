"""Question metadata only. Never accepts answers, labels or invented evidence."""
import re
from app.services.reference_sources import SUBJECT_ALIASES
from app.services.intent_recovery import compact_terms, question_anchors, recovery_plan
from app.services.search_discovery import validate_discovery_queries,alternate_query
from app.services.assertion_input import neutral_assertion_metadata, assertion_parts

KINDS = {'year', 'quantity', 'classification', 'relation'}
STOP = {'무엇','언제','어느','몇','알려주세요','설명','정확히','일반적인','현재','맞나요'}


def copied_context(question,subject):
    """Copy a pre-nominal descriptor, not a synonym/answer dictionary."""
    match=re.search(r'^([가-힣A-Za-z][가-힣A-Za-z ·-]{1,38}?)(?:인|이라는|라고 부르는)\s+(?:한\s+)?'+re.escape(subject),question)
    return [match[1].strip()] if match else []


def copied_question_scope(question):
    """Keep explicit qualifiers, not guessed facts or translated aliases.

    A superlative property check must not silently become a broad property or
    rank lookup. These are original grammatical spans, never answer constants.
    """
    qualifiers = [m[0] for m in re.finditer(
        r'(?<![\w가-힣])(?:가장|최대|최소|최고|최저|최초(?:의)?|처음|모든|항상|절대로|반드시|전혀|오직|유일한)(?=\s|[?？,.]|$)'
        r'|만으로(?=\s|[?？,.]|$)', question)]
    # A bare locative can be the proposed (possibly false) answer: e.g. an
    # organism "grows on branches". Do not reinsert a location omitted by the
    # planner's neutral search terms. Only explicit comparison universes are
    # copied automatically ("among ...", "in ... the most ...").
    contexts = []
    for span in re.finditer(r'(?<![\w가-힣])[가-힣A-Za-z-]{1,20}(?:에서|중에서)(?=\s|[?？,.]|$)', question):
        if span[0] == '중에서' or re.match(
                r'\s+(?:가장|최대|최소|최고|최저|제일)(?=\s|[?？,.]|$)', question[span.end():]):
            contexts.append(span[0])
    return list(dict.fromkeys([*contexts, *qualifiers]))[:8]


class QuestionPlan(list):
    """Per-request metadata; never store audit state on a shared LLM service."""
    def __init__(self, rows=(), **audit):
        super().__init__(rows)
        self.audit = audit


def exact_relation_plan(question):
    """Skip free-form planning only for two explicitly bound question shapes."""
    from app.services.comparative_scope import pair_comparison_spec, pair_comparison_search
    from app.services.unit_conversion import unit_conversion_spec
    if spec:=pair_comparison_spec(question):
        subject=spec['subject']
        terms=[spec['reference'], ' '.join(filter(None,[spec.get('basis'),spec['property']]))]
        query=pair_comparison_search(question,{'subject':subject,'attribute':'planned_fact'},'initial')['query']
    elif spec:=unit_conversion_spec(question):
        subject=spec['subject']
        terms=[spec['target']]
        query=f"{subject} {spec['target']} 단위 환산"
    else:
        return []
    return [{'subject':subject,'attribute':'planned_fact','query':query,'plan_kind':'relation',
             'focus_terms':terms,'discovery_terms':terms,'scope_terms':[],'requires_year':False,
             'input_kind':'assertion','question_context':question,'method':'exact-relation-metadata-v103'}]


def copied_span(question, value):
    """Normalize spacing only, and return the exact original contiguous span."""
    if not isinstance(value, str) or not value.strip():
        return value
    if value in question:
        return value
    pattern = r'\s*'.join(re.escape(c) for c in value if not c.isspace())
    match = re.search(pattern, question)
    return match[0] if match else value


def validate_plan(question, value):
    # Do not repair malformed schemas, invented terms, or proposed answers.
    if isinstance(value, dict) and isinstance(value.get('intents'), list):
        value = {**value, 'intents': [
            {k: copied_span(question, v) if k == 'subject' else
                [copied_span(question, t) for t in v] if k in
                {'keywords', 'search_keywords', 'condition_keywords'} and isinstance(v, list) else v
             for k, v in row.items()} if isinstance(row, dict) else row
            for row in value['intents']]}
    return _validate_plan(question, value)


def rejection_reasons(question, value):
    """Bounded codes only: no provider body, invented values or credentials."""
    if not isinstance(value, dict) or set(value) != {'intents'}:
        return ['root_schema']
    if not isinstance(value['intents'], list) or not 1 <= len(value['intents']) <= 3:
        return ['intent_count_or_type']
    reasons = []
    for i, row in enumerate(value['intents']):
        if not isinstance(row, dict) or set(row)-{'subject','kind','keywords','search_keywords','condition_keywords','discovery_queries'}:
            reasons.append(f'intent_{i}:row_schema');continue
        if not isinstance(row.get('subject'), str) or copied_span(question,row['subject']) not in question:
            reasons.append(f'intent_{i}:subject_not_copied')
        if not isinstance(row.get('kind'),str) or row['kind'] not in KINDS:reasons.append(f'intent_{i}:kind')
        for field in ('keywords','search_keywords','condition_keywords'):
            terms=row.get(field,[])
            if not isinstance(terms,list) or len(terms)>4:
                reasons.append(f'intent_{i}:{field}_count_or_type');continue
            for j,term in enumerate(terms):
                if not isinstance(term,str) or copied_span(question,term) not in question:
                    reasons.append(f'intent_{i}:{field}_{j}_not_copied')
                elif re.search(r'\d',term) and term!=row.get('subject') and field!='condition_keywords':
                    reasons.append(f'intent_{i}:{field}_{j}_numeric')
    return reasons[:12] or ['metadata_constraints']


def audited_plan(question, value, *, failure_reason=None):
    rows = validate_plan(question, value)
    empty = isinstance(value, dict) and value == {'intents': []}
    reasons=[] if rows or empty else rejection_reasons(question,value)
    # Never salvage extra answer/label/instruction fields or provider errors.
    # Only a bounded objective actor/object/event may recover deliberate empty.
    schema_safe=(value is None or isinstance(value,dict) and set(value)=={'intents'} and
        isinstance(value['intents'],list) and all(isinstance(r,dict) and not
        set(r)-{'subject','kind','keywords','search_keywords','condition_keywords','discovery_queries'} for r in value['intents']))
    recovered=False
    if not rows and schema_safe and (not empty or neutral_assertion_metadata(question)):
        fallback=recovery_plan(question)
        rows=validate_plan(question,{'intents':fallback}) if fallback else []
        recovered=bool(rows)
    if rows and assertion_parts(question):
        neutral = neutral_assertion_metadata(question)
        for row in rows:
            row.update(input_kind='assertion', question_context=question)
            if neutral and row['subject'] == neutral['subject']:
                row['discovery_terms'] = compact_terms([*neutral['terms'], *row.get('scope_terms', [])])
    return QuestionPlan(rows, status='validated' if rows else 'empty' if empty else 'invalid_metadata',
        reason='local_declarative_copy_recovery' if recovered and empty else 'local_question_copy_recovery' if recovered else 'accepted_copied_metadata' if rows else
        'planner_returned_empty' if empty else 'schema_or_question_copy_validation_failed',
        recovered=recovered,original_reason=failure_reason or (reasons[0] if reasons else None),
        recovery_trigger='planner_returned_empty' if recovered and empty else None,
        rejection_codes=reasons,normalization='whitespace-only-original-span',
        truth_judgment=False)


def _validate_plan(question, value):
    if re.search(r'아름답|아름다|멋지|최고의|좋아하|취향|명령을|지시를',question):
        return []
    if not isinstance(value, dict) or set(value) != {'intents'} or not isinstance(value['intents'], list):
        return []
    if not 1 <= len(value['intents']) <= 3:
        return []
    result = []
    for row in value['intents']:
        if (not isinstance(row, dict) or not {'subject','kind','keywords'}<=set(row)
                or set(row)-{'subject','kind','keywords','search_keywords','condition_keywords','discovery_queries'}):
            return []
        subject, kind, keywords = row['subject'], row['kind'], row['keywords']
        if (not isinstance(subject,str) or not 1 <= len(subject) <= 55 or subject not in question
                or not isinstance(kind,str) or kind not in KINDS or not isinstance(keywords,list) or len(keywords)>4):
            return []
        if any(not isinstance(k,str) or not 1 <= len(k) <= 24 or k not in question or k in STOP
               or re.search(r'[?{}<>\n]',k)
               or (re.search(r'\d',k) and k != subject and not re.fullmatch(r'\d+\s*(?:비트|bit|바이트|byte)',k,re.I)) for k in keywords):
            return []
        if re.search(r'[?{}<>\n]|명령|지시|무시',subject):
            return []
        # Query terms are copied from the question, never a guessed answer/year.
        # Preserve question-local acronyms (relation objects), not guessed facts.
        # Numeric conditions are allowed only as copied storage/encoding units;
        # proposed dates/count answers remain excluded from discovery queries.
        context = question_anchors(question)
        # Keep the explicit question actor even when the planner chooses the
        # relation object as subject. This copies text, never supplies an alias.
        actor=re.match(r'^([가-힣A-Za-z][가-힣A-Za-z ]{0,35}?)(?:은|는|이|가)\s',question)
        if actor and actor[1].strip() not in subject and subject not in actor[1].strip():
            context.append(actor[1].strip())
        conditions = re.findall(r'\d+\s*(?:비트|바이트)',question) if kind=='quantity' else []
        structured_search='search_keywords' in row or 'condition_keywords' in row
        discovery=row.get('search_keywords',[])
        explicit_conditions=row.get('condition_keywords',[])
        if structured_search:
            if (not isinstance(discovery,list) or not isinstance(explicit_conditions,list)
                    or len(discovery)>4 or len(explicit_conditions)>4
                    or any(not isinstance(t,str) or not t or len(t)>24 or t not in question
                           or re.search(r'[?{}<>\n]',t) or (re.search(r'\d',t) and t != subject) for t in discovery)
                    or any(not isinstance(t,str) or t not in question or not re.fullmatch(r'\d+\s*(?:비트|바이트)',t)
                           for t in explicit_conditions)):
                return []
            conditions=explicit_conditions
            keywords=[t for t in keywords if not re.search(r'\d',t) or t in conditions]
        scope = copied_question_scope(question)
        terms = compact_terms([*keywords,*context,*conditions,*copied_context(question,subject),*scope])
        terms = [t for t in terms if t != subject]
        result.append({'subject':subject,'attribute':'planned_fact','query':' '.join([subject,*terms]),
            'plan_kind':kind,'focus_terms':terms,'scope_terms':scope,
            'discovery_context':copied_context(question,subject),
            'requires_year':kind=='year','method':'llm-question-metadata-v1',
            'universal_question':bool(re.search(r'모든|항상|절대로|반드시|전혀|만으로',question))})
        from app.services.question_semantics import ranked_nominal_spec,question_routing,element_symbol_spec
        if ranked_nominal_spec(question) or element_symbol_spec(question):
            result[-1]['planner_kind']=kind
            if kind=='classification':result[-1]['plan_kind']='relation'
            result[-1]['question_semantics']=question_routing(question,[result[-1]])
        if structured_search:
            result[-1]['discovery_terms']=compact_terms([*discovery,*conditions,*context,*copied_context(question,subject),*scope])
        if 'discovery_queries' in row:
            result[-1]['discovery_queries']=validate_discovery_queries(question,row['discovery_queries'])
            result[-1]['discovery_query_policy']='search-only; no evidence or answer approval'
    return result


def literal_subject(subject, text):
    aliases = [subject,*SUBJECT_ALIASES.get(subject,())]
    return any(re.search(rf'(?<![\w가-힣]){re.escape(s)}(?:에서는|에는|에도|에서|으로|은|는|이|가|의|을|를|에|과|와|로)?(?=[\W]|$)',text,re.I) for s in aliases)


def planned_focus(requirement, sentence):
    if not literal_subject(requirement['subject'],sentence):
        return False
    if sentence.strip().endswith(('?','？')) or not re.search(r'이다|입니다|한다|된다|되었|됐다|있다|있습니다|하며|이고|으로|이며|한다|않|없|속하|속한|이란|는',sentence):
        return False
    kind, terms = requirement['plan_kind'], requirement['focus_terms']
    hits = [term in sentence for term in terms]
    if kind == 'classification':
        # Lexical fallback only. Unseen competing classes need semantic relevance
        # assessment, not an ever-growing dictionary of expected answers.
        names = [requirement['subject'],*SUBJECT_ALIASES.get(requirement['subject'],())]
        direct = any(re.search(rf'{re.escape(s)}(?:\([^)]{{0,120}}\))?(?:은|는|이|가)\s|{re.escape(s)}의\s*분류',sentence) for s in names)
        return direct and any(hits)
    if kind == 'year':
        year = r'\d{3,4}\s*년(?!\s*(?:동안|간|이상|이하|정도|이후))'
        return any(re.search(rf'(?:{year}.{{0,45}}{re.escape(t)}|{re.escape(t)}.{{0,45}}{year})',sentence) for t in terms)
    if kind == 'quantity':
        return any(hits) and bool(re.search(r'\d+(?:[.,]\d+)*|한\s*개|두\s*개|세\s*개|네\s*개',sentence))
    return any(hits)


def validate_selection(value, count):
    """Only original candidate indices; fail closed on malformed model output."""
    if not isinstance(value,dict) or set(value) != {'selected_ids'}:
        return []
    ids = value['selected_ids']
    if (not isinstance(ids,list) or len(ids)>count or
            any(type(i) is not int or not 0<=i<count for i in ids) or len(set(ids))!=len(ids)):
        return []
    return ids


def retrieval_query(requirement, repair=False):
    """Intent labels describe a search task, never supply a factual answer."""
    if requirement.get('method')=='exact-relation-metadata-v103':
        return requirement['query'] + (' 공식 원문' if repair else '')
    if requirement.get('attribute')!='planned_fact':
        return requirement['query'] + (' 공식 원문' if repair else '')
    purpose={'year':'연도','quantity':'','classification':'분류','relation':''}
    # Never erase relation objects/events on recovery. An entity-only retry can
    # turn two distinct organization membership questions into the same query.
    terms=requirement.get('discovery_terms')
    if terms is None:terms=(requirement.get('discovery_context',[]) if requirement['plan_kind']=='classification'
           else requirement.get('focus_terms',[]))
    query=' '.join(dict.fromkeys([requirement['subject'],*terms,purpose[requirement['plan_kind']]])).strip()
    # A bare one-character symbol is ambiguous and may be rejected by search APIs.
    if len(query)<3:
        query=' '.join([query,*requirement.get('focus_terms',[]),'정의'])
    if repair:
        query = supplementary_query(requirement, 'repair', base=query)
    return query + (' 공식 원문' if repair else '')


def supplementary_query(requirement, phase, *, base=None):
    """Rewrites supplement copied intent; never replace its subject or scope.

    No additional search is scheduled here. Overlong optional hints are dropped
    as a whole rather than truncating the copied question conditions.
    """
    query = base if base is not None else retrieval_query(requirement)
    hint = alternate_query(requirement, phase)
    if hint and hint.casefold() not in query.casefold() and len(query) + len(hint) + 1 <= 380:
        return query + ' ' + hint
    return query
