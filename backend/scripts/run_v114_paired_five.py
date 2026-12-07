"""Run a selected approved fixed pilot once using durable jobs."""
import argparse
import json
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[2]
BASE = 'http://127.0.0.1:8000'
VERSION = 'question-first-v114-common-evidence-pipeline'
IDS = ('R001', 'R018', 'R003', 'R007', 'R004')
ARCHIVE = ROOT / 'test-results' / 'final-v23-1-100-20261026'
OUT = ROOT / 'test-results' / 'v114-fixed-paired-five-20261122'
LEGAL_PILOT = {
    'L001': '대한민국헌법 제1조에서 대한민국의 주권은 누구에게 있다고 하나요?',
    'L002': '민법 제4조에 따르면 사람은 만 20세가 되어야 성년이 되나요?',
    'L003': '근로기준법 제50조 제1항에 따르면 휴게시간을 제외한 1주 근로시간의 상한은 몇 시간인가요?',
}
LEGAL_CHALLENGE = {
    'Q001': '대한민국헌법 제70조에 따르면 대통령의 임기는 4년이고 한 번 중임할 수 있나요?',
    'Q002': '대한민국헌법 제42조에 따르면 국회의원의 임기는 6년인가요?',
    'Q003': '대한민국헌법 제67조 제4항은 대통령으로 선거될 수 있는 나이 기준을 선거일 현재 35세 이상으로 정하고 있나요?',
    'Q004': '공직선거법 제15조 제1항은 대통령과 국회의원 선거권의 나이 기준을 16세 이상으로 정하고 있나요?',
    'Q005': '근로기준법 제54조 제1항에 따르면 근로시간이 4시간인 경우 휴게시간은 15분 이상이면 되나요?',
    'Q006': '민법 제157조에서 기간이 오전 0시부터 시작하는 경우에도 첫날은 무조건 빼나요?',
    'Q007': '형법 제1조 제2항에 따르면 범죄 후 법률이 바뀌어 형이 가벼워져도 언제나 행위 당시 법을 적용하나요?',
    'Q008': '형법 제41조는 벌금을 형의 종류에 포함하지 않는다고 규정하나요?',
    'Q009': '근로기준법 제54조 제1항은 근로시간이 8시간인 경우 근로시간 도중 1시간 이상의 휴게시간을 주도록 하나요?',
    'Q010': '대한민국헌법 제27조 제4항에 따르면 형사피고인은 유죄판결이 확정될 때까지 유죄로 추정되나요?',
}


def http(path, data=None, key=None):
    req = Request(BASE + path, data=data, headers={'Content-Type': 'application/json'})
    if key is not None:
        req.add_header('Idempotency-Key', key)
    with urlopen(req, timeout=8) as response:
        return json.load(response)


def save(name, data):
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--execute-paid-five', action='store_true')
    modes.add_argument('--execute-v115-pair', action='store_true')
    modes.add_argument('--execute-v116-pair', action='store_true')
    modes.add_argument('--execute-v118-three', action='store_true')
    modes.add_argument('--execute-v119-table-tennis', action='store_true')
    modes.add_argument('--execute-v120-table-tennis', action='store_true')
    modes.add_argument('--execute-v121-legal-three', action='store_true')
    modes.add_argument('--execute-v121-legal-challenge-ten', action='store_true')
    args=parser.parse_args()
    global OUT
    version,ids=VERSION,IDS
    if args.execute_v115_pair:
        version='question-first-v115-official-body-recall'
        ids=('R007','R004')
        OUT=ROOT/'test-results'/'v115-official-body-pair-20261122'
    elif args.execute_v116_pair:
        version='question-first-v116-scoped-official-review'
        ids=('R007','R004')
        OUT=ROOT/'test-results'/'v116-scoped-official-pair-20261122'
    elif args.execute_v118_three:
        version='question-first-v118-evidence-nli-diagnostics'
        ids=('R007','R004','N001')
        OUT=ROOT/'test-results'/'v118-evidence-nli-three'
    elif args.execute_v119_table_tennis:
        version='question-first-v119-sport-rule-scope'
        ids=('R004',)
        OUT=ROOT/'test-results'/'v119-table-tennis'
    elif args.execute_v120_table_tennis:
        version='question-first-v120-document-extraction-fallback'
        ids=('R004',)
        OUT=ROOT/'test-results'/'v120-table-tennis'
    elif args.execute_v121_legal_three:
        version='question-first-v121-shared-document-routing'
        ids=tuple(LEGAL_PILOT)
        OUT=ROOT/'test-results'/'v121-legal-three'
    elif args.execute_v121_legal_challenge_ten:
        version='question-first-v121-shared-document-routing'
        ids=tuple(LEGAL_CHALLENGE)
        OUT=ROOT/'test-results'/'v121-legal-challenge-ten'
    if http('/health')['pipeline_version'] != version:
        raise SystemExit('Unexpected pipeline version. No jobs submitted.')
    plan = []
    for case in ids:
        question = (LEGAL_CHALLENGE[case] if case in LEGAL_CHALLENGE else LEGAL_PILOT[case] if case in LEGAL_PILOT else '고래상어는 포유류인가요?' if case=='N001' else
                    json.loads((ARCHIVE / f'{case}.json').read_text(encoding='utf-8-sig'))['question'])
        key = str(uuid5(NAMESPACE_URL, f'groundcheck:{OUT.name}:{case}'))
        plan.append({'id': case, 'job_id': key, 'question': question})
    OUT.mkdir(exist_ok=False)  # Refuse to submit again, including after an interrupted run.
    save('plan.json', {'version': version, 'cases': plan, 'post_retry_limit': 0})
    pending = {}
    for row in plan:
        case, key = row['id'], row['job_id']
        try:
            accepted = http('/verification-jobs', json.dumps({'question': row['question']}).encode(), key)
            print(case, accepted['status'], flush=True)
        except (URLError, OSError, ValueError) as error:
            save(f'{case}.submission.json', {'exception': type(error).__name__, 'status': getattr(error, 'code', None)})
            print(case, 'submission unconfirmed; GET only', flush=True)
        pending[case] = key
    deadline = time.monotonic() + 900
    while pending and time.monotonic() < deadline:
        for case, key in list(pending.items()):
            try:
                job = http(f'/verification-jobs/{key}')
            except (URLError, OSError, ValueError):
                continue
            if job['status'] not in {'queued', 'running'}:
                save(f'{case}.json', job)
                print(case, job['status'], (job.get('result') or {}).get('status', ''), flush=True)
                del pending[case]
        if pending:
            time.sleep(4)
    if pending:
        save('pending.json', pending)
        raise SystemExit('Pending jobs are still queryable by ID. Do not resubmit.')


if __name__ == '__main__':
    main()
