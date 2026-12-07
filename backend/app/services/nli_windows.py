"""Bounded, exact-offset sentence windows. Never cut a sentence to fit."""
import re


def plan_windows(text, fits, max_windows=6):
    if len(text) > 80000:
        return {'windows': [], 'unprocessed': [{'start': 0, 'end': len(text), 'reason': '원문 길이 예산 초과'}], 'complete': False}
    spans=[]
    start=0
    for match in re.finditer(r'[.!?。！？](?=\s|$)|\n+',text):
        end=match.end()
        if text[start:end].strip(): spans.append((start,end))
        start=end
    if text[start:].strip(): spans.append((start,len(text)))
    windows=[];unprocessed=[];current=[]
    def emit(parts):
        if not parts: return
        left,right=parts[0][0],parts[-1][1]
        if len(windows)>=max_windows:
            unprocessed.append({'start':left,'end':right,'reason':'구간 추론 예산 초과'})
        else:
            windows.append({'start':left,'end':right,'text':text[left:right]})
    for span in spans:
        if len(windows)>=max_windows:
            unprocessed.append({'start':current[0][0] if current else span[0], 'end':len(text),'reason':'구간 추론 예산 초과'})
            current=[]
            break
        if not fits(text[span[0]:span[1]]):
            emit(current);current=[]
            unprocessed.append({'start':span[0],'end':span[1],'reason':'단일 문장이 입력 한도를 초과함'})
            continue
        if current and not fits(text[current[0][0]:span[1]]):
            emit(current)
            # Keep the preceding whole sentence when it fits with this one.
            previous=current[-1]
            current=[previous] if fits(text[previous[0]:span[1]]) else []
        current.append(span)
    emit(current)
    return {'windows':windows,'unprocessed':unprocessed,'complete':not unprocessed}


def diagnostic_summary(rows, complete, threshold=.8):
    eligible=[r['prediction'] for r in rows if not r.get('guard_reason') and not r.get('relation_held')]
    labels={r['label'] for r in eligible if r['confidence']>=threshold and r['label']!='neutral'}
    return {'complete':complete,'conflict':labels=={'supported','refuted'},
        'decisive_labels':sorted(labels),'evaluated_windows':len(rows),
        'note':'구간 추론은 원문 전체의 관계·사실 판정이 아닙니다. 누락·대명사·문맥 연결은 사람이 검토해야 합니다.'}
