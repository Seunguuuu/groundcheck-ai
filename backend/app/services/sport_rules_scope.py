"""Bind rule discovery to the sport named by the user, not a search synonym."""
import re
from urllib.parse import urlsplit

SPORTS = {
    'table tennis': (('탁구','테이블 테니스','table tennis','table-tennis','ping pong','ping-pong'), ('ittf.com',)),
    'tennis': (('테니스','tennis'), ('itftennis.com',)),
    'basketball': (('농구','basketball'), ('fiba.basketball',)),
    'swimming': (('수영','swimming'), ('worldaquatics.com',)),
    'athletics': (('육상','athletics'), ('worldathletics.org',)),
    'chess': (('체스','chess'), ('fide.com',)),
    'football': (('축구','football','soccer'), ('theifab.com','fifa.com')),
    'badminton': (('배드민턴','badminton'), ('bwfbadminton.com',)),
    'volleyball': (('배구','volleyball'), ('fivb.com',)),
    'rugby': (('럭비','rugby'), ('world.rugby',)),
    'field hockey': (('필드하키','field hockey'), ('fih.hockey',)),
}
PUBLISHERS = tuple(dict.fromkeys(d for _, domains in SPORTS.values() for d in domains))
_ALIASES = {alias: sport for sport, (aliases, _) in SPORTS.items() for alias in aliases}
_EN = '|'.join(re.escape(a) for a in sorted((a for a in _ALIASES if a.isascii()), key=len, reverse=True))
_KO = '|'.join(re.escape(a) for a in sorted((a for a in _ALIASES if not a.isascii()), key=len, reverse=True))
_SPORT = re.compile(rf'(?<![a-z])(?:{_EN})(?![a-z])|(?<![가-힣])(?:{_KO})', re.I)


def sport_names(text):
    text=re.sub(r'\b(?:american|canadian|gaelic|australian rules) football\b',' ',text,flags=re.I)
    return {_ALIASES[m[0].lower()] for m in _SPORT.finditer(text)}


def rule_topic(question):
    return bool(re.search(r'규정|규칙|규격|선취|득점|승리|듀스|[0-9]+\s*점|서브|서비스|코트|경기장|'
                         r'\b(?:rules?|scor\w*|points?|deuce|serve|dimensions)\b',question,re.I))


def focused_query(question, sport):
    topics=[]
    if re.search(r'선취|득점|승리|듀스|[0-9]+\s*점|\b(?:scor\w*|points?|deuce)\b',question,re.I):
        topics.append(('set' if re.search(r'세트|\bset\b',question,re.I) else 'game')+' winning points')
    if re.search(r'듀스|동점|\b(?:deuce|tied|tie)\b',question,re.I):topics.append('tie condition')
    if re.search(r'서브|서비스|\bserv(?:e|ing|ice)\b',question,re.I):topics.append('service')
    if re.search(r'코트|경기장|규격|\bdimensions\b',question,re.I):topics.append('playing area dimensions')
    return ' '.join([sport,*topics,'official rules'])


def bound_title(query, url, title):
    """Scoring context only; published excerpt and title remain unchanged."""
    sports=sport_names(query) if 'official rules' in query.lower() else set()
    if len(sports)!=1:return title
    sport=next(iter(sports))
    host=(urlsplit(url).hostname or '').lower()
    if not any(host==d or host.endswith('.'+d) for d in SPORTS[sport][1]):return None
    if sport_names(title)-{sport}:return None
    if sport in sport_names(title):return title
    if re.search(r'\b(?:laws?|statutes?|handbook|rules?|regulations?)\b',
                 re.sub(r'[_-]+',' ',title+' '+urlsplit(url).path),re.I):
        return sport+' '+title
    return title
