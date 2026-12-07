"""Opt-in sequential real-system runner. No automatic retries or automatic grading."""
import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.evaluation import summarize


def run(args):
    source = Path(args.cases)
    raw = source.read_bytes()
    cases = json.loads(raw)
    # Validate before spending quota.
    summarize(cases)
    if args.limit < 1 or args.limit > 30:
        raise ValueError("limit must be between 1 and 30")
    if not args.allow_api:
        raise ValueError("실제 API 비용·할당량 사용 동의가 필요합니다: --allow-api")
    if urlsplit(args.url).hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("로컬 백엔드만 허용합니다.")
    target = Path(args.output)
    if target.exists() and not args.resume:
        raise ValueError("기존 결과 덮어쓰기 방지: 새 output 경로를 사용하세요.")
    if args.resume and not target.exists():
        raise ValueError("재개할 결과 파일을 찾을 수 없습니다.")
    target.parent.mkdir(parents=True, exist_ok=True)
    report = {"created_at": datetime.now(timezone.utc).isoformat(),
        "dataset_sha256": hashlib.sha256(raw).hexdigest(), "mode": "full_pipeline",
        "note": f"오류 주입/오류 전제 {sum(c['kind'] == 'error' for c in cases)}건 + 정상 대조 {sum(c['kind'] == 'control' for c in cases)}건 + 근거 부족 {sum(c['kind'] == 'insufficient' for c in cases)}건. 문서가 없는 사례는 질문만 전달. LLM 자연 발생 오류와 구분. 정답은 모델에 전달하지 않음.",
        "environment": {}, "cases": [{**c, "result": None, "error": None, "human_initial_outcome": None, "human_outcome": None, "human_note": ""} for c in cases]}
    def save():
        report["summary"] = summarize(report["cases"])
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    with urlopen(args.url.rstrip("/") + "/health", timeout=15) as response:
        environment = json.load(response)
    if args.resume:
        previous = json.loads(target.read_text(encoding="utf-8"))
        if previous.get("dataset_sha256") != report["dataset_sha256"]:
            raise ValueError("데이터셋이 달라 동일 실험으로 재개할 수 없습니다.")
        if len(previous.get("cases", [])) != len(cases) or any(
            any(old.get(key) != new.get(key) for key in ("id", "kind", "document", "question", "expected", "reference_url"))
            for old, new in zip(previous["cases"], cases)):
            raise ValueError("저장된 사례와 원본 데이터가 일치하지 않습니다.")
        if any(previous["environment"].get(k) != environment.get(k) for k in ("llm_mode", "nli_mode", "nli_model", "external_sources", "pipeline_version", "web_search")):
            raise ValueError("모델/출처 설정이 변경되었습니다. 별도 실험 파일로 실행하세요.")
        summarize(previous["cases"])
        report = previous
    report["environment"] = environment
    save()
    pending = [row for row in report["cases"] if row.get("result") is None and not row.get("error")]
    for row in pending[:args.limit]:
        started = time.perf_counter()
        try:
            payload = {"question": row["question"]}
            if row.get("document"):
                payload.update(document_text=row["document"], document_name=f"[평가] {row['id']}")
            request = Request(args.url.rstrip("/") + "/verify", headers={"Content-Type": "application/json"},
                data=json.dumps(payload).encode())
            with urlopen(request, timeout=240) as response:
                row["result"] = json.load(response)
        except HTTPError as error:
            row["error"] = f"HTTP {error.code}"  # Never dump provider secrets in batch output.
        except Exception as error:
            row["error"] = error.__class__.__name__
        row["seconds"] = round(time.perf_counter() - started, 3)
        save()  # Preserve completed cases on interruption.
        print(row["id"], "error" if row["error"] else "executed; needs human grading", flush=True)
        if row["error"]:
            break  # Quota/provider failure: no blind retries or further spending.


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", default=str(Path(__file__).resolve().parents[2] / "examples/regression-30.json"))
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--output", required=True)
    parser.add_argument("--limit", type=int, default=2)
    parser.add_argument("--allow-api", action="store_true")
    parser.add_argument("--resume", action="store_true", help="동일 데이터·모델 설정으로 미실행 건만 이어서 실행 (실패 건 재시도 없음)")
    run(parser.parse_args())
