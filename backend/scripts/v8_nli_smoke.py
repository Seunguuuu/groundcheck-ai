"""Actual local NLI smoke, not a benchmark. Never calls an LLM/search service."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.nli import NLIService
service=NLIService();service.warmup()
rows=[]
for id,premise,hypothesis in [
    ('short-aligned','달은 핵, 맨틀, 지각을 가지고 있습니다.','달은 핵, 맨틀, 지각을 가지고 있습니다.'),
    ('short-class-conflict','태양은 항성입니다.','태양은 행성입니다.'),
    ('long-premise','달의 관측 기록입니다. '*1500,'달은 치즈로 만들어졌다.'),
    ('long-hypothesis','달은 암석질 천체이다.','달의 관측 기록입니다. '*1500),
]:
    result=service.predict(premise,hypothesis)
    rows.append({'id':id,'result':result})
    if id.startswith('long-'):
        assert result.get('input_limit_exceeded') and result['label']=='neutral' and result['confidence']==0
print(json.dumps({'scope':'Actual local inference smoke; no measured accuracy or human gold',
    'model_revision':getattr(service._model.config,'_commit_hash',None),'cases':rows},ensure_ascii=False))
