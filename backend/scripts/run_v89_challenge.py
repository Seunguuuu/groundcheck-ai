"""Run the fixed 10-case paid challenge once; resolve acknowledgements via GET only."""
import json
import sys
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE = 'http://127.0.0.1:8000'


def request(route, data=None, key=None):
    headers = {'Content-Type': 'application/json', 'Idempotency-Key': key} if key else {}
    with urlopen(Request(BASE + route, data=data, headers=headers), timeout=10) as response:
        return json.load(response)


def main(plan, out):
    cases = json.loads(plan.read_bytes())
    if len(cases) != 10 or len({c['question'] for c in cases}) != 10:
        raise ValueError('fixed plan requires ten unique questions')
    health = request('/health')
    version = health['pipeline_version']
    if '-v89-' not in version or not health['sql'] or not health['llm_mode'].startswith('gemini:'):
        raise RuntimeError('wrong execution profile')
    rows = [{**c, 'job_id': str(uuid.uuid4())} for c in cases]
    with out.open('x', encoding='utf-8') as fp:
        fp.write(json.dumps({'kind':'plan', 'version':version, 'cases':rows}, ensure_ascii=False)+'\n')
        fp.flush()
        def emit(row):
            fp.write(json.dumps(row, ensure_ascii=False)+'\n')
            fp.flush()
        waiting = {}
        for row in rows:
            key = row['job_id']
            payload = json.dumps({'question':row['question'],'document_name':'v89 오답 전제 10건 평가','document_text':''},ensure_ascii=False).encode()
            try:
                response = request('/verification-jobs', payload, key)
                emit({'kind':'submit','case':row['id'],'status':response.get('status')})
                waiting[key] = row['id']
            except (OSError, HTTPError, URLError, ValueError) as exc:
                status = getattr(exc,'code',None)
                emit({'kind':'submit','case':row['id'],'error':type(exc).__name__,'http':status})
                if status not in (409, 422, 429):
                    waiting[key] = row['id']
        deadline = time.monotonic() + 1200
        while waiting and time.monotonic() < deadline:
            for key,case in list(waiting.items()):
                try:
                    response = request(f'/verification-jobs/{key}')
                except (OSError, HTTPError, URLError, ValueError):
                    continue
                if response.get('job_id') == key and response.get('status') in {'succeeded','failed','interrupted'}:
                    emit({'kind':'result','case':case,'response':response})
                    print(case,response['status'],(response.get('result') or {}).get('completion_kind'),flush=True)
                    del waiting[key]
            if waiting:
                time.sleep(6)
        emit({'kind':'end','pending':waiting})


if __name__ == '__main__':
    main(Path(sys.argv[1]), Path(sys.argv[2]))
