"""Exact owner/attribute/unit checks; never manufacture NLI probabilities."""
from decimal import Decimal
import re
from app.services.nli_input import plain_inline

UNITS={'리터':('volume_ml','1000'),'L':('volume_ml','1000'),'밀리리터':('volume_ml','1'),'mL':('volume_ml','1'),
    '킬로미터':('length_m','1000'),'km':('length_m','1000'),'미터':('length_m','1'),'m':('length_m','1'),
    '센티미터':('length_m','.01'),'cm':('length_m','.01'),'밀리미터':('length_m','.001'),'mm':('length_m','.001'),
    '킬로그램':('mass_g','1000'),'kg':('mass_g','1000'),'그램':('mass_g','1'),'g':('mass_g','1'),
    '원':('money_krw','1'),'개':('count','1'),'명':('people','1'),'시간':('time_min','60'),'분':('time_min','1')}
ATTRS={'용량':'volume_ml','길이':'length_m','높이':'length_m','거리':'length_m','무게':'mass_g',
    '질량':'mass_g','가격':'money_krw','요금':'money_krw','개수':'count','인원':'people','기간':'time_min'}
ENTITY=r'[가-힣A-Za-z][가-힣A-Za-z0-9_-]{0,39}'
VALUE=r'(?:0|[1-9]\d{0,8})(?:\.\d{1,6})?'
PATTERN=re.compile(r'(?P<owner>'+ENTITY+r')의\s*(?P<attribute>'+ '|'.join(ATTRS)+r')'
    r'(?:은|는|이|가)\s*(?:정확히\s*|총\s*)?(?P<value>'+VALUE+r')\s*'
    r'(?P<unit>'+ '|'.join(sorted(map(re.escape,UNITS),key=len,reverse=True))+r')(?:이다|입니다)[.!。]?\s*')
CONTEXT=re.compile(r'만약|조건|경우|가정|추정|추측|가능|예상|주장|전해|알려|약|대략|정도|이상|이하|미만|초과|'
    r'최소|최대|부터|까지|이전|이후|현재|과거|당시|예전|올해|작년|내년|일부|세전|세후|할인|오차|'
    r'아니|않|없|못|철회|잘못|정정|변경|다만|하지만|라고|라는|[?？“”"「」]|\d{3,4}\s*년|[~∼±]|\d\s*[-–]\s*\d')


def bindings(text):
    plain,steps=plain_inline(text);rows=[];offset=0
    for clause in re.split(r'(?<=[.!?。])\s+|[\n;]|되었으며\s*|했으며\s*|이며\s*|이고\s*|[，,]\s*',plain):
        value=clause.strip();start=plain.find(value,offset) if value else -1
        if start<0:continue
        offset=start+len(value);match=PATTERN.fullmatch(value)
        if not match:continue
        dimension,factor=UNITS[match['unit']]
        if ATTRS[match['attribute']]!=dimension:continue
        rows.append({'owner':match['owner'],'attribute':match['attribute'],'raw_value':match['value'],
            'unit':match['unit'],'dimension':dimension,'normalized_value':str(Decimal(match['value'])*Decimal(factor)),
            'text':value,'start':start,'end':start+len(value),'plain_text':plain,
            'offset_basis':'quantity_binding.plain_text','preprocessing_steps':steps})
    return rows


def compare_quantities(claim,source):
    audit={'method':'owner-quantity-comparison-v71','status':'unassessed','requires_review':False,
        'truth_judgment':False,'nli_prediction_rewritten':False,'source_relative_only':True,
        'claim_bindings':[],'source_bindings':[],'note':'동일 대상·속성의 정확한 단위 계산입니다. 출처 진실성·전체 답변 검증이나 NLI 확률이 아닙니다.'}
    c,_=plain_inline(claim);s,_=plain_inline(source)
    if len(c)>500 or len(s)>2400 or CONTEXT.search(c):return audit
    left=bindings(c);right=bindings(s);audit.update(claim_bindings=left,source_bindings=right)
    if len(left)!=1 or left[0]['text']!=c.strip():return audit
    target=left[0]
    owner_attribute=r'(?<![\w가-힣])'+re.escape(target['owner'])+r'의\s*'+re.escape(target['attribute'])
    if CONTEXT.search(s):
        return dict(audit,requires_review=True,note='같은 대상·속성에 조건·시점·근사·부정 범위가 남아 정확한 수치 확정을 보류합니다.') if re.search(owner_attribute,s) else audit
    same=[r for r in right if r['owner']==target['owner'] and r['attribute']==target['attribute']]
    mentioned=len(re.findall(owner_attribute,s))
    if mentioned>len(same):return dict(audit,note='같은 대상·속성의 미해석 문맥이 남아 계산 결론을 내리지 않습니다.')
    if not same:
        foreign=[r for r in right if r['owner']!=target['owner'] and r['attribute']==target['attribute']]
        if foreign:return dict(audit,status='owner_mismatch',requires_review=True,
            note='요청한 속성의 수치는 다른 대상에게 연결돼 있습니다. 근거 부재이지 주장 자체의 거짓 판정이 아닙니다.')
        return audit
    values={Decimal(r['normalized_value']) for r in same}
    if len(values)!=1:return dict(audit,status='conflicting_values',requires_review=True,
        note='같은 대상·속성에 서로 다른 값이 있어 단위 계산으로 확정하지 않습니다.')
    equal=next(iter(values))==Decimal(target['normalized_value'])
    return dict(audit,status='aligned' if equal else 'value_mismatch',requires_review=not equal,
        note='같은 대상·속성의 단위 환산 값이 일치합니다. 출처의 진위는 별도입니다.' if equal else
             '같은 대상·속성의 정확한 값이 다릅니다. NLI 점수와 별도 검토합니다.')
