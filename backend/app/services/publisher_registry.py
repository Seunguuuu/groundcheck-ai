"""Publisher routing only: no factual answers or truth labels.

Research domains checked against NST's official institutional directory:
https://www.nst.re.kr/www/contents.do?key=20 (2026-11-07).
KASI: https://www.kasi.re.kr/recruit/post/recruitNotice?clsf_cd=INM-020-040
Do not admit all re.kr: KRNIC permits individuals to register that suffix.
"""
import re
from urllib.parse import urlsplit


def registered_news_article(url):
    """Bounded publisher type, never factual reliability or editorial approval.

    Primary pages checked 2026-11-07: https://www.khan.co.kr/ and its public
    /article/ service. Subdomains, comments, user pages and lookalikes excluded.
    """
    try:
        parsed=urlsplit(url)
        return bool(parsed.scheme=='https' and parsed.hostname in {'khan.co.kr','www.khan.co.kr'}
            and not parsed.username and not parsed.password and parsed.port in {None,443}
            and re.fullmatch(r'/article/\d{12,18}/?',parsed.path))
    except (ValueError,TypeError):return False

RESEARCH_PUBLISHERS = {
    'kasi.re.kr': '한국천문연구원',
    'nst.re.kr': '국가과학기술연구회',
    'kist.re.kr': '한국과학기술연구원',
    'nigt.re.kr': '국가녹색기술연구소',
    'kbsi.re.kr': '한국기초과학지원연구원',
    'kribb.re.kr': '한국생명공학연구원',
    'kisti.re.kr': '한국과학기술정보연구원',
    'kiom.re.kr': '한국한의학연구원',
    'kitech.re.kr': '한국생산기술연구원',
    'etri.re.kr': '한국전자통신연구원',
    'kict.re.kr': '한국건설기술연구원',
    'krri.re.kr': '한국철도기술연구원',
}


def balanced_policy():
    from app.config import settings
    # Unknown configuration fails closed, rather than silently relaxing policy.
    return settings.source_policy_mode == 'balanced'


def policy_summary():
    return {'version': 'publisher-balanced-v56',
        'mode': 'balanced' if balanced_policy() else 'strict',
        'single_web_allowed': balanced_policy(),
        'single_web_requires_review': True,
        'publisher_classification_is_truth': False,
        'note': '기관 도메인은 출처 유형의 휴리스틱입니다. 관련성·원문 품질·NLI 판정은 별도이며 일반 웹은 검수가 필요합니다.'}
