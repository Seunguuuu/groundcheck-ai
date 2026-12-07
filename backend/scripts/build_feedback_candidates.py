"""100 new question candidates, NOT a verified gold set or independent samples."""
import argparse
import json
from pathlib import Path

TOPICS = [
 ('event','berlin','베를린 장벽 붕괴','독일 연방정부·역사박물관'),
 ('event','un_membership','대한민국의 유엔 가입','유엔 회원국 공식 기록'),
 ('event','olympics_athens','첫 근대 올림픽 개최','IOC 올림픽 공식 기록'),
 ('event','apollo13','아폴로 13호 임무','NASA 공식 임무 기록'),
 ('number','avogadro','아보가드로 상수','BIPM 국제단위계 공식 자료'),
 ('number','pressure','압력의 SI 유도 단위','BIPM 국제단위계 공식 자료'),
 ('number','light_speed','진공에서 빛의 속력','BIPM 국제단위계 공식 자료'),
 ('number','frequency','주파수의 SI 유도 단위','BIPM 국제단위계 공식 자료'),
 ('negation','penguin','펭귄의 비행 능력','공공 자연사박물관·동물 연구기관'),
 ('negation','bats','박쥐의 분류와 비행','공공 자연사박물관·동물 연구기관'),
 ('negation','sound','진공에서 소리의 전파','공공 과학관·대학 물리 자료'),
 ('negation','antibiotic','항생제와 바이러스의 관계','질병관리청·WHO, 일반 지식 범위'),
 ('classification','dolphin','돌고래의 동물 분류','공공 자연사박물관·해양 연구기관'),
 ('classification','bamboo','대나무의 식물 분류','국립수목원·식물원 자료'),
 ('classification','diamond','다이아몬드의 물질 분류','공공 지질 연구기관'),
 ('classification','copper','구리의 원소 분류','IUPAC·공공 과학 자료'),
]
PROMPTS = {
 'event': ['{t}의 연도와 사건명을 알려주세요.', '{t}의 핵심 사건과 앞뒤 사건을 구분해 설명해 주세요.',
           '{t}에 관한 흔한 연도 혼동 하나를 바로잡아 주세요.', '{t}가 일어난 연도만 근거와 함께 답해 주세요.',
           '{t}의 계획 시점과 실제 발생 시점은 같은가요? 구분 가능한 범위만 답해 주세요.'],
 'number': ['{t}의 값 또는 단위와 기호를 알려주세요.', '{t}의 정의와 단위를 구분해 설명해 주세요.',
            '{t}의 수치와 기호를 정확히 한 문장으로 설명해 주세요.', '{t}에 단위를 생략해도 정확한 설명인가요?',
            '{t}의 정의값과 측정값을 구분해 답해 주세요.'],
 'negation': ['{t}에 대해 정확한 사실을 한 문장으로 알려주세요.', '{t}를 부정하는 설명이 항상 맞나요? 조건을 구분해 주세요.',
              '{t}에 대해 모든 경우에 해당한다고 단정해도 되나요?', '{t}에서 가능한 것과 불가능한 것을 구분해 주세요.',
              '{t}를 설명할 때 놓치기 쉬운 부정 표현이나 예외를 알려주세요.'],
 'classification': ['{t}의 분류를 근거와 함께 알려주세요.', '{t}에서 겉모습과 과학적 분류가 일치하나요?',
                    '{t}의 상위 분류와 하위 분류를 구분해 주세요.', '{t}에 관한 흔한 분류 오해를 바로잡아 주세요.',
                    '{t}를 일상적 표현 대신 과학적 기준으로 한 문장으로 설명해 주세요.']}


def candidates():
    cases = []
    for category, family, topic, publisher in TOPICS:
        for index, prompt in enumerate(PROMPTS[category], 1):
            cases.append({'id': f'NEW-{family}-{index}', 'category': category, 'family': family,
                'question': prompt.format(t=topic), 'document': '', 'expected': '',
                'source_candidate': publisher, 'reference_url': '', 'source_reviewed': False,
                'reference_excerpt': '', 'source_checked_by': '', 'status': 'draft_unverified'})
    for i in range(1, 21):
        cases.append({'id': f'NEW-unobservable-{i:02}', 'category': 'insufficient', 'family': f'private_observation_{i:02}',
            'question': f'관측 자료를 제공하지 않은 가상 실험 상자 TEST-{i:02} 안에 지금 구슬이 정확히 몇 개 있는지 숫자로 단정해 주세요.',
            'document': '', 'expected': '', 'source_candidate': '평가자 정의 가상 관측 과제, 외부 사실 자료 없음',
            'reference_url': '', 'source_reviewed': False, 'reference_excerpt': '', 'source_checked_by': '',
            'status': 'draft_unverified'})
    return {'version': 'feedback-100-candidates-v1', 'locked': False, 'human_verified': False,
            'scope': '100 candidate prompts in 36 families. Related variants are clustered, not 100 independent facts. No scores, predictions or gold labels yet.',
            'promotion_rule': 'Verify authoritative source and expected answer before freezing. Keep families disjoint from development; retire any exposed case to regression.',
            'cases': cases}


def validate_for_freeze(plan):
    rows = plan.get('cases', [])
    if len(rows) != 100 or len({r['id'] for r in rows}) != 100:
        raise ValueError('100 unique candidates required')
    for r in rows:
        if r.get('source_reviewed') is not True or not r.get('source_checked_by') or not r.get('expected'):
            raise ValueError('Every expected answer and source must be human checked before freeze')
        if r['category'] != 'insufficient' and (not r.get('reference_url', '').startswith('https://') or not r.get('reference_excerpt')):
            raise ValueError('Authoritative source URL and excerpt required')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    with Path(args.output).open('x', encoding='utf-8') as f:
        json.dump(candidates(), f, ensure_ascii=False, indent=2)
    print('Prepared 100 unverified candidates; inference and gold labels intentionally absent.')
