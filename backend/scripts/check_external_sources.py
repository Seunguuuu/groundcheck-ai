"""Live source connectivity + optional local NLI. Never calls Gemini/OpenAI."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from app.services.reference_sources import NASA_PAGES
from app.services.web_retrieval import (
    search_nasa, search_korean_language, search_europe_pmc, select_external_passage,
)

parser = argparse.ArgumentParser()
parser.add_argument('--nli', action='store_true')
parser.add_argument('--output', default='/tmp/source-expansion-live.json')
args = parser.parse_args()
checks = [(f'nasa-{subject}', search_nasa, f'{subject}은 행성이다.') for subject in NASA_PAGES]
checks += [('korean-language', search_korean_language, '훈민정음은 1443년에 세종이 창제했다.'),
           ('europe-pmc-english', search_europe_pmc, 'Antibiotics treat bacterial infections.'),
           ('europe-pmc-korean', search_europe_pmc, '항생제는 세균 감염을 치료한다.')]

def check(case):
    name, searcher, claim = case
    start = time.perf_counter()
    result = searcher(claim, 1)
    selected = [item for row in result.items if (item := select_external_passage(claim, row)) is not None]
    diagnostic = [item for row in result.items if (item := select_external_passage(claim, row, allow_cross_language=True)) is not None]
    return {'case': name, 'claim': claim, 'seconds': time.perf_counter()-start,
            'error': result.error, 'items': [r.model_dump() for r in result.items],
            'selected': [r.model_dump() for r in selected],
            'diagnostic_selected': [r.model_dump() for r in diagnostic]}

with ThreadPoolExecutor(max_workers=3) as pool:
    records = list(pool.map(check, checks))
if args.nli:
    from app.config import settings
    from app.services.nli import NLIService
    assert settings.nli_mode == 'transformers'
    nli = NLIService()
    nli.warmup()
    for row in records:
        row['nli'] = [nli.predict(item['text'], row['claim']) for item in row['diagnostic_selected']]
report = {'timestamp': datetime.now(timezone.utc).isoformat(),
          'scope': '실제 공개 출처 수집 및 근거 선택 점검. selected는 자동 비교 가능 근거, diagnostic_selected와 nli는 교차 언어 제한을 푼 진단 전용 결과. Gemini/전체 파이프라인/브라우저 E2E 검사가 아님.',
          'count': len(records), 'with_results': sum(bool(r['items']) for r in records),
          'with_selected_passage': sum(bool(r['selected']) for r in records), 'cases': records}
Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
for row in records:
    print(json.dumps({'case': row['case'], 'items': len(row['items']), 'selected': len(row['selected']), 'error': row['error'],
                      'nli': [{'label': p['label'], 'confidence': round(p['confidence'], 4)} for p in row.get('nli', [])]}, ensure_ascii=False))
print(json.dumps({k: v for k, v in report.items() if k != 'cases'}, ensure_ascii=False))
