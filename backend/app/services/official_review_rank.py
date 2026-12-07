"""Rank original review passages; no translated or inferred factual verdict."""
import re

from app.services.retrieval import relevance_score


def _terms(text):
    terms=set()
    for word in re.findall(r'[a-z]{3,}',text.lower()):
        if word in {'the','and','for','with','when','first','official','rule','rules','regulation','regulations',
                    'year','date','timeline','time','win','won','game','play','how','score','points','point'}:
            continue
        word=re.sub(r'(?:ing|ed|s)$','',word) if len(word)>5 else word
        terms.add(word.rstrip('e'))
    return {term for term in terms if len(term)>=3}


def review_rank(query,title,text):
    """None means do not display. Generic snippets need .08; directly scoped
    value-bearing sentences can use .04 because the publisher title anchors scope.
    This is strictly for review, not a relaxation of source or NLI policy.
    """
    clean=text.strip()
    if not re.search(r'[.!。][\s\)\]"\'’”]*$',clean) or len(re.findall(r'[A-Za-z가-힣]+',clean))<7:
        return None
    relevance=relevance_score(query,clean)
    terms=_terms(query); scope=_terms(title+' '+clean)
    if re.search(r'\b(?:year|date|timeline)\b',query,re.I):
        direct=any(re.search(r'\b(?:1[0-9]{3}|20[0-9]{2})\b',sentence) and
            (terms & _terms(sentence)) for sentence in re.split(r'(?<=[.!?])\s+',clean))
        if not direct or not terms or len(terms & scope)<min(2,len(terms)):
            return None
    elif re.search(r'\b(?:score|scoring|points?)\b',query,re.I) and 'official rules' in query.lower():
        direct=any(re.search(r'\b(?:win\w*|won|end\w*|lead\w*|scor\w*)\b',sentence,re.I) and
            re.search(r'\b(?:\d{1,3}|one|two|three|ten|eleven|twenty(?:[- ]one)?)\s+points?\b',sentence,re.I)
            for sentence in re.split(r'(?<=[.!?])\s+',clean))
        if not direct or not terms or len(terms & scope)<min(2,len(terms)):
            return None
    else:
        return relevance if relevance>=.08 else None
    conditional=.25 if 'tie condition' in query.lower() and re.search(
        r'\b(?:unless|except|provided|in case of|both (?:players|teams|pairs)|tie[d -]?break)\b',clean,re.I) else 0
    return 1+relevance+conditional if relevance>=.04 else None
