"""A bounded official catalog lookup; publisher URL is routing, not an answer."""
from hashlib import sha256
from html.parser import HTMLParser
import re
from urllib.error import URLError
from urllib.request import Request, HTTPRedirectHandler, build_opener

from app.schemas import ExternalEvidence
from app.services.comparative_scope import pair_comparison_spec
from app.services.foreign_comparison_review import MAX_REVIEW_TABLE
from app.services.structured_adoption import choose_structured_original
from app.services.web_corroboration import stable_public_question

PLANETARY_CATALOG='https://nssdc.gsfc.nasa.gov/planetary/factsheet/'
# Subject taxonomy is a routing hint, independent of the catalog's readings.
_CATALOG_SUBJECTS=frozenset('수성 금성 지구 달 화성 목성 토성 천왕성 해왕성 명왕성'.split())
_MAX_HTML=256*1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fetch_catalog_html():
    # A constant public HTTPS endpoint only. No user URL, link-following,
    # redirect, query parameter or credentials are ever sent.
    request=Request(PLANETARY_CATALOG,headers={'Accept':'text/html','User-Agent':'GroundCheck-OfficialCatalog/1.0'})
    with build_opener(_NoRedirect()).open(request,timeout=6) as response:
        if response.geturl()!=PLANETARY_CATALOG or response.headers.get_content_type()!='text/html':
            raise ValueError('unexpected_catalog_response')
        data=response.read(_MAX_HTML+1)
        if len(data)>_MAX_HTML:
            raise ValueError('catalog_body_limit')
        return data


class _RectangularTables(HTMLParser):
    """Copy visible cells without joining tables or repairing missing cells."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables=[]
        self.depth=0
        self.bad=False
        self.rows=[]
        self.row=None
        self.cell=None

    def handle_starttag(self,tag,attrs):
        if tag=='table':
            if self.depth:self.bad=True
            else:self.bad=False;self.rows=[];self.row=None;self.cell=None
            self.depth+=1
            return
        if not self.depth:return
        flags=dict(attrs)
        if tag in {'script','style','template','iframe','svg'} or 'hidden' in flags or re.search(
                r'display\s*:\s*none|visibility\s*:\s*hidden',flags.get('style') or '',re.I):
            self.bad=True
        if tag=='tr':
            if self.row is not None or self.cell is not None:self.bad=True
            self.row=[]
        if tag in {'td','th'}:
            if self.row is None or self.cell is not None or any(
                    flags.get(key,'1')!='1' for key in ('rowspan','colspan')):
                self.bad=True
            self.cell=[]
        if tag=='br' and self.cell is not None:self.cell.append(' ')

    def handle_data(self,data):
        if self.depth and self.cell is not None:self.cell.append(data)

    def handle_endtag(self,tag):
        if not self.depth:return
        if tag in {'td','th'} and self.cell is not None and self.row is not None:
            value=' '.join(''.join(self.cell).split())
            if '|' in value or len(value)>400:self.bad=True
            self.row.append(value);self.cell=None
        if tag=='tr' and self.row is not None:
            if self.cell is not None:self.bad=True
            if self.row:self.rows.append(self.row)
            self.row=None
            if len(self.rows)>96:self.bad=True
        if tag=='table':
            self.depth-=1
            if not self.depth and not self.bad and self.row is None and self.cell is None and 2<=len(self.rows)<=96:
                width=len(self.rows[0])
                if 3<=width<=12 and all(len(row)==width for row in self.rows):
                    text='\n'.join('| '+' | '.join(row)+' |' for row in [
                        self.rows[0],['---']*width,*self.rows[1:]])
                    if len(text)<=MAX_REVIEW_TABLE and len(self.tables)<12:self.tables.append(text)


def lookup_planet_catalog(question):
    """Return (adopted original, audit) or leave the existing search budget intact."""
    spec=pair_comparison_spec(question)
    if (not spec or spec['property']!='지름' or spec.get('basis')
        or not stable_public_question(question)
        or not {spec['subject'],spec['reference']}<=_CATALOG_SUBJECTS):
        return None,None
    audit={'method':'official-catalog-v113','url':PLANETARY_CATALOG,
           'direct_requests':1,'used_for_nli':False,'truth_judgment':False}
    try:
        raw=_fetch_catalog_html()
        parser=_RectangularTables()
        parser.feed(raw.decode('utf-8',errors='strict'))
        parser.close()
    except (OSError,URLError,ValueError) as error:
        return None,{**audit,'status':'fetch_failed','error_type':type(error).__name__}
    items=[ExternalEvidence(title='NASA Planetary Fact Sheet – Metric',url=PLANETARY_CATALOG,
        text=text,score=1.,publisher='NASA NSSDCA',source_type='government',
        content_kind='body',requires_language_review=True) for text in parser.tables]
    original=choose_structured_original(question,items)
    audit.update(status='adopted' if original else 'no_exact_table',
        source_html_sha256=sha256(raw).hexdigest(),table_count=len(items),
        evidence_format='original visible cells serialized as a Markdown table',
        general_search_needed=not bool(original))
    if original:
        original['audit']['catalog_lookup']=audit
    return original,audit
