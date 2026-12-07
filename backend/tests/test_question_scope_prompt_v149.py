import json

import pytest

from app.schemas import Evidence
from app.services.llm import LLMService, _question_scope_prompt


CLAIM = 'WCAG 2.2 AAA 등급의 일반 크기 텍스트의 최소 대비율은 7대 1입니다.'
QUESTION = 'WCAG 2.2에서 텍스트가 일반 크기일 때 AAA 등급의 최소 대비율은 9대 1인가요?'
SOURCE = Evidence(id='sample',source='explicit test fixture',
                  source_url='https://example.invalid/official-fixture',score=.9,
                  text='Level AAA: the contrast ratio is at least 7:1, except for large text.')


@pytest.mark.parametrize('mode',['generate','refine'])
def test_scope_context_is_only_a_request_and_preserves_boundary_in_both_prompts(mode):
    service=LLMService.__new__(LLMService)
    service._model=object()
    calls=[]
    def capture(system,human,*,json_output):
        calls.append((system,human,json_output))
        return json.dumps({'direct_answer':'no','facts':[CLAIM],'limitations':[]},
                          ensure_ascii=False)
    service._invoke=capture
    if mode=='generate':
        answer=service.generate(QUESTION,[SOURCE])
    else:
        answer=service.refine(QUESTION,'최소 대비율은 9대 1입니다.',
            [{'claim':'최소 대비율은 9대 1입니다.','label':'neutral'}],[SOURCE])
    assert str(answer)==CLAIM
    assert len(calls)==1
    system,human,structured=calls[0]
    assert structured and SOURCE.text in human
    assert '적용 범위이지 근거나 정답이 아닙니다' in system
    assert '해당 사실 문장 안에' in system and '예외까지 사실 문장에 남기세요' in system
    assert 'limitations' in system and 'unconfirmed' in system
    descriptor=human.split('\n\nquestion_scope_context: ',1)[1]
    assert '9대 1' not in descriptor and '7:1' not in descriptor
    assert json.loads(descriptor)=={'edition':'WCAG 2.2','levels':['AAA'],
        'targets':['normal-size text'],'boundary_cues':['minimum'],'unit_cues':['ratio'],
        'mentions_conditions':True,'mentions_exceptions':False}


def test_question_scope_prompt_is_conditional_and_keeps_distinct_scope_cues():
    assert _question_scope_prompt('달의 지름은 몇 km인가요?')==('','')
    assert _question_scope_prompt('WCAG 2.2의 구성은 어떻게 되나요?')==('','')
    assert _question_scope_prompt('WCAG 2.2와 WCAG 2.1의 AAA 등급 기준은 같아요?')==('','')
    _,context=_question_scope_prompt('RFC 1234에서 건조 조건일 때 최대 온도는 섭씨 25도인가요? 예외는 있나요?')
    payload=json.loads(context.split(': ',1)[1])
    assert payload['targets']==['dry conditions'] and payload['boundary_cues']==['maximum']
    assert payload['unit_cues']==['temperature'] and payload['mentions_exceptions']
    assert '25' not in context
