"""Shared discovery hints. Titles and links never become evidence."""
import re
from urllib.parse import unquote, urljoin, urlsplit


_KINDS={
    'rules': (r'공식 규정|규정|경기 규칙|시행령|법령|조문|\b(?:rules?|statutes?|regulations?|laws?|rulebook)\b',
              r'경기 규칙|규정|시행령|법령|조문|\b(?:rules?|statutes?|regulations?|laws?|rulebook)\b', 'laws statutes rulebook'),
    'standard': (r'표준|명세|사양|\b(?:standard|specification|rfc)\b',r'표준|명세|사양|\b(?:standard|specification|rfc)\b','official specification standard'),
    'data': (r'통계|데이터셋|원자료|\b(?:statistics|dataset|data table)\b',r'통계|데이터셋|원자료|\b(?:statistics|dataset|data table)\b','official dataset data table'),
    'research': (r'논문|연구보고서|\b(?:research paper|journal article|study report)\b',r'논문|연구보고서|\b(?:doi|paper|journal|report)\b','original research paper full text'),
    'report': (r'보고서|\b(?:report|whitepaper)\b',r'보고서|\b(?:report|whitepaper|assessment)\b','original report full text'),
}
_BACKGROUND=r'연혁|역사|교육|연수|워크숍|보도자료|\b(?:history|training|workshop|preparation|course|press release|news)\b'
_INDEX=r'자료실|문서 목록|다운로드 목록|\b(?:document library|document index|downloads|publications catalogue|archive index)\b'


def requested_document(query):
    return next((key for key,(hint,_,_) in _KINDS.items() if re.search(hint,query,re.I)),None)


def discovery_query(query):
    intent=requested_document(query)
    if intent is None:return query
    terms=_KINDS[intent][2].split()
    existing=set(re.findall(r'[a-z]+',query.lower()))
    hint=' '.join(t for t in terms if t not in existing)
    return (query+' '+hint).strip() if hint and len(query)+len(hint)<300 else query


def document_role(query,url,title,is_file=False):
    path=re.sub(r'[_/-]+',' ',unquote(urlsplit(url).path))
    metadata=(title or '')+' '+path
    intent=requested_document(query)
    if intent and not re.search(_BACKGROUND,query,re.I) and re.search(_BACKGROUND,metadata,re.I):
        return 'background'
    if intent and re.search(_INDEX,metadata,re.I):
        return 'index'
    if intent and re.search(_KINDS[intent][1],metadata,re.I):
        return 'matched_file' if is_file else 'matched_document'
    return 'file' if is_file else 'page'


def document_rank(query,role):
    if not requested_document(query):return 0
    return {'matched_file':3,'matched_document':2,'file':1,'page':0,'index':-1,'background':-2}.get(role,0)


def linked_files(parent,raw):
    """Only links already present in a bounded, returned original body."""
    if not isinstance(raw,str):return []
    result=[]
    for match in re.finditer(r'(?<!!)\[([^\]\r\n]{2,150})\]\(([^\s()<>{}]+)\)',raw[:100_000]):
        value=match[2]
        if value.startswith(('#','//')) or re.match(r'(?i)^(?!https:)[a-z][a-z0-9+.-]*:',value):continue
        try:
            target=urljoin(parent,value)
            if urlsplit(target).scheme=='https' and target!=parent:
                result.append((target,match[1]))
                if len(result)>=24:break
        except ValueError:
            continue
    return result


def links_only(text):
    lines=[line.strip() for line in text.splitlines() if line.strip()]
    return bool(lines and all(re.fullmatch(r'(?:[-*+]\s+|\d+\.\s+)?\[[^\]\n]+\]\([^\s()]+\)',line)
                              for line in lines))
