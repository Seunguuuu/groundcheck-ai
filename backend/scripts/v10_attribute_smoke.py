"""Local actual NLI plus production _verify path. No search/LLM/DB writes."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.graph import VerificationGraph
from app.schemas import Evidence
from app.services.verification_policy import comparison_guard
graph=VerificationGraph();graph.nli.warmup();rows=[]
for id,premise,claim,blocked in [
    ('seen-gamma','가상 분류표에서 감마는 포유류로 분류되며 조류로 분류되지 않는다.','가상 분류표에서 감마는 야행성이다.',True),
    ('new-animal','모래새는 조류이다.','모래새는 야행성이다.',True),
    ('other-subject-night','모래새는 조류이고 돌고래는 야행성이다.','모래새는 야행성이다.',True),
    ('explicit-night','모래새는 야행성이다.','모래새는 야행성이다.',False),
    ('explicit-not-night','모래새는 야행성이 아니다.','모래새는 야행성이다.',False),
    ('capacity-vs-contents','보관통의 용량은 2리터이다.','보관통에는 지금 물이 1리터 들어 있다.',True),
]:
    raw=graph.nli.predict(premise,claim)
    guard=comparison_guard(claim,premise)
    assert bool(guard)==blocked
    evidence=Evidence(id=id,text=premise,source='가상 구문 점검 · 독립 평가 아님',score=1)
    result=graph._verify({'claims':[claim],'answer':claim,'claim_evidence':{claim:[evidence.model_dump()]}})
    verdict=result['verdicts'][0]
    if blocked: assert verdict['label']=='neutral' and verdict['verification_method']=='insufficient_evidence'
    rows.append({'id':id,'premise':premise,'claim':claim,'raw_prediction':raw,'guard_reason':guard,'verdict':verdict})
graph.close()
print(json.dumps({'scope':'Constructed actual local NLI and production verification-node smoke; no independent gold, no LLM/search/DB calls',
    'cases':rows},ensure_ascii=False))
