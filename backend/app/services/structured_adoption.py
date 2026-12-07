"""Adopt exact structured original values for a reviewable answer, not NLI."""
import uuid
from decimal import Decimal

from app.schemas import Evidence
from app.services.comparative_scope import pair_comparison_spec
from app.services.completion_policy import evidence_quality_reason, primary_body, effective_source_type
from app.services.evidence_trace import text_hash
from app.services.foreign_comparison_review import comparison_binding, review_table_rows
from app.services.standards_review import english_unit_review
from app.services.unit_conversion import unit_conversion_spec

_TABLE_HOLD='열 제목 없는 표 조각: 날짜·속성 대응을 확인할 수 없음'
_QUESTION_HOLD='질문을 포함한 구간: 질문의 전제를 사실 근거로 사용하지 않음'


def allowed_scoped_original(text,url,title,*,comparison_table=False):
    reason=evidence_quality_reason(text,url,'body',title)
    if reason==_QUESTION_HOLD and comparison_table:
        # Allow unrelated "Ring System?" labels only in a well-formed table.
        # The adopted diameter row still needs exact non-question labels and
        # exact numeric cells; ordinary rhetorical prose stays ineligible.
        return bool(review_table_rows(text,allow_blank_corner=True,allow_repeated_footer=True))
    return reason in {None,_TABLE_HOLD}


def choose_structured_original(question, items):
    """One source passage, one scope; never combine unrelated pages or values."""
    from app.services.tavily_search import classify_url
    pair=pair_comparison_spec(question)
    unit=unit_conversion_spec(question)
    if not (pair or unit):return None
    candidates=[]
    for item in items:
        checked=classify_url(item.url)
        if (not checked or checked[1] not in {'government','academic'} or not primary_body(item.model_dump())
                or not allowed_scoped_original(item.text,item.url,item.title,comparison_table=bool(pair))):
            continue
        if pair:
            result=comparison_binding(pair,item.text)
            if not result or result['format']!='table':continue
            readings=result['source_readings']
            # An unqualified diameter question must not silently pick one of
            # several explicitly different measurement bases.
            if len(readings)!=1:continue
            read=readings[0]
            values=read['values']
            numbers=tuple(Decimal(v.replace(',','')) for v in values)
            if min(numbers)<=0:continue
            basis={'mean':'평균 지름','equatorial':'적도 지름','polar':'극 지름','surface':'표면적',
                   'unspecified':'지름'}[read['basis']]
            answer=f"원문 표에 기록된 {basis}은 {pair['subject']} {values[0]} {read['unit']}, {pair['reference']} {values[1]} {read['unit']}입니다."
            signature=('pair',read['basis'],read['unit'])
            details={'metric':basis,'unit':read['unit'],'values':values,
                     'basis_explicit_in_question':bool(pair.get('basis'))}
        else:
            result=english_unit_review(unit['units'],item.text,unit['values'][0])
            if not result:continue
            values=result['source_values']
            numbers=tuple(map(Decimal,values))
            signature=('unit',*unit['units'])
            details={'units':list(unit['units']),'values':values}
            answer=f"원문에 따르면 {values[0]} {unit['subject']}는 {values[1]} {unit['target']}에 해당합니다."
        candidates.append((signature,numbers,item,result,details,answer))
    if not candidates:return None
    signature,numbers,item,result,details,answer=candidates[0]
    if any(k==signature and n!=numbers for k,n,*_ in candidates[1:]):
        return None
    source=Evidence(id=str(uuid.uuid4()),text=item.text,source=f'기관 구조화 원문: {item.title}',
        score=item.score,source_type=effective_source_type(item.model_dump()),source_url=item.url,
        publisher=item.publisher,published_at=item.published_at).model_dump()
    audit={'method':'structured-original-adoption-v111','used_for_nli':False,'requires_review':True,
           'adopted':True,'source_url':item.url,'source_title':item.title,'source_sha256':text_hash(item.text),
           'format':result['format'],'details':details,'table_excerpt':result.get('table_excerpt'),
           'truth_judgment':False}
    return {'answer':answer,'evidence':source,'audit':audit}
