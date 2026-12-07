"""Offline diagnosis/reproduction only. Never touches production code or review data."""
import json
import re
import socket
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from app.services.completion_policy import evidence_quality_reason, source_tier
from app.services.question_planning import retrieval_query
from app.services.tavily_search import classify_url
from app.services import web_retrieval

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/final-v23-1-no-answer-audit-20261026'
data = json.loads((OUT / '39건_답변미생성_상세진단.json').read_text(encoding='utf-8'))
network_attempts = []


def deny_network(*args, **kwargs):
    network_attempts.append(True)
    raise AssertionError('No network allowed in saved-log diagnosis')


def obvious_nonbody(text):
    """Descriptive audit tags, NOT a new production filter or factual gold."""
    stripped = text.strip()
    lines = [s.strip() for s in stripped.splitlines() if s.strip()]
    if re.fullmatch(r'=+\s*[^=\n]+\s*=+', stripped):
        return 'standalone_heading'
    if re.fullmatch(r'!\[[^\]]*\]\([^\n]+\)', stripped):
        return 'standalone_image'
    if '이 누리집은 대한민국 공식 전자정부 누리집입니다' in stripped:
        return 'government_site_banner'
    if lines and all(re.match(r'^[-*+]\s*\[[^\]]+\]\(#', line) for line in lines):
        return 'anchor_only_contents'
    return None


with patch('socket.create_connection', deny_network), patch('socket.getaddrinfo', deny_network):
    noise = []
    dropped_focus = []
    for case in data['cases']:
        for row in case['rows']:
            for candidate in row['semantic'].get('candidatesOriginal') or []:
                text = candidate['text']
                tag = obvious_nonbody(text)
                if tag:
                    noise.append({'caseId': case['id'], 'candidateId': candidate['id'],
                        'tag': tag, 'url': candidate['url'], 'text': text,
                        'currentQualityReason': evidence_quality_reason(text, candidate['url'], 'body', candidate['title'])})
        for requirement in (case.get('plan') or {}).get('intents', []):
            if requirement.get('plan_kind') == 'classification':
                query = retrieval_query(requirement)
                missing = [t for t in requirement['focus_terms'] if t not in query]
                if missing:
                    dropped_focus.append({'id': case['id'], 'question': case['question'],
                        'query': query, 'focusAbsentFromDiscoveryQuery': missing,
                        'note': 'Competing labels can intentionally be omitted; missing requested attributes may also reduce recall.'})

    # Synthetic transport failure: a successful exact-title response is followed
    # by a failed contextual search. No real requests or factual examples.
    fake = {'query': {'pages': [{'title': '합성대상', 'fullurl': 'https://example.invalid/synthetic',
        'extract': '합성대상은 합성 분류를 설명하는 테스트 자료입니다.'}]}}
    first_items = web_retrieval.parse_wikipedia_response(fake, '합성대상 분류', 1)
    assert first_items
    calls = []

    def fake_request(url, *args, **kwargs):
        calls.append('mocked')
        if len(calls) == 1:
            return fake
        raise HTTPError('https://example.invalid/mock', 429, 'synthetic rate limit', {}, None)

    with patch.object(web_retrieval, '_request_json', fake_request):
        actual = web_retrieval.search_wikipedia('합성대상 분류', top_k=1)
    assert len(calls) == 2 and actual.error == 'HTTP 429' and actual.items == []

    source_classification = []
    for url in ('https://www.rfc-editor.org/rfc/', 'https://www.ietf.org/', 'https://www.ittf.com/'):
        checked = classify_url(url)
        source_classification.append({'url': url, 'currentType': checked[1],
            'currentTier': source_tier({'url': checked[0], 'source_type': checked[1]}),
            'note': 'Current local registry classification only; no domain verification or page retrieval performed.'})

    rain = next(c for c in data['cases'] if c['id'] == 'R069')
    comparisons = [p for r in rain['rows'] for p in (r.get('comparisons') or []) if p.get('conflict')]
    same_source = []
    for p in comparisons:
        left, right = p['left_evidence'], p['right_evidence']
        same_source.append({'caseId': 'R069', 'sameURL': left['source_url'] == right['source_url'],
            'leftContainedInRight': left['text'] in right['text'], 'leftChars': len(left['text']),
            'rightChars': len(right['text']), 'leftContainsQuestion': '?' in left['text'],
            'forwardLabel': p['forward']['label'], 'forwardConfidence': p['forward']['confidence'],
            'reverseLabel': p['reverse']['label'], 'reverseConfidence': p['reverse']['confidence'],
            'interpretation': 'Suspected model/input-construction false conflict, not proof that independent sources disagree.'})

    held = [c for c in data['cases'] if c['stage'] == 'semantic_selection_held']
    report = {'networkAttempts': len(network_attempts), 'paidAPICalls': 0,
        'productionCodeChanged': False, 'reviewDataChanged': False,
        'obviousNonbodyCandidates': noise,
        'nonbodyCandidateCount': len(noise), 'nonbodyAffectedCases': sorted({r['caseId'] for r in noise}),
        'nonbodyPassingCurrentQualityGate': sum(r['currentQualityReason'] is None for r in noise),
        'heldCases': len(held), 'heldAtFull24Budget': sum(any(r['semantic'].get('candidates') == 24 for r in c['rows']) for c in held),
        'heldWithBudgetOmission': sum(any((r['semantic'].get('budgetOmitted') or 0) > 0 for r in c['rows']) for c in held),
        'classificationDiscoveryFocusOmission': dropped_focus,
        'syntheticWikiPartialFailure': {'mockRequests': len(calls), 'exactResultsBeforeFailure': len(first_items),
            'finalItems': len(actual.items), 'error': actual.error, 'reproducedLossOfPartialSuccess': True},
        'sourceClassificationExamples': source_classification, 'sameSourceConflict': same_source,
        'limits': ['Audit tags cover obvious structural artifacts only; they are not new truth labels.',
            'Candidate budget omission does not prove that the omitted passage contained the answer.',
            'The synthetic partial-failure reproduction cannot establish how many real429 cases failed at each subrequest.',
            'No counterfactual LLM/NLI run; no recovered-answer rate can be claimed.']}
    assert not network_attempts
    target = OUT / '로컬_원인재현_결과.json'
    with target.open('x', encoding='utf-8') as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(json.dumps({k: report[k] for k in ('networkAttempts', 'paidAPICalls', 'nonbodyCandidateCount',
        'nonbodyAffectedCases', 'nonbodyPassingCurrentQualityGate', 'heldCases', 'heldAtFull24Budget',
        'heldWithBudgetOmission', 'syntheticWikiPartialFailure', 'sameSourceConflict')}, ensure_ascii=False))
