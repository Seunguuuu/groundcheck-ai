"""Frozen, hand-labelled presentation examples. Real NLI only, no Gemini/search/DB."""
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from app.config import settings
from app.services.nli import NLIService

source = Path('/tmp/nli_presentation_cases.json')
raw = source.read_bytes()
cases = json.loads(raw)
assert settings.nli_mode == 'transformers', 'Refuse heuristic evaluation'
model = NLIService()
model.warmup()
rows = []
for case in cases:
    start = time.perf_counter()
    prediction = model.predict(case['premise'], case['hypothesis'])
    rows.append({**case, 'predicted': prediction['label'], 'confidence': prediction['confidence'],
                 'probabilities': prediction['probabilities'], 'device': prediction['device'],
                 'seconds': time.perf_counter() - start})
labels = ('supported', 'refuted', 'neutral')
confusion = {a: {b: sum(r['label'] == a and r['predicted'] == b for r in rows) for b in labels} for a in labels}
f1 = {}
for label in labels:
    tp = confusion[label][label]
    fp = sum(confusion[a][label] for a in labels if a != label)
    fn = sum(confusion[label][b] for b in labels if b != label)
    f1[label] = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0
report = {'scope': '출처 요약 기반 수작업 예시 12개. NLI 관계 판정만 실행. 일반 정확도 및 전체 시스템 성공률이 아님.',
          'created_at': datetime.now(timezone.utc).isoformat(), 'dataset_sha256': hashlib.sha256(raw).hexdigest(),
          'model': settings.nli_model, 'mode': settings.nli_mode, 'count': len(rows),
          'correct': sum(r['label'] == r['predicted'] for r in rows), 'macro_f1': sum(f1.values()) / 3,
          'f1': f1, 'confusion': confusion, 'mean_seconds': sum(r['seconds'] for r in rows)/len(rows), 'cases': rows}
Path('/tmp/nli-presentation-results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({k: v for k, v in report.items() if k != 'cases'}, ensure_ascii=False))
for row in rows:
    print(row['id'], row['label'], row['predicted'], round(row['confidence'], 4))
