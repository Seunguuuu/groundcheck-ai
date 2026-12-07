import type { RevisionStep } from './RevisionTimeline';
import { actionName, automaticSteps, compareRevision, revisionTextLabel, roundName, stageCounts, verdictNames } from '../lib/revisionChanges';

type Evidence = NonNullable<RevisionStep['verdicts'][number]['evidence']>;

function sourceHref(value?: string | null) {
  if (!value) return undefined;
  try {const url = new URL(value); return url.protocol === 'https:' && !url.username && !url.password ? url.href : undefined;}
  catch {return undefined;}
}

function SourceList({items}: {items: Evidence[]}) {
  if (!items.length) return <p>이쪽에만 있는 대표 근거 없음</p>;
  return <ul className="revision-source-list">{items.map((e, i) => {
    const href = sourceHref(e.source_url);
    return <li key={i}><blockquote>{e.text}</blockquote>
      {href ? <a href={href} target="_blank" rel="noopener noreferrer">{e.source || '출처 원문'} ↗</a> : <small>{e.source || '출처 이름 미기록'}</small>}
    </li>;
  })}</ul>;
}

function countText(counts: ReturnType<typeof stageCounts>) {
  const total = counts.supported + counts.refuted + counts.neutral + counts.unknown;
  if (!total) return '판정할 주장 기록 없음';
  return `지지 ${counts.supported} · 모순 ${counts.refuted} · 중립 ${counts.neutral}${counts.unknown ? ` · 미기록 ${counts.unknown}` : ''}`;
}

function ChangeCard({step, previous, initial}: {step: RevisionStep; previous?: RevisionStep; initial?: string}) {
  const change = previous ? compareRevision(previous, step) : null;
  const reasons = previous?.decision?.reasons?.filter(r => typeof r === 'string' && r.trim()) ?? [];
  const sourceDiff = change && (change.removedSources.length || change.addedSources.length);
  const attachedChanges = change?.claimChanges.filter(r => r.evidenceChanged) ?? [];
  const labelChanges = change?.claimChanges.filter(r => r.labelChanged) ?? [];
  const latestReasons = step.decision?.reasons?.filter(r => typeof r === 'string' && r.trim()) ?? [];
  const previousAction = previous?.decision?.action;
  const retryRecorded = previousAction === 'repair' || previousAction === 'research' || previousAction === 'refine';
  // Some older records saved a stop notice next to a repair action. Keep it
  // available in the original detail, but do not describe it as a retry cause.
  const visibleReason = retryRecorded && reasons[0] && !/중단|처리 종료/.test(reasons[0]) ? reasons[0] : null;
  const detailReasons = visibleReason ? reasons.slice(1) : reasons;
  const reviewSensitive = [previous, step].some(s => s?.answer_coverage?.answer_quality?.requires_revision ||
    s?.answer_coverage?.attribute_alignment?.requires_review);
  const textDiff = change?.textChange === 'edited' ? <div className="revision-change-grid">
    <div><h5>변경 전 · 이전 답변에만 있던 문장</h5>{change.removed.length ? <ul>{change.removed.map((s,i) => <li key={i}><del>{s}</del></li>)}</ul> : <p>제외된 문장 없음</p>}</div>
    <div><h5>변경 후 · 이번 답변에만 있는 문장</h5>{change.added.length ? <ul>{change.added.map((s,i) => <li key={i}><ins>{s}</ins></li>)}</ul> : <p>추가된 문장 없음</p>}</div>
  </div> : change?.textChange === 'reordered' ? <div className="revision-change-grid"><div><h5>변경 전</h5><p>{previous?.answer}</p></div><div><h5>변경 후</h5><p>{step.answer}</p></div></div> : null;
  return <li className="revision-change-card">
    <div className="revision-change-head"><h4>{roundName(step.iteration)}</h4><span>이 회차 이후 · {actionName(step.decision?.action)}</span></div>
    {change ? <>
      <p className="revision-change-trigger"><strong>다시 검증한 이유:</strong> {retryRecorded ? `이전 회차에서 선택한 처리 · ${actionName(previousAction)}` : '재검증 분기 사유 미기록'}</p>
      {visibleReason && <p className="revision-change-count"><strong>당시 기록:</strong> {visibleReason}</p>}
      {!!detailReasons.length && <details className="revision-change-reason"><summary>이전 회차에 남긴 상세 기록</summary>
        <ul>{detailReasons.map((r,i) => <li key={i}>{r}</li>)}</ul></details>}
      {!reasons.length && <small>상세 사유 미기록</small>}
      <div className="revision-change-tags">
        <span>{revisionTextLabel(previous, step, initial)}</span>
        {sourceDiff ? <span>{change.removedSources.length && change.addedSources.length ? '대표 근거 교체' : change.addedSources.length ? '대표 근거 추가' : '대표 근거 제외'}</span> : null}
        {!!attachedChanges.length && <span>같은 문장의 연결 근거 변경</span>}
        {!!labelChanges.length && <span>동일 문장 판정 변경 {labelChanges.length}건</span>}
        {change.directChange && <span>원질문 판정 변경</span>}
      </div>
      {textDiff && (reviewSensitive ? <details><summary>검수용 문장 변경 보기 · 미확정 내용 포함</summary>{textDiff}</details> : textDiff)}
      <p className="revision-change-count"><strong>문장별 자동 판정:</strong> {countText(change.previousCounts)} → {countText(change.currentCounts)}</p>
      {change.directChange && <p className="revision-change-count"><strong>원래 질문 대조:</strong> {change.directChange.before} → {change.directChange.after}</p>}
      {!!labelChanges.length && <ul className="revision-change-claims">{labelChanges.map(r => <li key={r.claim}>{r.claim} <strong>· {verdictNames[r.oldLabel!]} → {verdictNames[r.newLabel!]}</strong></li>)}</ul>}
      {(!!sourceDiff || !!attachedChanges.length) && <details className="revision-source-change"><summary>대표 근거 원문 비교 · {change.oldSources}개 → {change.newSources}개</summary>
        {!!sourceDiff && <div className="revision-change-grid"><div><h5>이전 회차에만 채택된 근거</h5><SourceList items={change.removedSources} /></div>
          <div><h5>이번 회차에만 채택된 근거</h5><SourceList items={change.addedSources} /></div></div>}
        {attachedChanges.map(r => <div key={r.claim} className="revision-source-pair"><p><strong>같은 문장:</strong> {r.claim}</p>
          <div className="revision-change-grid"><div><h5>이전 연결 근거</h5><SourceList items={r.beforeEvidence ? [r.beforeEvidence] : []} /></div>
            <div><h5>이번 연결 근거</h5><SourceList items={r.afterEvidence ? [r.afterEvidence] : []} /></div></div></div>)}
      </details>}
    </> : <>
      {step.iteration !== 0 && <p>연속된 이전 회차 기록이 없어 변경 전후를 비교할 수 없습니다.</p>}
      <p className="revision-change-count"><strong>문장별 자동 판정:</strong> {countText(stageCounts(step))}</p>
    </>}
    {!!latestReasons.length && (step.decision?.action === 'human_review' || step.decision?.action === 'no_claims') && <p className="revision-change-count"><strong>종료 사유:</strong> {latestReasons[0]}</p>}
  </li>;
}

export function RevisionChanges({steps = []}: {steps?: RevisionStep[]}) {
  const rounds = automaticSteps(steps);
  const initial = rounds[0]?.iteration === 0 ? rounds[0].answer : undefined;
  if (!rounds.length) return null;
  return <section className="revision-changes" aria-label="회차별 변경 요약">
    <div className="revision-changes-heading"><h3>회차별 변경 요약</h3><span>저장된 실행 기록</span></div>
    <p className="revision-changes-note">{rounds.length === 1 && rounds[0].iteration === 0 ? '최초 검증만 기록됐습니다. 이후 재검증 기록은 없습니다.' :
      '최초 검증 이후의 재검증을 회차별로 비교합니다. 문장 변경, 채택 근거, 자동 판정은 서로 다른 기록입니다.'}</p>
    <ol className="revision-change-rounds">{rounds.map((step,i) => <ChangeCard key={`${step.iteration}-${i}`} step={step} previous={rounds[i-1]} initial={initial} />)}</ol>
    <small>‘문장 변경’이나 판정 변화가 사실 오류의 정정을 뜻하지는 않습니다. 사람 검수는 아래 상세 기록에 별도로 표시됩니다.</small>
  </section>;
}
