"""Offline script tests; synthetic input only, no model/repository/provider."""
import json
import sys

import pytest

from scripts.replay_advisory_scope_v36 import replay, main


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def source(tmp_path):
    path = tmp_path / 'comparison.json'
    write_json(path, {'cases': [
        {'id': 'R1', 'question': '표본은 가장 큰가요?',
         'currentDraft': {'text': '표본은 약 17위입니다.'},
         'finalHumanReview': {'adequacy': 'secret_human_label'}},
        {'id': 'R2', 'question': '표본은 몇 개인가요?', 'currentDraft': {'text': '표본은 4개입니다.'}},
        {'id': 'R3', 'question': '표본은 무엇인가요?', 'currentDraft': None},
    ]})
    return path


def test_replay_counts_text_gate_only_and_preserves_originals(tmp_path):
    path = source(tmp_path)
    before = path.read_bytes()
    report = replay(path)
    assert report['counts']['historical'] == {'texts': 2, 'gate_pass': 1, 'gate_hold': 1}
    assert report['provider_calls'] == 0 and report['fresh_generation_performed'] is False
    assert report['factual_accuracy'] is None and report['human_nli_agreement'] is None
    assert report['human_labels_used'] is False
    assert 'secret_human_label' not in json.dumps(report)
    assert path.read_bytes() == before


def test_live_draft_and_grounded_control_are_separate_not_new_model_runs(tmp_path):
    path = source(tmp_path)
    logs = tmp_path / 'logs'; logs.mkdir()
    write_json(logs / 'ledger.json', {'jobs': {}})
    write_json(logs / 'P001.json', {'id': 'P001', 'question': '표본은 가장 큰가요?', 'httpStatus': 200,
        'result': {'question': '표본은 가장 큰가요?', 'verdicts': [], 'answer': '보류',
                   'answer_coverage': {'reference_explanation': {'status': 'unverified', 'text': '표본은 17위입니다.'}}}})
    write_json(logs / 'P002.json', {'id': 'P002', 'question': '표본은 몇 개인가요?', 'httpStatus': 200,
        'result': {'question': '표본은 몇 개인가요?', 'verdicts': [{'claim': '표본은 4개입니다.'}],
                   'answer': '표본은 4개입니다.', 'answer_coverage': {}}})
    report = replay(path, logs)
    assert report['counts']['preserved_live_drafts']['gate_hold'] == 1
    assert report['counts']['grounded_answer_shape_controls']['gate_pass'] == 1
    assert len(report['source_sha256']) == 3


def test_question_identity_mismatch_rejected(tmp_path):
    path = source(tmp_path)
    logs = tmp_path / 'logs'; logs.mkdir()
    write_json(logs / 'P001.json', {'id': 'P001', 'question': '표본 질문?', 'httpStatus': 200,
                                   'result': {'question': '다른 질문?'}})
    with pytest.raises(ValueError, match='identity'):
        replay(path, logs)


def test_cli_refuses_to_overwrite_prior_diagnostic(tmp_path, monkeypatch, capsys):
    path = source(tmp_path); target = tmp_path / 'report.json'
    monkeypatch.setattr(sys, 'argv', ['replay', '--comparison', str(path), '--output', str(target)])
    main()
    assert json.loads(capsys.readouterr().out)['provider_calls'] == 0
    before = target.read_bytes()
    with pytest.raises(FileExistsError): main()
    assert target.read_bytes() == before
