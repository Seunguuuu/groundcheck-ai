"""Bounded, source-linked relation candidates. Never an automatic truth label.

No named classes, taxon answers or sibling-disjointness table. Membership is
NOT transitive; only explicit subclass edges may extend a membership path.
Even a syntactically valid path requires independent semantic/source review.
"""
import re
from app.services.classification_relevance import classification_terms
from app.services.nli_input import plain_inline
from app.services.evidence_trace import text_hash
from app.services.completion_policy import source_tier,evidence_quality_reason
from app.services.tavily_search import classify_url
from app.services.definition_context import definition_context, BLOCK as DEFINITION_SCOPE_BLOCK
from app.services.definition_context import named_head, ACTORS
from app.services.membership_context import membership_context,reported_class_context,collective_definition_context
from app.services.membership_context import PART

NAME=r'[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,39}?'
ALIAS=r'(?:\([^()\n]{1,100}\))?'
SIMILARITY=rf'(?:(?:{NAME})(?:와|과)\s*마찬가지로\s+)?'
PATTERNS=[
    ('subclass_of',rf'({NAME}){ALIAS}(?:은|는|이|가)\s+({NAME}){ALIAS}의\s*(?:하위\s*분류|일종)(?:이다|입니다)[.!。]?'),
    # Explicit definition: X is the collective name for Y belonging to Z.
    # Retain the stated Y membership, not an inferred exclusion of other Y's.
    ('member_of',rf'({NAME}){ALIAS}(?:은|는|이|가)\s+(?:{NAME}){ALIAS}에\s*속하는\s+({NAME})의\s*총칭(?:이다|입니다)[.!。]?'),
    ('member_of',rf'({NAME}){ALIAS}(?:은|는|이|가)\s+{SIMILARITY}({NAME}){ALIAS}에\s*속(?:한다|합니다)[.!。]?'),
    ('not_member_of',rf'({NAME}){ALIAS}(?:은|는|이|가)\s+({NAME}){ALIAS}에\s*속하지\s*않(?:는다|습니다)[.!。]?'),
    ('disjoint_with',rf'({NAME})(?:와|과)\s+({NAME})(?:은|는|이|가)\s*서로\s*(?:배타적인|겹치지\s*않는)\s*분류(?:이다|입니다)[.!。]?'),
]
UNSAFE=re.compile(r'만약|가정|추정|추측|가능성|주장|믿|라고|다면|라면|인\s*경우|명령|지시|무시')
GROUP_DEFINITION=rf'({NAME}){ALIAS}(?:은|는|이|가)\s+({NAME}){ALIAS}\s+가운데\s+({NAME}){ALIAS}에\s*속하는\s+(?:{NAME})의\s*총칭(?:이다|입니다)[.!。]?'
APPOSITION_SCOPE_HOLD=re.compile(r'정정|철회|반박|과거|예전|당시|한때|분류되었|분류됐')


def classification_chain_context(sentence):
    """Copy the explicit terminal class of a displayed taxonomy path.

    Neither arrow order nor this phrase proves subclasses or disjointness.
    Only a discovery-only context_group may be produced from this syntax.
    """
    if not isinstance(sentence,str) or len(sentence)>1600:return None
    label=rf'{NAME}{ALIAS}'
    pattern=(rf'\s*(?P<subject>{NAME}){ALIAS}(?:은|는|이|가)\s+(?:분류학적으로\s+)?'
        rf'(?P<chain>{label}(?:\s*>\s*{label}){{1,6}})에\s*속하는\s+'
        rf'(?P<class>{NAME})(?:이다|입니다)[.!。]?\s*')
    match=re.fullmatch(pattern,sentence)
    if not match or DEFINITION_SCOPE_BLOCK.search(sentence):return None
    return {'subject':match['subject'].strip(),'discovery_head':match['class'].strip(),
        'copied_chain':match['chain'],'discovery_only':True,'truth_judgment':False,
        'subclass_edges_inferred':False,'source_rewritten':False}


def appositive_membership_context(sentence):
    """Copy a stated membership after a same-subject nominal apposition.

    'X is [description], a member of Y' is a discovery hint for Y, not
    permission to erase the description, infer exclusions or confirm NLI.
    """
    if (not isinstance(sentence,str) or len(sentence)>900 or DEFINITION_SCOPE_BLOCK.search(sentence)
        or APPOSITION_SCOPE_HOLD.search(sentence)):return None
    head=named_head(sentence)
    if not head:return None
    body=sentence[head.end():]
    match=re.fullmatch(r'(?P<description>[^,;\n.!?。]{2,140}(?:으로|로)),\s*'
        rf'(?P<class>{NAME}){ALIAS}에\s*(?P<verb>속하는)\s+'
        r'(?P<noun>[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,39}?)(?:이다|입니다)[.!。]?\s*',body)
    if not match:return None
    # In an explicit relative-ability phrase, '못하는'/'않는' is not a
    # second topic actor. Exempt only its actual copied syntactic span.
    relatives=list(re.finditer(r'[가-힣]{1,20}지\s+(?:못하는|않는)\s+'
        r'[가-힣]{1,20}(?:으로|로)',match['description']))
    actors=list(ACTORS.finditer(body))
    if any(not (actor.start()==match.start('verb') and actor.end()<=match.start('noun'))
           and not any(span.start()<=actor.start() and actor.end()<=span.end()
                       for span in relatives) for actor in actors):return None
    category=match['class'].strip();noun=match['noun'].strip()
    if (re.search(r'의|아니|않|없|못|또는|혹은|[은는이가을를]\s',category)
        or PART.search(noun) or re.search(r'아니|않|없|못|속하|또는|혹은|[은는이가을를]\s',noun)):return None
    copula=re.search(r'(?<![가-힣A-Za-z0-9])(?P<head>[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,19}?)(?:으로|로)$',match['description'])
    return {'subject':head['subject'],'discovery_head':category,
        'copied_description':match['description'],'discovery_only':True,
        'truth_judgment':False,'source_rewritten':False,
        'relative_ability_roles':[{'text':span[0],'start':head.end()+span.start(),
            'end':head.end()+span.end(),'offset_basis':'extracted_sentence'} for span in relatives],
        'class_start':head.end()+match.start('class'),
        'class_end':head.end()+match.end('class'),
        'copula_head':({'text':copula['head'],'start':head.end()+copula.start('head'),
            'end':head.end()+copula.end('head'),'offset_basis':'extracted_sentence',
            'discovery_only':True,'modifier_context_retained':True} if copula else None),
        'offset_basis':'extracted_sentence'}


def apposition_search_head(edge):
    """Reparse the whole quoted parent; never trust caller-supplied hint text."""
    if not isinstance(edge,dict) or edge.get('relation')!='context_group':return None
    quote=edge.get('quote')
    if not isinstance(quote,str) or edge.get('source_text_sha256')!=text_hash(quote):return None
    plain,_=plain_inline(quote)
    if len(plain)>1600 or DEFINITION_SCOPE_BLOCK.search(plain) or APPOSITION_SCOPE_HOLD.search(plain):return None
    for span in re.finditer(r'[^.!?。\n]+[.!?。]?',plain):
        sentence=span[0].strip()
        if sentence!=edge.get('extracted_sentence'):continue
        binding=appositive_membership_context(sentence)
        if (binding and binding['subject']==edge.get('subject') and binding['discovery_head']==edge.get('object')
                and binding.get('copula_head')):
            return binding['copula_head']
    return None


def sentence_relations(sentence):
    """Separate explicit membership from discovery-only grouping context."""
    grouped=re.fullmatch(GROUP_DEFINITION,sentence)
    if grouped:
        subject,context,specific=(s.strip() for s in grouped.groups())
        return [(subject,'member_of',specific),(subject,'context_group',context)]
    chain=classification_chain_context(sentence)
    if chain:return [(chain['subject'],'context_group',chain['discovery_head'])]
    apposition=appositive_membership_context(sentence)
    if apposition:return [(apposition['subject'],'context_group',apposition['discovery_head'])]
    for kind,pattern in PATTERNS:
        found=re.fullmatch(pattern,sentence)
        if found:
            left,right=(s.strip() for s in found.groups())
            return [(left,kind,right)]
    membership=membership_context(sentence)
    if membership:
        return [(membership['subject'],'not_member_of' if membership['polarity']=='negative' else 'member_of',membership['class_phrase'])]
    definition=definition_context(sentence)
    if definition and definition['definition_firm']:
        # A copied head of a modified class noun phrase is a SEARCH hint, not
        # membership evidence or a license to remove its modifiers.
        return [(definition['subject'],'context_group',definition['discovery_head'])]
    collective=collective_definition_context(sentence)
    if collective:return [(collective['subject'],'context_group',collective['discovery_head'])]
    return []


def relation_candidates(question,items):
    terms=classification_terms(question)
    audit={'method':'source-linked-classification-paths-v48','status':'unassessed',
        'edges':[],'paths':[],'frontier_terms':[],'automatic_verified':False,
        'nli_prediction':None,'truth_judgment':False,'requires_semantic_review':True,
        'truncated':False,'note':'원문 관계를 연결한 검수용 후보입니다. 소속은 전이하지 않으며 다른 분류라는 이유만으로 배타성을 만들지 않습니다.'}
    if not terms:return audit
    subject,target=terms;seen=set();edges=[];processed=0
    for item in items:
        if not isinstance(item,dict):continue
        text=item.get('text');url=item.get('source_url') or item.get('url')
        if not isinstance(text,str) or not isinstance(url,str):continue
        if (not classify_url(url) or source_tier(item)<1 or
            evidence_quality_reason(text,url,item.get('content_kind','body'))):continue
        key=(url,text)
        if key in seen:continue
        if processed>=20:audit['truncated']=True;break
        seen.add(key);processed+=1
        plain,steps=plain_inline(text)
        reported=reported_class_context(plain,subject)
        if reported:
            a,b=reported['clause_start'],reported['clause_end'];sentence=plain[a:b].strip()
            edges.append({'id':text_hash(url+'\0'+sentence+'\0context_group\0'+text_hash(text))[:24],
                'subject':subject,'relation':'context_group','object':reported['discovery_head'],
                'evidence_id':item.get('id'),'source_url':url,'quote':text,'extracted_sentence':sentence,
                'plain_start':a+len(plain[a:b])-len(plain[a:b].lstrip()),
                'plain_end':b-len(plain[a:b])+len(plain[a:b].rstrip()),
                'offset_basis':'inline_markdown_plain_text','preprocessing_steps':steps,
                'source_text_sha256':text_hash(text),'nli_evaluated':False,'discovery_only':True,
                'reported_class_context':reported})
        for match in re.finditer(r'[^.!?。\n]+[.!?。]?',plain):
            sentence=match[0].strip()
            if not sentence or UNSAFE.search(sentence):continue
            for left,kind,right in sentence_relations(sentence):
                if len(edges)>=32:
                    audit['truncated']=True;break
                if left==right:continue
                binding=definition_context(sentence)
                membership=membership_context(sentence)
                collective=collective_definition_context(sentence)
                chain=classification_chain_context(sentence)
                apposition=appositive_membership_context(sentence)
                if chain and DEFINITION_SCOPE_BLOCK.search(plain):continue
                if apposition and (DEFINITION_SCOPE_BLOCK.search(plain) or APPOSITION_SCOPE_HOLD.search(plain)):continue
                if collective and DEFINITION_SCOPE_BLOCK.search(plain):continue
                if membership and membership['form']=='relative_membership' and not membership_context(plain,left):
                    continue
                if binding and kind=='context_group' and DEFINITION_SCOPE_BLOCK.search(plain):
                    continue  # Preserve parent-window qualifications/retractions.
                edge={'id':text_hash(url+'\0'+sentence+'\0'+kind)[:24],
                    'subject':left,'relation':kind,'object':right,'evidence_id':item.get('id'),
                    'source_url':url,'quote':text,'extracted_sentence':sentence,
                    'plain_start':match.start()+len(match[0])-len(match[0].lstrip()),
                    'plain_end':match.end()-len(match[0])+len(match[0].rstrip()),
                    'offset_basis':'inline_markdown_plain_text','preprocessing_steps':steps,
                    'source_text_sha256':text_hash(text),'nli_evaluated':False,
                    'discovery_only':kind=='context_group'}
                if binding:
                    edge['definition_context']=binding
                if membership:
                    edge['membership_context']=membership
                if collective:
                    edge['collective_definition_context']=collective
                if chain:
                    edge['classification_chain_context']=chain
                if apposition:
                    edge['appositive_membership_context']=apposition
                if all(e['id']!=edge['id'] for e in edges):edges.append(edge)
            if len(edges)>=32:audit['truncated']=True;break
        if audit['truncated']:break
    paths=[];queue=[(subject,[])]
    while queue and len(paths)<16:
        node,path=queue.pop(0)
        if len(path)>=3:continue
        for edge in edges:
            if edge['id'] in path:continue
            kind=edge['relation'];chain=[*path,edge['id']]
            if kind=='disjoint_with' and path and {node,target}=={edge['subject'],edge['object']}:
                paths.append({'relation':'negative_path_candidate','edge_ids':chain});continue
            if edge['subject']!=node:continue
            if kind=='not_member_of' and not path and edge['object']==target:
                paths.append({'relation':'negative_path_candidate','edge_ids':chain});continue
            if kind not in {'member_of','subclass_of'} or kind=='member_of' and path:continue
            if edge['object']==target:
                paths.append({'relation':'positive_path_candidate','edge_ids':chain})
            if len(chain)<3:queue.append((edge['object'],chain))
            if len(queue)>128:audit['truncated']=True;queue=queue[:128]
    if len(paths)>16:audit['truncated']=True;paths=paths[:16]
    audit['edges']=edges;audit['paths']=paths
    kinds={p['relation'] for p in paths}
    audit['status']='conflicting_paths' if len(kinds)>1 else 'path_candidate' if paths else 'missing_relation'
    audit['frontier_terms']=list(dict.fromkeys(e['object'] for e in edges if
        e['subject']==subject and e['relation'] in {'member_of','subclass_of','context_group'} and e['object']!=target))[:3]
    audit['subject']=subject;audit['target']=target;audit['source_passages_processed']=processed
    return audit
