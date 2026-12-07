"""Bounded direct read of a registered standard publisher. No search/API key."""
from html.parser import HTMLParser
import re
from urllib.request import Request, HTTPRedirectHandler, build_opener
from urllib.error import URLError

from app.services.official_clause import official_window, standard_catalog_entry


_BODY_BYTES=1_500_000
_IGNORED={'head','nav','script','style','footer','noscript','svg'}
_BREAKS={'section','article','main','p','div','br','dl','dt','dd','ul','ol','li','table','tr','td','th'}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


class _PublisherMarkup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.suppressed=[]
        self.parts=[]

    def handle_starttag(self,tag,attrs):
        if tag in _IGNORED:
            self.suppressed.append(tag)
        elif not self.suppressed:
            if re.fullmatch(r'h[1-6]',tag):
                self.parts.append('\n'+'#'*int(tag[1])+' ')
            elif tag in _BREAKS:
                self.parts.append('\n')

    def handle_endtag(self,tag):
        if self.suppressed:
            if tag==self.suppressed[-1]:
                self.suppressed.pop()
        elif re.fullmatch(r'h[1-6]',tag) or tag in _BREAKS:
            self.parts.append('\n')

    def handle_data(self,data):
        if not self.suppressed:
            self.parts.append(re.sub(r'\s+',' ',data))

    def section_text(self):
        return '\n'.join(line.strip() for line in ''.join(self.parts).split('\n') if line.strip())


def _get_registered_html(url):
    request=Request(url,headers={'Accept':'text/html','User-Agent':'GroundCheck-PublisherDocument/1.0'})
    with build_opener(_NoRedirect()).open(request,timeout=5) as response:
        if response.geturl()!=url or response.headers.get_content_type()!='text/html':
            raise ValueError('publisher response type or address mismatch')
        raw=response.read(_BODY_BYTES+1)
        if len(raw)>_BODY_BYTES:raise ValueError('publisher response exceeds the full-page limit')
        return raw.decode(response.headers.get_content_charset() or 'utf-8',errors='strict')


def read_registered_clause(question, query, *, fetch=None):
    """Read the edition's fixed canonical URL only; keep language review separate."""
    from app.services.official_clause import constrained_standard, standard_id
    from app.services.web_corroboration import stable_public_question
    entry=standard_catalog_entry(question)
    if (not entry or not stable_public_question(question) or not constrained_standard(question)
            or standard_id(query)!=standard_id(question)):
        return None,{'status':'not_registered','paid_requests':0}
    audit={'method':'registered-issuer-html-v146','url':entry['url'],'paid_requests':0}
    try:
        html=(fetch or _get_registered_html)(entry['url'])
        parser=_PublisherMarkup();parser.feed(html);parser.close()
        receipt={}
        text=official_window(query,entry['url'],entry['title'],parser.section_text(),
                             question=question,diagnostics=receipt)
    except (URLError,TimeoutError,ValueError,OSError,UnicodeError) as error:
        return None,{**audit,'status':'fetch_error','error_type':type(error).__name__}
    if not text:return None,{**audit,'status':'no_matching_section','clause_scan':receipt}
    return {'url':entry['url'],'title':entry['title'],'text':text,'verified_publisher_clause':True,
            'status':'needs_language_review','used_for_nli':False,
            'original_representation':'publisher_visible_text'}, {**audit,'status':'matched','clause_scan':receipt}
