"""Local actual NLI only; constructed inputs are not independent accuracy gold."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.nli import NLIService
service=NLIService();service.warmup()
cases=[
    ('short','달은 암석질 천체입니다.','달은 암석질 천체입니다.'),
    ('long-consistent','달은 암석질 천체입니다. '*80,'달은 암석질 천체입니다.'),
    ('long-mixed','도서관은 월요일에 개방합니다. '*60+'도서관은 월요일에 개방하지 않습니다. '*60,'도서관은 월요일에 개방합니다.'),
    ('single-oversize','관측자료'*1000+'입니다.','달은 암석질 천체입니다.'),
    ('long-claim','달은 암석질 천체입니다.','달의 관측 기록입니다. '*1000),
]
rows=[]
for id,premise,hypothesis in cases:
    result=service.predict(premise,hypothesis)
    if id!='short':
        assert result['label']=='neutral' and result['confidence']==0 and result['requires_review']
        assert len(result['window_diagnostics'])<=6
        for window in result['window_diagnostics']:
            assert window['text']==premise[window['start']:window['end']] and window['token_count']<=512
    if id=='long-consistent': assert result['window_summary']['complete'] and result['window_diagnostics']
    if id in {'single-oversize','long-claim'}: assert not result['window_summary']['complete'] and not result['window_diagnostics']
    rows.append({'id':id,'premise':premise,'hypothesis':hypothesis,'result':result})
print(json.dumps({'scope':'Actual local NLI constructed smoke; no Gemini/Tavily calls, no independent accuracy measurement',
    'model_revision':getattr(service._model.config,'_commit_hash',None),'cases':rows},ensure_ascii=False))
