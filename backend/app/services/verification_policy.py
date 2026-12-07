"""Conservative relation guards. These rules abstain; they never manufacture truth."""
import re
from typing import Any

from app.services.reference_sources import contains_subject, needs_language_review, claim_subject
from app.services.attribute_scope import attribute_scope_guard

EVENTS = {
    "creation": r"창제|발명|created|invented",
    "publication": r"반포|공포|promulgat|proclaim",
    "foundation": r"건립|창건|건국|설립|결성|성립|found(?:ed|ation)",
    "restoration": r"중건|복원|재건|restor|rebuilt",
    "birth": r"태어|출생|born|birth",
    "death": r"사망|서거|died|death",
    "membership": r"가입(?!초청|신청|협상|절차|조건|요건|협정)|가맹|join(?:ed)?|accession",
    "dissolution": r"해체|폐지|폐쇄|붕괴|dissolv|abolish|collaps",
    "inauguration": r"출범|발족|inaugurat",
    "research_publication": r"발표|출판|published|publication",
    "launch": r"발사|launch",
    "landing": r"착륙|landed|landing",
    "discovery": r"발견|discover",
    "opening": r"개통|개관|개장|opened|opening",
    "signature": r"서명|체결|signed",
    "enforcement": r"발효|시행|entered into force",
}

CALENDAR_YEAR = r"(?<!\d)\d{3,4}\s*년(?!\s*(?:동안|간|이상|이하|정도|이후))|\(\d{3,4}\)"

PART_SCOPE = r"바다|지역|분화구|앞면|뒷면|고지|표면|일부|지각|핵|맨틀"
COMPOSITION = r"만들|이루어|구성|성분|재료|암석질"


def composition_guard(claim: str, passage: str) -> str | None:
    """Conservative Korean scope/predicate checks, not a factual classifier.

    Never invert an NLI label merely because a negation was encountered.
    A whole-object claim needs at least one whole-object evidence sentence.
    """
    if not re.search(COMPOSITION, claim):
        return None
    sentences = re.split(r"(?<=[.!?。])\s+|\n+", passage)
    subject = re.escape(claim_subject(claim))
    claim_parts = set(re.findall(PART_SCOPE, claim))
    eligible = []
    for sentence in sentences:
        parts = set(re.findall(PART_SCOPE, sentence))
        if claim_parts:
            if not claim_parts.issubset(parts):
                continue
        elif parts:
            whole = re.search(rf"(?<![\w가-힣]){subject}(?:은|는|이|가)\s", sentence)
            part_subject = re.search(rf"(?:{PART_SCOPE})(?:은|는|이|가|이기)\b|이 지역", sentence)
            if not whole or part_subject:
                continue
        eligible.append(sentence)
    if not eligible:
        return "전체/부분 구성 범위 불일치: 일부 지형으로 전체 주장을 판정할 수 없음"
    # In a negative material assertion, unrelated material descriptions do not
    # directly refute the assertion. Abstain rather than manufacture entailment.
    material = re.search(r"([가-힣A-Za-z]+?)(?:으로|로)\s*만들", claim)
    if material and re.search(r"않|아니|못", claim):
        if not any(material.group(1) in sentence for sentence in eligible):
            return "부정한 재료에 대한 직접 언급 없음: 다른 재료 설명으로 모순 확정 보류"
    return None


def event_year_guard(claim: str, passage: str, *, allow_unparsed: bool = False) -> str | None:
    target_names={name for name,pattern in EVENTS.items() if re.search(pattern,claim,re.I)}
    if target_names & {'foundation','inauguration'}:
        target_names.update({'foundation','inauguration'})
    targets = [EVENTS[name] for name in target_names]
    if not targets or not (re.search(CALENDAR_YEAR, claim) or re.search(r"연도|언제|몇 년", claim)):
        return None
    for sentence in re.split(r"(?<=[.!?。])\s+|\n+", passage):
        for pattern in targets:
            if not re.search(pattern, sentence, re.I):
                continue
            # A protest/anniversary about an event isn't its occurrence date.
            if re.search(rf"(?:{pattern}).{{0,12}}(?:반대|기념식|기념행사)|반대상소", sentence):
                continue
            years = list(re.finditer(CALENDAR_YEAR, sentence))
            events = list(re.finditer(pattern, sentence, re.I))
            present={name for name,p in EVENTS.items() if re.search(p,sentence,re.I)}
            # A single date and a single event can be separated by a long
            # scientific description. Character distance alone is not binding.
            if len(years)==1 and len(events)==1 and present.issubset(target_names):
                return None
            if any(min(abs(y.start()-e.end()), abs(e.start()-y.end())) <= 55 for y in years for e in events):
                return None
    present={name for name,p in EVENTS.items() if re.search(p,passage,re.I)}
    # Unknown wording is not proof of a different event. Only a semantic gate
    # may admit it; NLI still decides its relation to the actual claim.
    if allow_unparsed and not present and re.search(CALENDAR_YEAR,passage):
        return None
    # Explicit non-occurrence can refute a dated event without specifying any
    # alternative year. Never derive refutation from this condition itself.
    if (allow_unparsed and present and present.issubset(target_names)
            and not re.search(CALENDAR_YEAR,passage) and re.search(r'아니|않|없',passage)):
        return None
    return "요청 사건의 발생 연도와 연결된 근거 없음 (기간·반대 상소·기념 행사 구분)"


def dated_events(text: str) -> set[str]:
    # Bind dates to a local clause rather than the entire multi-event paragraph.
    events: set[str] = set()
    for clause in re.split(r"[.!?。;\n]|[,，]|(?:했으며|하였으며|되었으며|했고|하였고|되었고)", text):
        if re.search(r"\b\d{3,4}\s*년?|\d{3,4}년", clause):
            events.update(name for name, pattern in EVENTS.items() if re.search(pattern, clause, re.I))
    return {'foundation' if name=='inauguration' else name for name in events}


def classification_guard(claim: str, passage: str) -> str | None:
    """Prevent confident entailment across explicit incompatible class names.

    This is a comparison eligibility rule, not an assertion of which class is
    factually correct. Negated/complex definitions are left to existing review.
    """
    subject = re.escape(claim_subject(claim))
    pattern = rf"(?<![\w가-힣]){subject}(?:은|는|이|가)\s*(항성|행성|위성|포유류|어류|조류)(?:입니다|이다|이\b|다\b)"
    left = re.search(pattern, claim)
    right = re.search(pattern, passage)
    if not left or not right:
        return None
    groups = ({"항성", "행성", "위성"}, {"포유류", "어류", "조류"})
    if left[1] != right[1] and any({left[1], right[1]} <= group for group in groups):
        return "명시적 분류 핵심어 불일치: NLI 자동 지지 금지·분류 근거 사람 검토 필요"
    return None


def other_date_negation_guard(claim: str,passage: str) -> str | None:
    """Not happening in B is not a refutation of happening in A."""
    if re.search(r'아니|않|없|못',claim):
        return None
    years=lambda text:{int(re.search(r'\d{3,4}',m[0])[0]) for m in re.finditer(CALENDAR_YEAR,text)}
    left=years(claim)
    if len(left)!=1:
        return None
    target=dated_events(claim)
    for clause in re.split(r'[.!?。;\n]',passage):
        right=years(clause)
        if len(right)!=1 or left==right or dated_events(clause)!=target or len(target)!=1:
            continue
        for name,pattern in EVENTS.items():
            if ('foundation' if name=='inauguration' else name) not in target:
                continue
            suffix=r'(?:되|하|된|한|했|였|던|지|적|적이|이|은|는|\s|사실|기록){0,12}(?:않|없|못|아니)'
            if re.search(r'(?:'+pattern+r')'+suffix,clause,re.I):
                return '다른 연도의 부정 사실은 해당 연도 주장의 직접 반박 근거가 아님'
    return None


def comparison_guard(claim: str, passage: str, *, require_subject: bool = False, allow_cross_language: bool = False,
                     semantic_confirmed: bool = False, for_semantic_selection: bool = False) -> str | None:
    from app.services.passage_quality import valid_markdown_table,valid_key_value_table
    if (valid_markdown_table(passage) or valid_key_value_table(passage)) and not for_semantic_selection:
        return '구조화 표 근거: 열 대응의 자동 NLI 확정은 별도 검증 전까지 보류'
    if not allow_cross_language and needs_language_review(claim, passage):
        return "교차 언어 자동 판정 보류"
    if require_subject and not contains_subject(claim, passage):
        return "대상 일치 확인 불가"
    if reason := attribute_scope_guard(claim, passage):
        return reason
    if reason := composition_guard(claim, passage):
        return reason
    if reason := other_date_negation_guard(claim,passage):
        return reason
    semantic=semantic_confirmed or for_semantic_selection
    if reason := event_year_guard(claim, passage,allow_unparsed=semantic):
        return reason
    if (reason := classification_guard(claim, passage)) and not semantic:
        return reason
    claim_events, passage_events = dated_events(claim), dated_events(passage)
    if not claim_events and re.search(r"연도|언제|몇 년", claim):
        claim_events = {name for name, pattern in EVENTS.items() if re.search(pattern, claim, re.I)}
    if len(claim_events) == 1 and len(passage_events) > 1:
        return "여러 사건·연도가 포함된 근거의 자동 비교 보류"
    if claim_events and passage_events and not claim_events & passage_events:
        return "서로 다른 사건의 연도 비교 보류 (창제/반포·건립/복원 구분)"
    return None


def apply_classification_policy(claim,passage,prediction):
    """Counter-class evidence can refute, but lexical rules never make it false."""
    if re.search(r'아니|않|없',claim+passage):
        return prediction,False
    if classification_guard(claim,passage) and prediction.get('label')=='supported':
        return {'label':'neutral','confidence':0.,
            'probabilities':{'supported':0.,'refuted':0.,'neutral':1.}},True
    return prediction,False


def aggregate_predictions(candidates: list[tuple[dict[str, Any], Any]], threshold: float = .8):
    """Do not let one confident entailment hide a confident contradiction."""
    result, evidence = max(candidates, key=lambda pair: max(
        pair[0]["probabilities"]["supported"], pair[0]["probabilities"]["refuted"]
    ) * (.5 + pair[1].score * .5))
    decisive = {r["label"] for r, _ in candidates if r["confidence"] >= threshold and r["label"] != "neutral"}
    if decisive == {"supported", "refuted"}:
        return {"label": "neutral", "confidence": 0., "probabilities": {
            "supported": 0., "refuted": 0., "neutral": 1.}}, evidence, True
    return result, evidence, False
