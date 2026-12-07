'use client';
import type {ActiveVerificationJob} from '../lib/verificationJobs';
import type {JobPhase} from './useVerificationJob';
import {useEffect,useState} from 'react';
import {jobWaitHint} from '../lib/jobWaitHint';

type JobPanelState = {active: ActiveVerificationJob | null; phase: JobPhase; message: string; ready?: boolean};
type JobPanelProps = JobPanelState & {canResubmit: boolean; resume: () => void;
  resubmitSameId: () => void; prepareNew: () => void};

const phases: Record<JobPhase, string> = {
  idle: '안내', submitting: '검증 요청을 보내는 중', checking: '기존 작업 상태 확인 중',
  queued: '검증 접수됨', running: '검증 중', succeeded: '작업 실행 완료',
  paused: '조회 일시 중지', failed: '검증 실행 실패', interrupted: '검증 작업 중단됨',
  not_found: '접수 확인 필요',
};
const busyPhases = ['submitting', 'checking', 'queued', 'running'];

function statusDelayed(message: string) {
  return message.startsWith('상태 조회 연결이 지연되고 있습니다');
}

export function jobPhaseLabel(phase: JobPhase, ready = true, message = '') {
  return !ready ? '이전 작업 확인 중' : statusDelayed(message) ? '상태 조회 지연' : phases[phase];
}

export function showVerificationJobPanel({active, phase, message, ready = true}: JobPanelState) {
  return !ready || !!active || phase !== 'idle' || !!message;
}

function statusDescription({active, phase, message, ready = true}: JobPanelState) {
  if (!ready) return '이어서 볼 검증 작업이 있는지 확인하고 있어요.';
  if (statusDelayed(message)) return '서버 상태를 다시 확인하고 있어요. 같은 작업을 새로 실행하지 않아요.';
  if (phase === 'submitting') return message.includes('접수 응답이 끊겼')
    ? '접수 응답이 끊겼어요. 이미 보낸 요청의 상태를 확인할게요.'
    : '검증 요청을 서버에 보내고 있어요.';
  if (phase === 'checking') return '이미 시작한 작업의 상태만 확인하고 있어요.';
  if (phase === 'queued') return '서버에 접수됐어요. 차례가 되면 검증을 시작해요.';
  if (phase === 'running') return '서버에서 검증을 실행하고 있어요.';
  if (phase === 'succeeded') return '검증 판정과 근거는 결과에서 확인할 수 있어요.';
  if (phase === 'not_found') return '서버에서 이 요청을 찾지 못했어요. 자동으로 다시 보내지 않았어요.';
  if (phase === 'paused' && active && message.startsWith('연속 3회 상태 조회에 실패')) {
    return '연결이 끊겨 상태 조회를 멈췄어요. 서버에서는 작업이 계속될 수 있어요.';
  }
  return message || '자동으로 다시 실행하지 않았어요.';
}

export function VerificationJobPanel(props: JobPanelProps) {
  const [now,setNow]=useState(Date.now);
  useEffect(()=>{
    if (!props.active || !['queued','running','checking'].includes(props.phase)) return;
    const timer=setInterval(()=>setNow(Date.now()),1000);
    return ()=>clearInterval(timer);
  },[props.active?.jobId,props.phase]);
  const wait=props.active ? jobWaitHint(props.phase,props.active.submittedAt,now) : null;
  if (!showVerificationJobPanel(props)) return null;
  const busy = props.ready === false || busyPhases.includes(props.phase);
  const canResume = !!props.active && ['paused','not_found','failed','interrupted'].includes(props.phase);
  const canPrepare = !!props.active && ['failed','interrupted','not_found'].includes(props.phase);
  const canResubmit = !!props.active && props.phase === 'not_found' && props.canResubmit;
  const description = statusDescription(props);
  return <section className="verification-job-card" aria-label="서버 작업 상태" data-job-phase={props.phase}>
    <div className="verification-job-status" role="status">
      <h2>{busy && <span className="spinner" aria-hidden="true" />}{jobPhaseLabel(props.phase,props.ready,props.message)}</h2>
      <p>{description}</p>
    </div>
    {wait && <p className="verification-job-clock">접수 후 {wait.seconds}초{wait.delayed ? ' · 새 요청을 보내지 않아도 돼요.' : ''}</p>}
    {canResume && <div className="verification-job-recovery">
      <button type="button" className="ghost-button verification-job-action verification-job-action--resume" onClick={props.resume}>기존 작업 상태 다시 조회</button>
      <small>상태만 확인하므로 검증을 다시 실행하거나 API를 사용하지 않아요.</small>
    </div>}
    {(canResubmit || canPrepare) && <div className="verification-job-recovery">
      <div className="verification-job-actions">
        {canResubmit && <button type="button" className="ghost-button verification-job-action" onClick={props.resubmitSameId}>원래 입력·같은 ID로 접수</button>}
        {canPrepare && <button type="button" className="ghost-button verification-job-action" onClick={props.prepareNew}>새 요청 준비</button>}
      </div>
      <small>{canResubmit ? '다시 접수하면 API 사용량이 발생할 수 있어요. ' : ''}새 요청 준비만으로는 검증이 실행되지 않아요.</small>
    </div>}
    {props.active && <details className="verification-job-details">
      <summary>작업 정보</summary>
      <p><strong>작업 ID</strong> <code>{props.active.jobId}</code></p>
      <p><strong>질문</strong> {props.active.question}</p>
      {props.message && props.message !== description && <p>{props.message}</p>}
      <small>새로고침해도 같은 작업을 확인해요. 첨부한 문서 본문은 저장하지 않으니, 새 검증에는 필요하면 다시 첨부해 주세요.</small>
    </details>}
  </section>;
}
