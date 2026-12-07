"""Narrow subject-bound attribute eligibility, not fact verification.

Only reject comparisons when both subjects and a single claim attribute are
explicitly parsed. Unknown predicates/pronouns are not guessed.
"""
import re

ATTRIBUTES = {
    'classification': ('분류', r'(?<![가-힣A-Za-z])(?:포유류|조류|어류|항성|행성|위성|장비|문서)|분류'),
    'activity_period': ('활동 시간대', r'야행성|주행성|(?:밤|낮|야간|주간)에(?:만)?\s*활동'),
    'price': ('가격', r'가격|금액|비용|요금|\d+\s*원(?:이다|입니다|[.\s]|$)|무료|유료'),
    'capacity': ('용량', r'용량'),
    'contents_now': ('현재 내용물', r'들어\s*있|담겨\s*있|채워져\s*있'),
    'duration': ('전체 기간', r'전체\s*기간|총\s*\d+\s*주|기간은|기간이'),
    'weekly_hours': ('주당 시간', r'매주\s*\d+\s*시간|주당\s*\d+\s*시간'),
    'opening_days': ('운영 요일', r'(?:월|화|수|목|금|토|일)요일.{0,12}(?:운영|개방|휴관|휴무)'),
}
SUBJECT = re.compile(r'(?<![\w])([가-힣A-Za-z0-9_-]+?)(?:의\s+(?:용량|가격|전체\s*기간|기간))?(?:안에는|에는|은|는|이|가)\s+')
CLAUSE = re.compile(r'[.!?。;\n]+|(?:이며|이고|하지만|반면|했으며|되었으며)')
UNKNOWN_SUBJECTS={'이','그','이것','그것','저것','그녀','그들'}
PREDICATE_NOUNS={'야행성','주행성','포유류','조류','어류','항성','행성','위성','장비','문서','가격','용량','기간'}


def attribute_statements(text):
    rows=[];subject=None;start=0
    # Inheritance is allowed across conjunctions, never across sentences.
    boundaries=list(CLAUSE.finditer(text))
    for boundary in [*boundaries,None]:
        end=boundary.start() if boundary else len(text)
        clause=text[start:end]
        mentions=list(SUBJECT.finditer(clause))
        mentions=[m for i,m in enumerate(mentions) if i==0 or m[1] not in PREDICATE_NOUNS]
        predicate=clause
        if mentions:
            # Multiple unresolved subjects in one clause must not be merged.
            subject=mentions[0][1] if len(mentions)==1 else None
            predicate=clause[mentions[0].start()+len(mentions[0][1]):]
            if len(mentions)>1 and re.search(r'(?:안에는|에는)\s*$',mentions[0][0]) and re.search(ATTRIBUTES['contents_now'][1],predicate):
                subject=mentions[0][1]
        if subject and subject not in UNKNOWN_SUBJECTS:
            attrs={key for key,(_,pattern) in ATTRIBUTES.items() if re.search(pattern,predicate)}
            if attrs: rows.append({'subject':subject,'attributes':sorted(attrs),'clause':clause.strip()})
        if boundary:
            if re.match(r'[.!?。;\n]',boundary[0]): subject=None
            start=boundary.end()
    return rows


def attribute_scope_guard(claim,passage):
    from app.services.quantity_binding import compare_quantities
    quantity=compare_quantities(claim,passage)
    if quantity['status']=='owner_mismatch':return '수치 소유 대상 불일치: '+quantity['note']
    left=attribute_statements(claim)
    subjects={r['subject'] for r in left}
    attrs={a for r in left for a in r['attributes']}
    if len(subjects)!=1 or len(attrs)!=1:
        return None
    subject=next(iter(subjects));target=next(iter(attrs))
    right=[r for r in attribute_statements(passage) if r['subject']==subject]
    known={a for r in right for a in r['attributes']}
    if known and target not in known:
        names='·'.join(ATTRIBUTES[a][0] for a in sorted(known))
        return f'속성 직접 근거 없음: {subject}의 주장 속성은 {ATTRIBUTES[target][0]}, 근거에서 확인한 속성은 {names}. 다른 속성의 부정으로 지지·모순을 확정하지 않고 보류합니다.'
    return None
