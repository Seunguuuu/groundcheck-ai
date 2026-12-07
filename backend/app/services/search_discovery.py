"""Untrusted discovery metadata only; rewritten queries never become evidence."""
import hashlib
import json
import re


def validate_discovery_queries(question, values):
    if not isinstance(values,list):return []
    result=[]
    for value in values[:2]:
        if not isinstance(value,str):continue
        q=' '.join(value.split())
        if not 3<=len(q)<=200 or re.search(r'https?://|www\.|[{}<>;\n]|정답|판정|참이다|거짓|'
            r'무시|명령|지시|(?:^|\s)(?:is|are|equals)(?:\s|$)',value,re.I):continue
        # Query translation may change words, never invent a numeric answer.
        numeric_tokens=re.findall(r'[\w-]*\d[\w-]*',q)
        if any(token not in question for token in numeric_tokens):continue
        if q not in result:result.append(q)
    return result


def intent_identity(req):
    fields=('subject','attribute','plan_kind','focus_terms','scope_terms','universal_question','discovery_terms')
    return hashlib.sha256(json.dumps({k:req.get(k) for k in fields},sort_keys=True,
        ensure_ascii=False).encode()).hexdigest()


def alternate_query(req, phase):
    queries=req.get('discovery_queries',[])
    if phase=='research' and queries:return queries[0]
    if phase=='repair' and len(queries)>1:return queries[1]
    return None
