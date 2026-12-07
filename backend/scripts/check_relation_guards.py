"""Real local NLI regression; never constructs an LLM client or calls Gemini."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import settings
from app.services.nli import NLIService
from app.services.verification_policy import comparison_guard


def main(output):
    if settings.nli_mode != "transformers":
        raise RuntimeError("실제 transformers 모델만 허용합니다.")
    target = Path(output)
    if target.exists():
        raise RuntimeError("기존 결과 덮어쓰기 방지")
    model = NLIService()
    cases = [
        ("hangul-different-events", "한글은 1446년에 반포되었다.", "한글은 1443년에 창제되었다."),
        ("palace-different-events", "경복궁은 1867년에 중건되었다.", "경복궁은 1395년에 창건되었다."),
        ("moon-cheese", "달은 암석으로 이루어져 있다.", "달은 치즈로 만들어졌다."),
    ]
    rows = []
    for identifier, premise, hypothesis in cases:
        raw = model.predict(premise, hypothesis)
        guard = comparison_guard(hypothesis, premise)
        rows.append({"id": identifier, "premise": premise, "hypothesis": hypothesis,
            "raw_prediction": raw, "guard": guard, "policy_label": "neutral" if guard else raw["label"]})
    report = {"mode": settings.nli_mode, "model": settings.nli_model, "cases": rows,
        "scope": "고정 문장쌍 3건의 실제 NLI/가드 동작 확인. Gemini·검색·전체 파이프라인 실행 및 일반 정확도 평가가 아님."}
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in rows:
        print(row["id"], row["raw_prediction"]["label"], "->", row["policy_label"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    main(parser.parse_args().output)
