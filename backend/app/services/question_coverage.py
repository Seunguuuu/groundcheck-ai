"""Conservative structural coverage checks, NOT a truth or accuracy judge.

No provider calls, generated evidence, translation, or hardcoded factual answers.
Only a small declared set of Korean question intents is automatically checked.
"""
import re

from app.services.reference_sources import contains_subject, claim_subject, subject_aliases
from app.services.reference_sources import SUBJECT_ALIASES


def answer_scope_issues(question, claims, requirements=None):
    targets = {r['subject'] for r in (question_requirements(question) if requirements is None else requirements)}
    if not targets:
        return []
    issues = []
    from app.services.comparative_scope import pair_comparison_spec
    pair=pair_comparison_spec(question)
    for claim in claims:
        primary = claim_subject(claim)
        if primary in SUBJECT_ALIASES and primary not in targets:
            comparison=pair_comparison_spec(claim) if pair else None
            if (comparison and comparison['property']==pair['property'] and comparison.get('basis')==pair.get('basis')
                    and {comparison['subject'],comparison['reference']}=={pair['subject'],pair['reference']}
                    and pair['subject'] in targets):
                continue
            issues.append(f'질문 밖 대상의 독립 주장: {claim}')
    return issues
from app.services.retrieval import split_atomic_claims
from app.services.verification_policy import CALENDAR_YEAR, comparison_guard


ATTRIBUTES = {
    "planned_fact": (r"(?!)", "구조화한 질문 속성", r"(?!)"),
    "count": (r"몇\s*개|개수|[0-9]+\s*개", "개수", r"[0-9]+\s*개|[일이삼사오육칠팔구십]+\s*개|여덟|아홉|여섯|일곱"),
    "satellite_presence": (r"자연위성.*(?:있|없|가지|가진|하나)|위성.*유무", "자연위성 유무", r"위성.*(?:없|있|가지|가진|거느)|(?:없|있).*위성"),
    "unit": (r"기본\s*단위|SI.*단위|단위.*SI", "SI 기본 단위", r"단위.*(?:미터|킬로그램|초|켈빈|몰|암페어|칸델라)|(?:미터|킬로그램|초|켈빈|몰|암페어|칸델라).*단위"),
    "orbit": (r"공전|궤도|(?:주위|주변).*돌", "궤도 공전 대상", r"공전|궤도|주위.*돌|주변.*돌"),
    "cause": (r"이유|원인|때문", "원인 이유", r"이유|원인|때문|기인|산화|발생"),
    "composition": (r"만들|이루어|구성|성분|재료|치즈", "구성 성분", r"암석|암석질|현무암|물질|가스|수소|헬륨|치즈|구성|이루어|만들|분화된 천체"),
    "classification": (r"항성|행성|위성|포유류|어류|조류|분류", "분류", r"항성|행성|위성|포유류|어류|조류"),
    "creation": (r"창제|발명", "창제 연도", r"창제|발명"),
    "publication": (r"반포", "반포 연도", r"반포"),
    "foundation": (r"창건|건국", "창건 건국 연도", r"창건|건국"),
    "restoration": (r"중건|복원", "중건 복원 연도", r"중건|복원"),
    "shape": (r"모양|형태|평평|둥글|구형", "형태", r"모양|형태|평평|둥글|구형|타원|구체"),
    "capital": (r"수도", "수도", r"수도"),
}
UNCERTAINTY = r"확인할 수 없|알 수 없|불확실|확정할 수 없|판단.{0,5}(?:어렵|보류)|정보가 없|근거.{0,12}부족|답변을 생성하지"
PART_SCOPE = r"바다|지역|분화구|앞면|뒷면|고지|표면|일부|지각|핵|맨틀"


def question_requirements(question: str) -> list[dict]:
    pair = re.match(r"^([가-힣]+?)(?:과|와)\s+([가-힣]+)\s*중\s*(.+)$", question.strip())
    if pair:
        return [r for subject in pair.group(1, 2) for r in question_requirements(f"{subject} {pair[3]}")]
    requirements = []
    # Match explicit subject-marked phrases, including the two subjects in
    # '한글의 창제 연도와 훈민정음의 반포 연도'. Unknown intents are unassessed.
    clauses = re.split(r"[,;\n]|(?<=연도)와\s*|(?<=연도)과\s*|그리고\s*", question)
    previous_subject = None
    for clause in clauses:
        clause = re.sub(r"^(?:문서를 검증하고|근거를 바탕으로|그러면|그럼)\s*", "", clause.strip())
        subject = claim_subject(clause)
        if re.search(ATTRIBUTES['unit'][0], clause):
            quantity = re.search(r"열역학적\s*온도|물질량|전류|질량|길이|시간|온도|광도", clause)
            # Leading unit names are the subject in comparison questions. A
            # leading SI context is not the physical quantity being requested.
            if quantity and not re.match(r"^(?:킬로그램|미터|초|켈빈|몰|암페어|칸델라)(?:은|는|이|가)", clause):
                subject = '열역학적 온도' if quantity[0] == '온도' else quantity[0]
        # Alternatives share the preceding subject, not '행성인가요' as a new entity.
        if previous_subject and re.fullmatch(r"(?:항성|행성|위성|포유류|어류|조류)(?:인가요|입니까|이야|인가|일까요)[?.!\s]*", clause):
            subject = previous_subject
        if not subject or subject in {"문서", "근거", "답", "알려주세요", "설명해주세요"}:
            continue
        previous_subject = subject
        for attribute, (pattern, query, _) in ATTRIBUTES.items():
            if attribute == 'cause' and subject not in SUBJECT_ALIASES:
                continue  # Aesthetic/judgement questions remain unassessed.
            # A superlative property question is not an object classification.
            # Keep it general/human-reviewed until such coverage is implemented.
            if attribute == "classification" and re.search(r"온도|가장|최고|최저", clause):
                continue
            if attribute == "classification" and any(re.search(ATTRIBUTES[a][0], clause) for a in ("count", "satellite_presence", "unit", "orbit", "cause")):
                continue
            if attribute == "count" and re.search(ATTRIBUTES['satellite_presence'][0], clause):
                continue
            if re.search(pattern, clause):
                scope = list(dict.fromkeys(re.findall(PART_SCOPE, clause))) if attribute == "composition" else []
                requirements.append({"subject": subject, "attribute": attribute,
                    "query": " ".join([subject, *scope, "행성" if attribute == "count" and "행성" in clause else "", query]).replace("  ", " "), "scope_terms": scope,
                    "count_target": "행성" if attribute == "count" and "행성" in clause else "",
                    "whole_subject": attribute == "composition" and not re.search(PART_SCOPE, clause),
                    "requires_year": attribute in {"creation", "publication", "foundation", "restoration"}
                        and bool(re.search(r"연도|몇 년|언제|\d{3,4}년", clause))})
    # Keep all requirements; the graph bounds public retrieval to three intents.
    return list({(r["subject"], r["attribute"]): r for r in requirements}.values())


def focus_matches(requirement: dict, sentence: str) -> bool:
    if requirement['attribute'] == 'planned_fact':
        from app.services.question_planning import planned_focus
        return planned_focus(requirement,sentence)
    if sentence.strip().endswith(("?", "？")) or re.search(r"(?:왜|어떻게|어디|무엇).{0,100}(?:일까|을까|었을까|인가)[?.…]", sentence):
        return False  # A page's question heading does not assert its answer.
    if not contains_subject(requirement["subject"], sentence):
        return False
    if requirement["attribute"] == "capital":
        # '수도 특별구' and '하실 수도 있지만' do not name a capital city.
        # Do not infer an answer from a bare navigation/section heading.
        names = "|".join(re.escape(s) for s in subject_aliases(requirement["subject"]))
        forward = re.search(rf"(?:{names})(?:의)?\s*수도(?:는|가|인)?\s+(?!(?:특별구|있|없|하지만|어디|왜|무엇|되었))\S{{2,}}", sentence)
        reverse = re.search(rf"[가-힣A-Za-z]+(?:은|는|이|가)\s+(?:{names})(?:의)?\s*수도(?:이|입|가\s*아니)", sentence)
        if not forward and not reverse:
            return False
    if requirement["attribute"] in {"composition", "classification", "shape"}:
        subject = '(?:' + '|'.join(re.escape(a) for a in subject_aliases(requirement['subject'])) + ')'
        # A mention such as '한 달 동안 암석을 운반' is not a definition.
        direct_subject = re.search(rf"(?<![\w가-힣]){subject}(?:\([^)]{{0,80}}\))?(?:은|는|이|가)\s|{subject}의\s*(?:구성|성분|분류|형태|모양)", sentence)
        requested_part = requirement.get("scope_terms") and re.search(rf"{subject}의\s*(?:{PART_SCOPE})", sentence)
        if not direct_subject and not requested_part:
            return False
    if any(term not in sentence for term in requirement.get("scope_terms", [])):
        return False
    if not re.search(ATTRIBUTES[requirement["attribute"]][2], sentence):
        return False
    if requirement['attribute'] == 'count' and requirement.get('count_target') and requirement['count_target'] not in sentence:
        return False
    if requirement['attribute'] == 'composition':
        # Merely mentioning rocks/gas alongside magnetism or atmosphere does
        # not assert what the requested object consists of.
        if not re.search(r'구성|이루어|만들|(?:암석질|기체|가스|금속|암석)(?:\s*천체|이다|입니다)', sentence):
            return False
        if not re.search(r'구성(?:되|된|되어|한다|됩)|이루어|만들|이다|입니다|있다|있습니다', sentence):
            return False  # Bare table-of-contents labels are not evidence.
        if re.search(r'생각했|믿었|주장했|여겼|생각하였|믿었다', sentence):
            return False
    if requirement.get("whole_subject") and re.search(PART_SCOPE, sentence):
        # '달의 바다/지각' is not a statement about the whole Moon. Reject
        # conservatively instead of inferring whole-object composition.
        subject = re.escape(requirement["subject"])
        # '달은 지각·맨틀·핵으로 구성된다' defines the whole in terms of parts;
        # '달의 지각은 ...' or '달은 바다 지역은 ...' does not.
        whole_definition = re.search(rf"(?<![\w가-힣]){subject}(?:\([^)]{{0,80}}\))?(?:은|는|이|가)\s", sentence)
        part_subject = re.search(rf"(?:{PART_SCOPE})(?:은|는|이|가)\s", sentence)
        if not whole_definition or part_subject:
            return False
    if requirement.get("requires_year"):
        if not re.search(CALENDAR_YEAR, sentence) or comparison_guard(requirement["query"], sentence):
            return False
    return True


def focus_score(requirement: dict, passage: str) -> float:
    sentences = split_atomic_claims(passage, limit=200)
    return 1.0 if any(focus_matches(requirement, s) for s in sentences) else 0.0


def assess_answer(question: str, answer: str, requirements: list[dict] | None = None) -> dict:
    requirements = question_requirements(question) if requirements is None else requirements
    checks = []
    sentences = split_atomic_claims(answer, limit=200)
    for req in requirements:
        direct = [s for s in sentences if focus_matches(req, s) and not re.search(UNCERTAINTY, s)]
        if req.get('universal_question'):
            direct = [s for s in direct if re.search(r'모든|항상|절대로|반드시|전혀|만으로|아니|않|없|예외|일부',s)]
        if req.get('requires_year') and not direct:
            # Coverage only: a compound answer can explicitly state two event
            # years. Preserve the full answer and do NOT relax NLI evidence
            # comparison guards for multi-event source passages.
            from app.services.relation_audit import event_bindings
            event = {'creation':'창제', 'publication':'반포', 'foundation':'건국', 'restoration':'복원'}.get(req['attribute'])
            direct = [s for s in sentences if event and contains_subject(req['subject'], s)
                and not re.search(UNCERTAINTY, s)
                and any(b['event'] == event and b.get('year') is not None for b in event_bindings(s))]
        uncertain = [s for s in sentences if re.search(UNCERTAINTY, s)
                     and (contains_subject(req["subject"], s) or not any(
                         contains_subject(other["subject"], s) for other in requirements))]
        status = "abstained" if uncertain else "answered" if direct else "missing"
        checks.append({**req, "status": status, "matched_text": direct[0] if direct else ""})
    statuses = {c["status"] for c in checks}
    status = "unassessed" if not checks else "answered" if statuses == {"answered"} else "partial" if "answered" in statuses else "abstained" if "abstained" in statuses else "missing"
    issues = [f'{c["subject"]} · {ATTRIBUTES[c["attribute"]][1]}: ' +
              ("확인 불가·불확실 표현이 남았습니다." if c["status"] == "abstained" else "질문 범위에 직접 답하는 문장이 없습니다.")
              for c in checks if c["status"] != "answered"]
    if status == "unassessed":
        issues = ["지원하는 질문 유형으로 분류하지 못했습니다. 사람이 응답 충족 여부를 확인해야 합니다."]
    return {"status": status, "checks": checks, "issues": issues,
            "method": "structural-rules-v1", "note": "질문 형식·대상·속성 충족 검사이며 사실 정확도 판정이 아닙니다."}
