import io
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest
from scripts import run_regression as runner


def arguments(tmp_path, **overrides):
    args = dict(cases=str(Path(__file__).parents[2] / "examples/regression-20.json"),
        url="http://localhost:8000", output=str(tmp_path / "experiment.json"),
        limit=1, allow_api=True, resume=False)
    return SimpleNamespace(**{**args, **overrides})


def test_runner_requires_opt_in_before_any_network(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "urlopen", lambda *a, **k: pytest.fail("No consent: no request"))
    with pytest.raises(ValueError, match="allow-api"):
        runner.run(arguments(tmp_path, allow_api=False))


def test_question_only_runner_never_sends_expected_or_document(tmp_path, monkeypatch):
    source = tmp_path / 'questions.json'
    source.write_text(json.dumps([{'id': 'question-only', 'kind': 'control',
        'question': '한글 창제 연도', 'expected': 'secret expected', 'reference_url': 'https://example.org'}]), encoding='utf-8')
    def fake(request, **kwargs):
        if isinstance(request, str):
            return io.BytesIO(b'{}')
        assert json.loads(request.data) == {'question': '한글 창제 연도'}
        return io.BytesIO(b'{"status":"no_claims","answer":"fixture"}')
    monkeypatch.setattr(runner, 'urlopen', fake)
    runner.run(arguments(tmp_path, cases=str(source)))


def test_runner_resume_and_reference_never_sent_to_model(tmp_path, monkeypatch):
    requests = []
    def open_fake(request, **kwargs):
        if isinstance(request, str):
            return io.BytesIO(json.dumps({"llm_mode": "test", "pipeline_version": "v2"}).encode())
        payload = json.loads(request.data)
        requests.append(payload)
        assert set(payload) == {"question", "document_text", "document_name"}
        return io.BytesIO(json.dumps({"answer": "UI/CLI test only", "status": "completed"}).encode())
    monkeypatch.setattr(runner, "urlopen", open_fake)
    args = arguments(tmp_path)
    runner.run(args)
    first = json.loads(Path(args.output).read_text(encoding="utf-8"))
    first["cases"][0]["human_outcome"] = "correct"
    Path(args.output).write_text(json.dumps(first), encoding="utf-8")
    with pytest.raises(ValueError, match="덮어쓰기"):
        runner.run(args)
    args.resume = True
    runner.run(args)
    report = json.loads(Path(args.output).read_text(encoding="utf-8"))
    assert report["summary"]["executed"] == 2
    assert report["cases"][0]["human_outcome"] == "correct"
    assert report["cases"][2]["result"] is None
    assert len(requests) == 2
    # Keep a labelled fixture for browser-only UI testing; this isn't a model result.
    assert report["cases"][0]["result"]["answer"] == "UI/CLI test only"


def test_runner_stops_at_first_provider_failure(tmp_path, monkeypatch):
    calls = []
    def open_fake(request, **kwargs):
        if isinstance(request, str):
            return io.BytesIO(b'{}')
        calls.append(request)
        raise HTTPError(request.full_url, 429, "quota", {}, None)
    monkeypatch.setattr(runner, "urlopen", open_fake)
    args = arguments(tmp_path, limit=20)
    runner.run(args)
    report = json.loads(Path(args.output).read_text(encoding="utf-8"))
    assert len(calls) == 1
    assert report["summary"]["api_errors"] == 1
    assert report["summary"]["executed"] == 0
