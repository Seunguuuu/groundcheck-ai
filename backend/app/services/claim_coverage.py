"""Local answer-span accounting, not a truth or factuality classifier.

Model extraction may group complete source sentences, but cannot discard a
sentence or remove its conditions/negation. Unknown prose is conservatively a
verification target. Only standalone response particles and narrowly specified
system absence/standalone limitation notices are excluded with original spans.
No provider calls or answer facts here. Unknown or mixed prose remains required.
"""
import hashlib
import json
import re
from app.services.limitation_notice import is_limitation_notice


_BOUNDARY = re.compile(r'(?<=[.!?。！？])\s+')
# Require discourse punctuation (or a standalone particle): Korean "네 개"
# means four items, not a yes-prefix whose quantity may be discarded.
_PARTICLE = re.compile(r'^(?:예|네|아니요|아니오)(?:[,，.!。]+\s*|\s*$)')
_NOTICE = re.compile(
    r'(?:질문에\s*직접\s*답할\s*)?(?:충분한\s*)?(?:검증\s*)?'
    r'근거를\s*찾지\s*못해\s*답변을\s*생성하지\s*않았습니다[.!。]?'
    r'|(?:정보가\s*없습니다|알\s*수\s*없습니다|확인할\s*수\s*없습니다|근거가\s*부족합니다)[.!。]?'
    r'|외부\s*출처를\s*확인하거나\s*질문을\s*구체화해\s*주세요[.!。]?'
    r'|(?:(?:직접\s*)?근거가\s*(?:없어|부족하여)\s*)?(?:판단|답변|확정)을\s*보류합니다[.!。]?'
)


def answer_span_inventory(answer):
    """Whole original sentence spans, including short facts and long contexts.

    Do not split at commas/conjunctions/newlines alone: they may separate a
    condition, list heading or negation from its predicate. A long intact unit
    is passed to the existing NLI input-limit guard, never silently cut.
    """
    units = []; excluded=[]
    start = 0
    for end, following in [(m.start(), m.end()) for m in _BOUNDARY.finditer(answer)] + [(len(answer), len(answer))]:
        raw = answer[start:end]
        left = start + len(raw) - len(raw.lstrip())
        right = start + len(raw.rstrip())
        text = answer[left:right]
        if match := _PARTICLE.match(text):
            left += match.end()
            left += len(answer[left:right]) - len(answer[left:right].lstrip())
            text = answer[left:right]
        # Do not drop short, numeric or symbol-only answers (e.g. 7 or ∞).
        if text:
            span={'start':left,'end':right,'text':text}
            if is_limitation_notice(text):
                excluded.append({**span,'reason':'limitation_notice','nli_evaluated':False})
            elif _NOTICE.fullmatch(text):
                excluded.append({**span,'reason':'system_absence_notice','nli_evaluated':False})
            else:units.append(span)
        start = following
    return {'required':units,'excluded':excluded}


def _units(answer):
    return answer_span_inventory(answer)['required']


def _aligned_claims(answer, claims, units):
    """Reject claims cutting through any sentence even if they are substrings."""
    result = []
    excluded=answer_span_inventory(answer)['excluded']
    for claim in claims:
        if not isinstance(claim, str) or not claim.strip():
            continue
        claim = claim.strip()
        if match := _PARTICLE.match(claim):
            claim = claim[match.end():].strip()
        if not claim or claim in result:
            continue
        offset = 0
        while (start := answer.find(claim, offset)) >= 0:
            end = start + len(claim)
            intersecting = [u for u in units if start < u['end'] and end > u['start']]
            overlaps_notice=any(start < u['end'] and end > u['start'] for u in excluded)
            if intersecting and not overlaps_notice and all(start <= u['start'] and end >= u['end'] for u in intersecting):
                result.append(claim)
                break
            offset = start + 1
    return result


def complete_answer_claims(answer, proposed_claims):
    """Repair omissions locally, keeping full source context without rewriting.

    No silent 200-sentence cap: the graph's explicit 20-claim budget is audited
    against the full answer afterwards. Model empty/invalid lists cannot erase
    factual-looking prose. This does not assert that retained prose is true.
    """
    inventory=answer_span_inventory(answer)
    units = inventory['required']
    safe = _aligned_claims(answer, proposed_claims if isinstance(proposed_claims, (list, tuple)) else [], units)
    for unit in units:
        if not any(unit['text'] in claim for claim in safe):
            safe.append(unit['text'])
    return safe


def audit_claim_coverage(answer, claims):
    """Recompute from the current answer and actual checked claim strings.

    Each source unit must occur intact within one claim; the union of detached
    fragments cannot certify a sentence's conditions or negation. Hashes are
    diagnostic identities, not trusted cached verdicts.
    """
    inventory=answer_span_inventory(answer)
    units = inventory['required']
    provided = list(claims) if isinstance(claims, (list, tuple)) else []
    safe = _aligned_claims(answer, provided, units)
    missing = [u for u in units if not any(u['text'] in c for c in safe)]
    issues = (['답변 일부가 검증 대상 주장에 온전히 포함되지 않아 전체 답변의 자동 확정을 보류했습니다. '
               f'누락·문맥 절단 구간 {len(missing)}개를 확인해야 합니다. 거짓 판정은 아닙니다.'] if missing else [])
    return {
        'method': 'whole-answer-spans-v1', 'complete': not missing,
        'answer_sha256': hashlib.sha256(answer.encode('utf-8')).hexdigest(),
        'claims_sha256': hashlib.sha256(json.dumps(provided, ensure_ascii=False).encode('utf-8')).hexdigest(),
        'required_spans': len(units), 'covered_spans': len(units) - len(missing),
        'excluded_spans':inventory['excluded'],
        'excluded_spans_are_verified':False,
        'uncovered_spans': missing, 'issues': issues,
        'note': '원문 구간 포함 검사이며 의미의 완전성·NLI 정확도·사실 진실성을 보장하지 않습니다.',
    }
