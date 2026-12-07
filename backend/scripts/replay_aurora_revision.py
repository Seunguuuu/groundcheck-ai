"""Controlled same-run replay with a historical erroneous answer and fixed NASA evidence.

Run from the deployed app/model environment. Never calls a search provider.
"""

import argparse
import hashlib
import json
from pathlib import Path

from app.config import settings
from app.graph import VerificationGraph
from app.services.llm import LLMService, factual_claim_spans
from app.services.nli import NLIService
from app.services.retrieval import split_atomic_claims


SOURCE = {
    'id': 'nasa-aurora-ko-controlled-replay',
    'source': 'NASA Science: Auroras (실험자가 고정한 한국어 번역 요약)',
    'source_url': 'https://science.nasa.gov/sun/auroras/',
    'source_type': 'government', 'publisher': 'NASA', 'score': 1.0,
    'text': '오로라는 우주에서 온 고에너지 입자가 지구 대기 중 원자와 분자에 충돌할 때 빛을 내는 현상이다. '
            '태양풍은 지구 자기장과 상호작용하며, 대기 원자와 분자는 충돌로 받은 여분의 에너지를 빛으로 방출한다.',
}


class ReplayLLM(LLMService):
    def __init__(self, live):
        self.calls = 0
        self._provider = 'offline'
        self._model = None
        if live:
            if not settings.gemini_api_key:
                raise RuntimeError('Gemini API key not available in runtime')
            from google import genai
            from google.genai import types
            self._provider = 'gemini'
            self._model = genai.Client(api_key=settings.gemini_api_key, http_options=types.HttpOptions(
                retry_options=types.HttpRetryOptions(attempts=1), timeout=60000))

    def select_question_sentences(self, *_):
        return []  # Fixed human-supplied evidence; no Gemini evidence reselection.

    def _invoke(self, *args, **kwargs):
        if self._provider != 'gemini' or self.calls >= 1:
            raise RuntimeError('Replay permits at most one Gemini request')
        self.calls += 1
        return super()._invoke(*args, **kwargs)


def read_initial(path):
    raw = path.read_bytes()
    wrapper = json.loads(raw)
    result = wrapper.get('result', wrapper)
    question, draft = result['question'], result['answer']
    if '오로라' not in question or '자기장과 마찰하여' not in draft:
        raise ValueError('Unexpected archive answer; no model was called')
    return question, draft, hashlib.sha256(raw).hexdigest()


def verify(graph, question, answer, iteration=0, structure=None):
    claims = factual_claim_spans(answer, split_atomic_claims(answer))
    state = {'question': question, 'answer': answer, 'claims': claims,
             'answer_structure': structure, 'iteration': iteration,
             'question_evidence': [SOURCE], 'claim_evidence': {c: [SOURCE] for c in claims},
             'research_attempts': 1, 'repair_attempts': 1}
    updated = {**state, **graph._verify(state)}
    return updated, graph._route_after_verification(updated)


def run(path, live):
    question, draft, sha256 = read_initial(path)
    if settings.nli_mode != 'transformers' or settings.web_validation_enabled:
        raise ValueError('Require NLI_MODE=transformers and WEB_VALIDATION_ENABLED=false')
    graph = VerificationGraph.__new__(VerificationGraph)
    graph.llm = ReplayLLM(live)
    graph.nli = NLIService()
    graph.nli.warmup()
    initial, route = verify(graph, question, draft)
    report = {'question': question, 'archived_answer_sha256': sha256, 'source': SOURCE,
              'mode': 'fixed_prior_output_and_independent_evidence', 'search_calls': 0,
              'generative_calls': 0, 'nli_model': settings.nli_model, 'draft': draft,
              'initial': initial, 'initial_route': route, 'final': None,
              'outcome': 'no_refinement' if route != 'refine' else 'refinement_not_authorized_in_this_invocation'}
    direct_refutation = any(v.get('label') == 'refuted' and v.get('confidence', 0) >= .8
                            and v.get('verification_method') == 'nli' for v in initial['verdicts'])
    if route == 'refine' and not direct_refutation:
        report['outcome'] = 'refine_route_without_qualifying_refutation_no_paid_call'
    if route == 'refine' and direct_refutation and live:
        try:
            revised = graph._refine(initial)
            final, last_route = verify(graph, question, revised['answer'], revised['iteration'], revised['answer_structure'])
            report.update(final=final, final_route=last_route, outcome='revised_requires_independent_fact_review')
        except Exception as exc:
            report.update(outcome='execution_error_no_retry', error_type=type(exc).__name__,
                          provider_status=getattr(exc, 'code', None))
        report['generative_calls'] = graph.llm.calls
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--live-gemini', action='store_true')
    args = parser.parse_args()
    # Reserve a unique record before any paid work; never silently replay it.
    with args.output.open('x', encoding='utf-8') as target:
        report = run(args.archive, args.live_gemini)
        json.dump(report, target, ensure_ascii=False, indent=2)
    print(report['outcome'], report['initial_route'], report['generative_calls'])


if __name__ == '__main__':
    main()
