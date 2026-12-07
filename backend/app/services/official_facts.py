"""Narrow first-party evidence lookups and location-scope checks."""
import re
from html import unescape
from urllib.parse import quote, urlencode

LAW = re.compile(r'(?<![가-힣])([가-힣]{1,40}(?:법|법률|시행령|시행규칙))[」』】>\s]*제\s*(\d{1,4})\s*조(?:\s*의\s*(\d{1,2}))?')
LOCATION = re.compile(r'^([가-힣A-Za-z\d ·]{2,60}?)(?:은|는|이|가)\s+(?:현재\s+)?([가-힣]{2,18})에\s+(?:위치(?:한\s+학교(?:이다|입니다|인가요)|해\s*있(?:다|습니다|나요)|한다|합니다|하나요)|있(?:다|습니다|나요))[.。?？! ]*$')


def location_spec(question):
    match = LOCATION.fullmatch(question.strip())
    return match.groups() if match else None


def location_passage(spec, text):
    subject, place = spec
    if re.search(r'과거|당시|이전\s|캠퍼스|분교|본교|재단|역사|(?:18|19|20)\d{2}년', text):
        return None
    province = r'서울(?:특별시|시)?|부산(?:광역시|시)?|대구(?:광역시|시)?|인천(?:광역시|시)?|광주(?:광역시|시)?|대전(?:광역시|시)?|울산(?:광역시|시)?|세종(?:특별자치시|시)?|경기도\s+[가-힣]{1,8}시'
    entity = re.escape(subject)
    clean = ' '.join(text.split()).strip(' .。')
    found = re.fullmatch(r'(?:주소\s*:\s*)?(?:우편번호\s*\d{5}\s*)?('+province+r')\s+[가-힣\d ()-]+\s+'+entity, clean)
    if not found:
        found = re.fullmatch(entity+r'(?:\([^)]{1,90}\))?[은는이가]\s+(?:대한민국\s+)?('+province+r')(?:에|\s+[가-힣\d ]+에)\s+위치(?:한\s+[가-힣\d ]+|해\s*있다|한다|합니다)', clean)
    if not found:
        return None
    def city(value):
        return re.sub(r'(?:특별자치시|특별시|광역시|시)$', '', value.split()[-1])
    # Different names alone are not enough: only compare comparable recognized
    # city-level values and still require agreement from the NLI model.
    if not re.fullmatch(r'(?:'+province+r'|[가-힣]{1,8}시)', place):
        return None
    return 'supported' if city(found[1]) == city(place) else 'refuted'


def parse_article(html, name, article):
    title = re.search(r'<span\s+class="ble"[^>]*>\s*([^<]+)</span>', html)
    if not title or unescape(title[1]).strip() != name:
        return None
    group = re.search(r'<div\s+class="lawcon"[^>]*>(.*?)</div>', html, re.S)
    if not group:
        return None
    paragraphs = [' '.join(unescape(re.sub(r'<[^>]+>', '', p)).split())
                  for p in re.findall(r'<p\b[^>]*>(.*?)</p>', group[1], re.S)]
    paragraphs = [p for p in paragraphs if p]
    if not paragraphs or not re.match(re.escape(article)+r'(?:\(|\s|$)', paragraphs[0]):
        return None
    text = '\n'.join(paragraphs)
    return f'{name} {text}' if len(text) <= 4500 else None


def official_article(question, fetch):
    match = LAW.search(question)
    if not match:
        return None
    name, number, suffix = match.groups()
    article = f'제{int(number)}조' + (f'의{int(suffix)}' if suffix else '')
    link = 'https://www.law.go.kr/' + quote(f'법령/{name}/{article}')
    endpoint = 'https://www.law.go.kr/LSW/lsLinkProc.do?' + urlencode(
        {'lsNm': name, 'joNo': f'{int(number):04d}{int(suffix or 0):02d}', 'mode': '10'})
    result = {'law': name, 'article': article, 'url': link, 'status': 'not_confirmed'}
    try:
        text = parse_article(fetch(endpoint, timeout=7).decode('utf-8'), name, article)
        if text:
            result.update(status='exact_article_found', text=text)
    except Exception as exc:
        result.update(status='lookup_failed', error_type=type(exc).__name__)
    return result
