"""Small Korean relation diagnostics, not a replacement factual classifier.

Only abstention is authorized by a mismatch. Never rewrite a claim as true.
Unparsed expressions stay explicitly unassessed.
"""
import re
from decimal import Decimal

EVENT_PATTERNS = {
    "창제": r"창제|발명", "반포": r"반포|공포",
    "설립": r"설립|창건|건립", "개장": r"개장|개관|문을\s*열",
    "폐쇄": r"폐쇄|폐관|문을\s*닫", "발사": r"발사",
    "관측 시작": r"관측을?\s*시작", "임무 종료": r"임무를?\s*종료",
    "체결": r"체결", "발효": r"발효", "개정": r"개정",
    "리모델링": r"리모델링", "복원": r"복원|중건|재건",
}
YEAR = re.compile(r"(?<!\d)(\d{3,4})\s*년(?!\s*(?:간|동안))")
CLAUSE = re.compile(r"[;\n,，]|(?<=[다요])\.\s*|(?:되었으며|하였으며|했으며|되었고|하였고|했고|였고|었고|았고|이며|하지만|반면)")
NATIVE = {"한":1,"두":2,"세":3,"네":4,"다섯":5,"여섯":6,"일곱":7,"여덟":8,"아홉":9,
          "열":10,"열한":11,"열두":12,"스무":20,"스물":20,"서른":30,"마흔":40,"마흔다섯":45}
UNITS = {"리터":("volume_ml",1000),"L":("volume_ml",1000),"밀리리터":("volume_ml",1),"mL":("volume_ml",1),
         "킬로미터":("distance_m",1000),"km":("distance_m",1000),"미터":("distance_m",1),"m":("distance_m",1),
         "퍼센트":("percent",1),"%":("percent",1),"주":("weeks",1),"원":("won",1),
         "개":("count",1),"명":("people",1),"시간":("hours",1)}
QUANTITY = re.compile(r"(?<![\w.])(" + "|".join(sorted(NATIVE,key=len,reverse=True))
    + r"|\d+(?:\.\d+)?)\s*(" + "|".join(sorted(UNITS,key=len,reverse=True))
    + r")(?=\s|[.,!?]|$|(?:이다|입니다|이|가|는|은|의|를|을|에|다)\b)")


def event_bindings(text):
    rows = []
    entity=None
    for clause in CLAUSE.split(text):
        actor=re.match(r'\s*([^.,;\n]{1,70}?)(?:은|는|이|가)\s',clause)
        if actor:entity=actor[1].strip()
        years = list(YEAR.finditer(clause))
        events = [(name, m) for name, pattern in EVENT_PATTERNS.items() for m in re.finditer(pattern,clause)
                  if not re.match(r"\s*(?:(?:에\s*)?(?:앞서|앞선|앞으로|이전|이후|전후|전\b|후\b)|(?:을|를)\s*(?:앞두|위해|위한))", clause[m.end():])]
        # An unmodelled competing predicate is not a date for the remaining
        # event. '반포에 앞서 1445년 ... 완성' must never become 1445 반포.
        competing = re.search(r"완성|편찬|발견|출판|착공|준공", clause)
        if competing:
            continue
        # Multiple dates/predicates in one unsplit clause are deliberately not guessed.
        if len(years) == 1 and len(events) == 1:
            rows.append({"event":events[0][0],"year":int(years[0][1]),"clause":clause.strip(),
                         'entity':entity,
                         "negated":bool(re.search(r"않|아니|못|없",clause))})
    return rows


_EVENT_YEAR_SCOPE_HOLD = re.compile(
    r'추정|추측|가정|가능성|미정|논란|설에\s*따르면|전해진|알려진|주장|예정|계획|연기|정정|'
    r'일부|최소|최대|이상|이하|이전|이후|전후|무렵|즈음|경에|근처|혹은|또는|아니|않|못|없|'
    r'아직|다시|재차|재설립|재개장|재발사|(?:만약|경우|때에|한정)|'
    r'\d\s*년(?:대|째|간| 동안)|(?:^|\s)약\s*\d|[?？~∼～]')


def event_year_comparison_scope(claim, passage, audit=None):
    """Bind one explicit entity, event and exact date; never replace model output."""
    from app.services.event_comparison_scope import requested_dated_event
    audit=audit if audit is not None else audit_relations(claim,passage)
    a,b=audit['claim_events'],audit['evidence_events']
    if (len(a)!=1 or len(b)!=1 or any(len(YEAR.findall(t))!=1 or _EVENT_YEAR_SCOPE_HOLD.search(t)
                                    for t in (claim,passage))):
        return None
    left,right=a[0],b[0]
    if (not left.get('entity') or left.get('entity')!=right.get('entity') or left['event']!=right['event']
            or left['negated'] or right['negated']):
        return None
    entity_head=rf'^{re.escape(left["entity"])}(?:은|는|이|가)\s'
    if not all(re.match(entity_head,row['clause']) for row in (left,right)):
        return None
    # The legacy event family groups 창건/설립/건립; a family match alone
    # does not distinguish initial construction from reconstruction.
    claim_event,passage_event=requested_dated_event(claim),requested_dated_event(passage)
    if (claim_event is not None or passage_event is not None) and claim_event!=passage_event:
        return None
    event=left['event']
    predicates=[re.findall(EVENT_PATTERNS[event], t) for t in (claim,passage)]
    if not predicates[0] or predicates[0]!=predicates[1] or len(predicates[0])!=1:
        return None
    label='supported' if left['year']==right['year'] else 'refuted'
    blocking=[c for c in audit['checks'] if c['status'] in {'missing','mismatch'}]
    if label=='refuted':
        if len(blocking)!=1 or blocking[0]['kind']!='event_year' or blocking[0]['status']!='mismatch':
            return None
    elif blocking or not any(c['kind']=='event_year' and c['status']=='aligned' for c in audit['checks']):
        return None
    return {'method':'same-explicit-entity-event-year-v144','entity':left['entity'],'event':event,
            'claim_year':left['year'],'evidence_year':right['year'],'required_nli_label':label,
            'truth_judgment':False}


def quantities(text):
    rows = []
    for match in QUANTITY.finditer(text):
        value = Decimal(NATIVE[match[1]]) if match[1] in NATIVE else Decimal(match[1])
        dimension, factor = UNITS[match[2]]
        prefix=text[:match.start()]
        # Strip formatting for attribute parsing ONLY; NLI input stays verbatim.
        prefix=re.sub(r'\[([^\]]+)\]\([^)]*\)',r'\1',prefix)
        prefix=re.sub(r'[*_`]','',prefix)
        prefix=prefix[-100:]
        attribute=re.search(r'([가-힣A-Za-z]+)의\s*(?:수|개수)(?:은|는|이|가)?\s*$',prefix)
        if not attribute:attribute=re.search(r'([가-힣A-Za-z]+?)(?:은|는|이|가)\s*$',prefix)
        name=attribute[1] if attribute else None
        if name in {'수','개수'}:name=None
        rows.append({"raw":match[0],"dimension":dimension,"value":str(value * factor),
            'attribute':name})
    return rows


def action_polarities(text):
    actions = {"사진 촬영":r"사진\s*촬영", "동영상 촬영":r"동영상\s*촬영",
               "환불":r"환불", "양도":r"양도", "대출":r"대출", "국제전화":r"국제전화"}
    rows = []
    for clause in CLAUSE.split(text):
        matches = [name for name,pattern in actions.items() if re.search(pattern,clause)]
        if len(matches)!=1:
            continue
        negative = bool(re.search(r"않|아니|불가|불가능|금지|제외|못",clause))
        positive = bool(re.search(r"허용|가능|포함|할 수 있",clause))
        if not negative and not positive:
            continue
        # A role/time restriction must not spill onto another role/day.
        scope = sorted(set(re.findall(r"직원|외부인|재학생|교직원|월요일|화요일|수요일|목요일|금요일|토요일|일요일",clause)))
        rows.append({"action":matches[0],"negative":negative,"scope":scope,"clause":clause.strip()})
    return rows


def audit_relations(claim: str, passage: str) -> dict:
    # Import lazily to avoid coupling the source adapters to policy modules.
    from app.services.reference_sources import contains_subject
    left, right = event_bindings(claim), event_bindings(passage)
    lq, rq = quantities(claim), quantities(passage)
    checks = []
    from app.services.quantity_binding import compare_quantities
    bound_quantity=compare_quantities(claim,passage)
    if bound_quantity['status']!='unassessed' or bound_quantity['requires_review']:
        checks.append({'kind':'bound_quantity','status':'aligned' if bound_quantity['status']=='aligned' else
            'missing' if bound_quantity['status']=='unassessed' else 'mismatch',
            'message':bound_quantity['note']})
    same_subject = contains_subject(claim,passage)
    demonstrative = re.match(r"^((?:이|그|해당)\s+[가-힣A-Za-z]+?)(?:에서는|에는|에서|의|은|는|이|가)\s",claim)
    if demonstrative:
        same_subject = demonstrative[1] in passage
    if same_subject:
        for target in action_polarities(claim):
            matches = [r for r in action_polarities(passage) if r["action"]==target["action"] and r["scope"]==target["scope"]]
            if len(matches)==1 and matches[0]["negative"]!=target["negative"]:
                checks.append({"kind":"negation_scope","status":"mismatch",
                    "message":f"{target['action']}의 허용·부정 범위가 다름: 주장 «{target['clause']}» / 근거 «{matches[0]['clause']}»"})
        for target in left:
            entity_matches=[r for r in right if not (r.get('entity') and target.get('entity'))
                            or r['entity']==target['entity']]
            matches = [r for r in entity_matches if r["event"] == target["event"] and not r["negated"] and not target["negated"]]
            if matches and len({r["year"] for r in matches}) == 1:
                different = matches[0]["year"] != target["year"]
                checks.append({"kind":"event_year","status":"mismatch" if different else "aligned",
                    "message":f"{target['event']}: 주장 {target['year']}년 / 근거 {matches[0]['year']}년"})
            elif entity_matches and not matches:
                checks.append({"kind":"event_year","status":"missing",
                    "message":f"{target['event']} 연도 직접 근거 없음: 다른 사건의 날짜로 확정할 수 없음"})
        # Single comparable quantity only. Multiple quantities and qualifiers
        # are not arithmetic proofs (rates, ranges, approximations, time scope).
        if (len(lq) == len(rq) == 1 and lq[0]["dimension"] == rq[0]["dimension"]
                and lq[0].get('attribute') and lq[0]['attribute']==rq[0].get('attribute')):
            if not re.search(r"약|최소|최대|이상|이하|미만|초과|부터|까지|않|아니|못|없",claim+passage):
                equal = Decimal(lq[0]["value"]) == Decimal(rq[0]["value"])
                checks.append({"kind":"quantity","status":"aligned" if equal else "mismatch",
                    "message":f"수치·단위 비교: 주장 {lq[0]['raw']} / 근거 {rq[0]['raw']} (동일 속성·시점 확인 필요)"})
    if re.search(r"않|아니|못|없|금지|제외",claim+passage):
        checks.append({"kind":"negation","status":"unassessed",
            "message":"부정 표현 감지: 부정 대상과 범위는 NLI와 원문을 함께 검토해야 함"})
    blocked = any(c["status"] in {"mismatch","missing"} for c in checks)
    return {"claim_events":left,"evidence_events":right,"claim_quantities":lq,"evidence_quantities":rq,
            'bound_quantity':bound_quantity,
            "checks":checks,"requires_review":blocked,"note":"구문 기반 비교이며 사실 진위 판정이 아닙니다."}


def relation_guard(claim: str, passage: str) -> str | None:
    audit = audit_relations(claim,passage)
    reasons = [c["message"] for c in audit["checks"] if c["status"] in {"mismatch","missing"}]
    return "관계 충돌·직접 근거 부족으로 자동 판정 보류: " + " / ".join(reasons) if reasons else None


def neutral_search_query(claim):
    """Remove asserted date/value from a supported attribute query, not from proof."""
    from app.services.reference_sources import claim_subject
    subject=claim_subject(claim)
    if len(subject)<2:
        return claim
    events=[name for name,pattern in EVENT_PATTERNS.items() if re.search(pattern,claim)]
    if len(events)==1:
        return f"{subject} {events[0]} 연도"
    if len(quantities(claim))==1:
        attribute=re.search(r"용량|기간|할인율|좌석|승객|높이|길이|가격",claim)
        if attribute:
            return f"{subject} {attribute[0]}"
    return claim


def apply_relation_policy(prediction, audit):
    blocking = [c for c in audit["checks"] if c["status"] in {"missing","mismatch"}]
    # Preserve an existing NLI refutation when the narrowly parsed event/action
    # mismatch agrees with it. The rule never produces a refutation itself.
    consistent_refutation = prediction["label"] == "refuted" and blocking and all(
        c["status"] == "mismatch" and c["kind"] in {"event_year","negation_scope"} for c in blocking)
    numeric_disagreement = prediction["label"] == "refuted" and any(
        c["kind"] in {"quantity","bound_quantity"} and c["status"] == "aligned" for c in audit["checks"])
    if (audit["requires_review"] and not consistent_refutation) or numeric_disagreement:
        return {"label":"neutral","confidence":0.,
                "probabilities":{"supported":0.,"refuted":0.,"neutral":1.}}, True
    return prediction, False
