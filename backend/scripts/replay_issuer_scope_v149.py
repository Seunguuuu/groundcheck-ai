"""Replay only the stored generation/issuer-input boundary; never submit a job.

Default: policy replay with a deliberately overconfident NLI double. Opt in to
the actual, already cached model with --local-nli. Both modes disable network
access during replay, and neither answers new questions nor measures accuracy.
"""
import argparse
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
import re
import socket
import sys
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import graph as graph_module
from app.services.evidence_trace import text_hash, valid_input_snapshot
from app.services.structured_answer import build_structure, validated_structure
from app.version import PIPELINE_VERSION


DEFAULT_JOB = 'f9d6e1b7-2930-47b1-b3b6-7f591312815e'
SCHEMA = 'issuer-scope-replay-v149'
BEFORE_VERSION = 'question-first-v148-bounded-passage-and-issuer-nli'


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read_local_job(job_id):
    # UUID validation, fixed loopback host, no redirect, no proxy, only GET.
    target = 'http://127.0.0.1:8000/verification-jobs/' + str(UUID(job_id))
    with build_opener(ProxyHandler({}), _NoRedirect()).open(target, timeout=10) as response:
        return json.load(response)


def _provider_forbidden(*args, **kwargs):
    raise AssertionError('offline replay may not use a network/provider/LLM method')


def _checked_original(job):
    result = job.get('result') or {}
    coverage = result.get('answer_coverage') or {}
    original = result.get('answer', '')
    question = result.get('question', '')
    structure = validated_structure(question, original, coverage.get('structured_answer'))
    provenance = coverage.get('web_corroboration') or {}
    originals = result.get('question_evidence') or []
    selected = [row for row in originals if row.get('id') in set(provenance.get('evidence_ids') or [])]
    counts = (coverage.get('evidence_pipeline') or {}).get('bottlenecks') or {}
    claim_steps = coverage.get('claim_retrieval') or []
    diagnoses = [((row.get('issuer_clause_nli') or {}).get('reason')) for row in claim_steps]
    verdicts = result.get('verdicts') or []
    if (job.get('status') != 'succeeded' or job.get('pipeline_version') != BEFORE_VERSION
            or result.get('status') != 'needs_review' or not result.get('persisted')
            or not structure or structure['facts'] != [original] or result.get('initial_answer') != original
            or len(verdicts) != 1 or verdicts[0].get('claim') != original or len(selected) != 1
            or provenance.get('requires_human_review') is not True
            or counts.get('raw_pairs') != 0 or diagnoses != ['edition_grade_or_target_unresolved']):
        raise ValueError('not the archived v148 issuer-scope omission case')
    if not coverage.get('retrieval') or not isinstance(selected[0].get('text'), str):
        raise ValueError('retained original or retrieval receipts are missing')
    return result, coverage, structure, selected[0]


def _fixtures(draft):
    # Mutated WCAG controls are not observations from real jobs. Do not
    # apply replacements to a changed/disagreeing archive by guessing.
    subject = '텍스트 및 텍스트 이미지'
    if draft.count(subject) != 1 or draft.count('7대 1') != 1 or draft.count('AAA 등급') != 1:
        raise ValueError('unexpected draft text for the frozen contrast fixtures')
    return (
        ('observed_scope_omission', draft, True, True),
        ('wrong_limit_and_omission', draft.replace('7대 1', '4.5대 1', 1), False, False),
        ('opposite_scope', draft.replace(subject, '큰 크기의 '+subject, 1), False, False),
        ('unconditional_scope', draft.replace(subject, '모든 '+subject, 1), False, False),
        ('wrong_grade', draft.replace('AAA 등급', 'AA 등급', 1), False, False),
        ('already_explicit_scope', draft.replace(subject, '일반 크기의 '+subject, 1), False, True),
    )


def stub_predict(_premise, _hypothesis):
    return {'label':'supported','confidence':.98,
            'probabilities':{'supported':.98,'neutral':.01,'refuted':.01}}


def actual_local_predictor():
    from app.services import nli
    if nli.settings.nli_mode != 'transformers':
        raise RuntimeError('run --local-nli in the existing transformers runtime')
    if os.getenv('HF_HUB_OFFLINE') != '1' or os.getenv('TRANSFORMERS_OFFLINE') != '1':
        raise RuntimeError('set HF_HUB_OFFLINE=1 and TRANSFORMERS_OFFLINE=1 for strict local model replay')
    model = nli.NLIService()
    return model.predict


def _collect_actual_result(state, original_evidence, predictions):
    rows = [row for v in state.get('verdicts', []) for row in v.get('relation_checks', [])
            if row.get('issuer_clause_nli')]
    for row in rows:
        snapshot = row.get('input_snapshot')
        if (not valid_input_snapshot(snapshot) or snapshot['premise'] != original_evidence['text']
                or snapshot['hypothesis'] not in state['claims'] or row.get('source_url') != original_evidence['source_url']):
            raise AssertionError('issuer replay lost byte-exact original model-pair provenance')
    raw = [row['raw_prediction'] for row in rows if isinstance(row.get('raw_prediction'), Mapping)]
    if len(raw) > len(predictions):
        raise AssertionError('stored model results outnumber actual local predictor calls')
    if any((row['input_snapshot']['premise'],row['input_snapshot']['hypothesis']) not in predictions
           for row in rows if isinstance(row.get('raw_prediction'), Mapping)):
        raise AssertionError('stored model pair did not match an actual local predictor call')
    return [{'label': None if r.get('processing_failed') or r.get('input_limit_exceeded') else r['label'],
             'confidence': None if r.get('processing_failed') or r.get('input_limit_exceeded') else r['confidence'],
             'processing_failed': bool(r.get('processing_failed')), 'input_limit_exceeded': bool(r.get('input_limit_exceeded'))}
            for r in raw]


def replay(job, predict, *, uses_actual_nli=False):
    saved, coverage, saved_structure, original_evidence = _checked_original(job)
    graph = object.__new__(graph_module.VerificationGraph)
    graph.llm = SimpleNamespace(provider='offline-frozen-answer', generate=_provider_forbidden,
        select_question_sentences=_provider_forbidden, decompose=_provider_forbidden, refine=_provider_forbidden)
    rows = []
    with (patch.object(graph_module, 'settings', replace(graph_module.settings, nli_mode='transformers', web_validation_enabled=False)),
          patch.object(graph_module, 'search_external_sources', _provider_forbidden),
          patch.object(socket.socket, 'connect', _provider_forbidden),
          patch.object(socket.socket, 'connect_ex', _provider_forbidden),
          patch.object(socket, 'getaddrinfo', _provider_forbidden)):
        for id, answer, should_repair, should_compare in _fixtures(saved['answer']):
            source = deepcopy(original_evidence)
            observed = id=='observed_scope_omission'
            if observed:
                structure=deepcopy(saved_structure)
            else:
                answer, structure = build_structure(saved['question'], {'facts':[answer],
                    'direct_answer':saved_structure['direct_answer']['proposed'],'limitations':[]}, atomic_split=True)
            predictions=[]

            def record(premise, hypothesis):
                predictions.append((premise, hypothesis))
                return predict(premise, hypothesis)

            graph.nli = SimpleNamespace(predict=record)
            state = {'question':saved['question'], 'answer':answer, 'initial_answer':answer,
                'answer_structure':structure, 'answer_mode':'generated', 'generation_blocked':False,
                'question_evidence':[source], 'provisional_evidence':[source], 'evidence':[],
                'question_retrieval':deepcopy(coverage['retrieval']), 'supplemental_research':[],
                'question_intents':deepcopy((coverage.get('question_plan') or {}).get('intents') or []),
                'iteration':0, 'revision_history':[]}
            state.update(graph._decompose(state))
            state.update(graph._retrieve_claim_evidence(state))
            state.update(graph._verify(state))
            audit = state.get('answer_coverage', {}).get('issuer_scope_repair') or {}
            was_repaired = audit.get('status')=='repaired'
            comparisons = _collect_actual_result(state, source, predictions)
            route = graph._route_after_verification(state)
            actual_kept_original = (state['initial_answer'] == answer and source == original_evidence
                and state['question_evidence'] == [original_evidence])
            if (was_repaired != should_repair or bool(comparisons) != should_compare
                    or (state['answer']!=answer) != should_repair or not actual_kept_original
                    or route != 'human_review'):
                raise AssertionError(f'unexpected issuer-scope policy path for {id}')
            rows.append({'id':id,'provenance':'stored_paid_run_input' if observed else 'synthetic_mutation',
                'before':answer,'after':state['answer'],'initial_answer_preserved':actual_kept_original,
                'repair_status':audit.get('status'),'route':route,'model_pairs':comparisons,
                'source_sha256':text_hash(source['text']),'new_external_requests':0})
    return {'schema':SCHEMA,'saved_job_id':job.get('job_id'),'before_version':BEFORE_VERSION,
            'before':{'answer':saved['answer'],'source_sha256':text_hash(original_evidence['text']),
                      'pair_count':0,'gate':'edition_grade_or_target_unresolved'},
            'after_version':PIPELINE_VERSION,'uses_actual_nli':uses_actual_nli,'paid_requests':0,
            'is_new_end_to_end_run':False,'accuracy_claimed':False,'rows':rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--saved-job', default=DEFAULT_JOB, help='UUID to read from local saved-job endpoint')
    source.add_argument('--saved-json', type=Path, help='exported saved-job response JSON')
    parser.add_argument('--local-nli', action='store_true', help='use only the already cached transformers model')
    args = parser.parse_args()
    job = (json.loads(args.saved_json.read_text(encoding='utf-8-sig')) if args.saved_json else read_local_job(args.saved_job))
    report = replay(job, actual_local_predictor() if args.local_nli else stub_predict, uses_actual_nli=args.local_nli)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__=='__main__':
    main()
