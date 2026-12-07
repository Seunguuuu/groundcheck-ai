"""Display-only context identity, not semantic equivalence or truth labels.

Never rewrite a source for generation/NLI. Additional clauses, negation and
qualifiers remain novel; same-page identity never excludes a whole page.
"""
import re
import unicodedata
from urllib.parse import urlsplit,urlunsplit
from app.services.nli_input import plain_inline
from app.services.evidence_trace import text_hash


def display_identity(text):
    if re.search(r'[|`]|<[^>]+>|(?m:^\s*(?:[>#]|[-*+]\s))',text):return text
    plain,_=plain_inline(text)
    return re.sub(r'\s+',' ',unicodedata.normalize('NFC',plain)).strip()


def page_identity(url):
    try:
        parts=urlsplit(url)
        if parts.scheme not in {'http','https'} or not parts.netloc:return None
        # Query/path/scheme are retained. Different revisions/languages are NOT
        # merged, nor are unrelated hosts or publisher copies.
        return urlunsplit((parts.scheme,parts.netloc,parts.path,parts.query,''))
    except (ValueError,TypeError,AttributeError):return None


class KnownContexts:
    def __init__(self,rows=()):
        self.pages={}
        valid=[(row[0],row[1]) for row in rows if isinstance(row,(list,tuple)) and len(row)==2
            and isinstance(row[0],str) and isinstance(row[1],str)]
        for url,text in sorted(valid):self.add(url,text)

    def add(self,url,text):
        page=page_identity(url)
        if not page or not isinstance(text,str) or not text.strip():return
        row=(url,text,display_identity(text))
        if row not in self.pages.setdefault(page,[]):self.pages[page].append(row)

    def match(self,url,text):
        page=page_identity(url)
        if not page or not isinstance(text,str) or not text.strip():return None
        canonical=display_identity(text)
        for known_url,known,normalized in self.pages.get(page,[]):
            raw=text in known
            # The *complete* candidate must be present. Never use similarity,
            # shared prefixes or bag-of-words that could drop a new negation.
            if raw or len(canonical)>=8 and canonical in normalized:
                return {'method':'display-context-identity-v76','match_kind':'verbatim_contained' if raw else 'display_contained',
                    'url':url,'known_url':known_url,'candidate_sha256':text_hash(text),
                    'known_sha256':text_hash(known),'source_rewritten':False,'truth_judgment':False}
        return None

    def selection_context(self,urls):
        pages={page_identity(url) for url in urls};kept=[];used=0;omitted=0
        rows=[r for page in sorted(p for p in pages if p) for r in self.pages.get(page,[])]
        for url,text,_ in sorted(rows,key=lambda r:(-len(r[1]),r[0],r[1])):
            if len(text)>1200 or len(kept)>=4 or used+len(text)>3600:
                omitted+=1;continue
            kept.append({'url':url,'text':text});used+=len(text)
        return {'method':'source-novelty-context-v76','items':kept,'omitted':omitted,
            'truth_judgment':False,'already_known_is_verified':False}

    def background_extension(self,question,url,text):
        from app.services.relation_novelty import background_extension
        return background_extension(question,url,text,self.pages.get(page_identity(url),[]))


def safe_selection_context(value):
    if not isinstance(value,dict) or value.get('method')!='source-novelty-context-v76':return []
    items=value.get('items')
    if not isinstance(items,list) or len(items)>4:return []
    if any(not isinstance(r,dict) or not page_identity(r.get('url')) or not isinstance(r.get('text'),str)
        or not 2<=len(r['text'])<=1200 for r in items):return []
    return [{'url':r['url'],'text':r['text']} for r in items] if sum(len(r['text']) for r in items)<=3600 else []
