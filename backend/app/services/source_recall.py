"""Recover bounded original passages for human review, never automatic proof."""
import re

from app.services.completion_policy import evidence_quality_reason, primary_body
from app.services.reference_sources import needs_language_review, subject_aliases
from app.services.retrieval import split_passages


def capital_discovery(question, requirement, phase):
    if requirement.get('attribute')!='capital' and not (requirement.get('attribute') in {'planned_fact','general'}
            and re.search(r'의\s*수도(?:는|가|인|이다|입니까)',question)):
        return None
    subject=requirement.get('subject','')
    if not re.fullmatch(r'[가-힣A-Za-z -]{2,60}',subject):
        return None
    aliases=subject_aliases(subject)
    english=next((s for s in aliases if re.fullmatch(r'[A-Za-z][A-Za-z -]+',s)),None)
    query=f'national capital of {english}' if english else f'{subject} 국가 수도'
    if phase!='initial': query+=' 공식 원문'
    return {'query':query,'axis':'capital','phase':phase,'strategy':'neutral-capital-source-recall-v93',
            'truth_judgment':False,'additional_search_requests':0}


def _season_cause(text):
    # Detect direct explanations, not headings, rhetorical prompts, or a
    # passing mention of seasons alongside a different topic.
    axis=(r'(?:tilt(?:ed|ing)?\s+(?:of\s+(?:the\s+)?(?:earth(?:[’\']s)?\s+)?(?:axis)?|axis)'
          r'|axial\s+tilt|earth[’\']s\s+(?:\d{1,3}(?:\.\d+)?[ -]degrees?\s+)?tilt)')
    causes=(
        rf'\bseasons\s+(?:are\s+caused\s+by|are\s+(?:due\s+to|the\s+result\s+of)|occur\s+because\s+of)\s+[^.!?]{{0,30}}\b{axis}',
        rf'\b{axis}[^.!?,]{{0,30}}\s+(?:causes|creates|produces|is\s+(?:the|a)\s+(?:main\s+)?reason\s+for)\s+[^.!?]{{0,24}}\bseasons\b',
        r'\bseasons\s+(?:occur|happen|change)\s+because\s+[^.!?]{0,60}\b(?:axis\s+is\s+tilted|earth\s+is\s+tilted)\b',
    )
    directions={}
    for clause in re.split(r'(?<=[.!?;])\s+|\b(?:whereas|while|during|in)\s+(?=(?:the\s+)?(?:winter|summer)\b)',text,flags=re.I):
        for match in re.finditer(
                r'\b(winter|summer)\b[^.!?;]{0,100}?\b(?:tilt(?:s|ed|ing)?\s+(?:is\s+)?|(?:is|are)\s+tilted\s+)(away|toward[s]?)\b',clause,re.I):
            # Only compare like-picked hemispheres (or both unqualified).
            hemispheres=set(re.findall(r'\b(?:north(?:ern)?|south(?:ern)?)\b',clause.lower()))
            if len(hemispheres)>1:continue
            hemisphere=next(iter(hemispheres),'').removesuffix('ern')
            directions.setdefault((hemisphere,match[1].lower()),set()).add(match[2].lower().rstrip('s'))
    for hemisphere, season in directions:
        if season=='winter' and directions[(hemisphere,season)] & directions.get((hemisphere,'summer'),set()):
            return False
    return any(re.search(pattern,text,re.I) for pattern in causes)


def foreign_official_candidates(question, requirement, items):
    """Return copied, explicit source passages for human review only."""
    from app.services.comparative_scope import pair_comparison_spec
    from app.services.foreign_comparison_review import comparison_binding, MAX_REVIEW_TABLE
    from app.services.standards_review import english_unit_review
    from app.services.unit_conversion import unit_conversion_spec
    spec=pair_comparison_spec(question)
    conversion=unit_conversion_spec(question)
    if spec or conversion:
        spec=spec or conversion
        if requirement.get('subject')!=spec['subject']:
            return []
        comparison_rows={}
        for item in items:
            if not primary_body(item.model_dump()):
                continue
            for text in split_passages(item.text,chunk_size=max(1200,len(item.text))):
                if (not 14<=len(text)<=MAX_REVIEW_TABLE or not (conversion or needs_language_review(question,text))
                       or evidence_quality_reason(text,item.url,item.content_kind,item.title)):
                    continue
                bound=(english_unit_review(conversion['units'],text,conversion['values'][0]) if conversion
                       else comparison_binding(spec,text))
                if not bound:
                    continue
                matched=bound['status'] in {'comparable_basis_and_unit','unit_pair_and_base_quantity'}
                excerpt=bound.get('table_excerpt')
                scope={k:v for k,v in bound.items() if k!='table_excerpt'}
                rank=(matched,scope.get('subject_count',0))
                if item.url not in comparison_rows or rank>comparison_rows[item.url][0]:
                    comparison_rows[item.url]=(rank,{'url':item.url,'title':item.title,'text':None if excerpt else text,
                        'status':'needs_language_review','used_for_nli':False,'comparison_scope':scope,
                        **({'table_excerpt':excerpt} if excerpt else {})})
        return [row for _,row in sorted(comparison_rows.values(),key=lambda row:row[0],reverse=True)[:2]]
    capital=capital_discovery(question,requirement,'initial')
    if capital:
        names=[s for s in subject_aliases(requirement.get('subject','')) if re.fullmatch(r'[A-Za-z][A-Za-z -]+',s)]
        if not names:return []
        subject=r'\b(?:'+'|'.join(map(re.escape,names))+r')\b'
        matches=lambda text: re.search(subject,text,re.I) and re.search(
            r'\b(?:national capital|capital city|capital of)\b',text,re.I)
    elif '계절' in question and re.search(r'이유|원인|왜|때문',question):
        matches=_season_cause
    else:return []
    selected={}
    for item in items:
        if not primary_body(item.model_dump()):continue
        # Check whole paragraphs before display; don't drop a nearby conflict
        # just to fit an otherwise plausible sentence into the review window.
        for text in split_passages(item.text,chunk_size=max(1200,len(item.text))):
            text=text.strip()
            if (not 26<=len(text)<=1200 or not needs_language_review(question,text)
                or evidence_quality_reason(text,item.url,item.content_kind,item.title)
                or not matches(text)):
                continue
            selected.setdefault(item.url,{'url':item.url,'title':item.title,'text':text,
                'status':'needs_language_review','used_for_nli':False})
            break
        if len(selected)>=2:break
    return list(selected.values())
