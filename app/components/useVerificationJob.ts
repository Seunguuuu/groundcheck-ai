'use client';

import {useEffect, useRef, useState} from 'react';
import {ACTIVE_JOB_KEY, forgetActiveJob, inspectVerificationJob, JobRequestError,
  readActiveJob, rememberActiveJob, submitVerificationJob, waitForJobPoll,
  validateVerificationInput, type VerificationInputIssue,
  type ActiveVerificationJob, type VerificationPayload, type JobStatus} from '../lib/verificationJobs';

export type JobPhase = 'idle' | 'submitting' | 'checking' | 'paused' | 'not_found' | JobStatus;
type ResultIdentity = {runId: string; question?: string};
type SubmissionIssue = {field: null; message: string};
export function useVerificationJob<T extends ResultIdentity>(options: {
  onResult: (result: T, job: ActiveVerificationJob) => void;
  onRestore: (job: ActiveVerificationJob) => void;
  onStart: (job: ActiveVerificationJob) => void;
}) {
  const [active, setActive] = useState<ActiveVerificationJob | null>(null);
  const [phase, setPhase] = useState<JobPhase>('idle');
  const [message, setMessage] = useState('');
  const [startIssue, setStartIssue] = useState<VerificationInputIssue | SubmissionIssue | null>(null);
  const [ready, setReady] = useState(false);
  const [canResubmit, setCanResubmit] = useState(false);
  const activeRef = useRef<ActiveVerificationJob | null>(null);
  const phaseRef = useRef<JobPhase>('idle');
  const callbacks = useRef(options); callbacks.current = options;
  const request = useRef<{job: ActiveVerificationJob; payload: VerificationPayload} | null>(null);
  const submitting = useRef(false);
  const monitor = useRef<AbortController | null>(null);
  const mounted = useRef(false);

  function updatePhase(value: JobPhase) {phaseRef.current = value; if (mounted.current) setPhase(value);}
  function updateActive(value: ActiveVerificationJob | null) {activeRef.current = value; if (mounted.current) setActive(value);}
  function stopMonitor() {monitor.current?.abort(); monitor.current = null;}
  function clearInputError() {
    setStartIssue(previous => previous?.field ? null : previous);
  }

  async function watch(job: ActiveVerificationJob) {
    stopMonitor();
    const controller = new AbortController(); monitor.current = controller;
    let failures = 0;
    setStartIssue(null);
    updatePhase('checking'); setCanResubmit(false);
    setMessage('기존 작업 상태를 확인하고 있습니다. 모델을 다시 실행하지 않습니다.');
    while (!controller.signal.aborted && mounted.current) {
      try {
        const snapshot = await inspectVerificationJob<T>(job.jobId, controller.signal);
        if (controller.signal.aborted || activeRef.current?.jobId !== job.jobId) return;
        failures = 0; updatePhase(snapshot.status);
        if (snapshot.status === 'succeeded') {
          if (snapshot.result?.question !== job.question) {
            updatePhase('paused'); setMessage('완료 결과의 질문이 보관한 작업과 일치하지 않습니다. 결과를 덮어쓰거나 새 실행을 하지 않았습니다.'); return;
          }
          setMessage('작업 실행 완료 · NLI 자동 검증 완료 여부는 아래 결과에서 별도로 확인하세요.');
          callbacks.current.onResult(snapshot.result!, job); return;
        }
        if (snapshot.status === 'failed' || snapshot.status === 'interrupted') {
          setMessage(snapshot.error?.message || (snapshot.status === 'interrupted'
            ? '서버 작업이 중단되었습니다. 비용 중복을 막기 위해 자동 재실행하지 않습니다.'
            : '서버 작업이 실패했습니다. 자동 재실행하지 않습니다.'));
          return;
        }
        setMessage(snapshot.status === 'queued' ? '서버 대기열에 접수되었습니다. 같은 질문을 다시 실행하지 마세요.'
          : '서버에서 기존 작업을 실행 중입니다. 화면을 새로 열어도 같은 ID로 결과를 확인합니다.');
      } catch (error) {
        if (controller.signal.aborted || !mounted.current) return;
        if (error instanceof JobRequestError && error.status === 404) {
          updatePhase('not_found'); setCanResubmit(request.current?.job.jobId === job.jobId);
          setMessage('서버에서 이 작업 ID를 찾지 못했습니다. 자동 재전송하지 않았습니다. 원래 입력이 남아 있으면 같은 ID로 접수만 다시 시도할 수 있습니다.');
          return;
        }
        failures += 1;
        if (failures >= 3) {
          updatePhase('paused'); setMessage('연속 3회 상태 조회에 실패해 조회를 잠시 멈췄습니다. 서버 작업은 계속될 수 있습니다. 새 검증 대신 상태 조회를 재개해 주세요.');
          return;
        }
        setMessage(`상태 조회 연결이 지연되고 있습니다 (${failures}/3). 같은 작업 ID만 조회하며 재실행하지 않습니다.`);
      }
      try {await waitForJobPoll(controller.signal);} catch {return;}
    }
  }

  useEffect(() => {
    mounted.current = true;
    try {
      const saved = readActiveJob(window.localStorage);
      if (saved) {updateActive(saved); callbacks.current.onRestore(saved); void watch(saved);}
    } catch {
      updatePhase('paused'); setMessage('브라우저의 작업 복구 정보를 읽지 못했습니다. 기존 정보를 자동 삭제하거나 새 작업을 실행하지 않았습니다. 브라우저 저장소를 확인해 주세요.');
    }
    setReady(true);
    function changed(event: StorageEvent) {
      if (event.key !== ACTIVE_JOB_KEY || event.storageArea !== window.localStorage) return;
      try {
        const saved = readActiveJob(window.localStorage);
        if (saved && saved.jobId !== activeRef.current?.jobId) {
          request.current = null; updateActive(saved); callbacks.current.onRestore(saved); void watch(saved);
        } else if (!saved && activeRef.current && ['succeeded', 'failed', 'interrupted', 'not_found'].includes(phaseRef.current)) {
          stopMonitor(); updateActive(null); updatePhase('idle'); setMessage('');
        }
      } catch {stopMonitor(); updatePhase('paused'); setMessage('다른 탭에서 작업 복구 정보가 변경되어 상태 확인을 멈췄습니다. 새 요청을 보내지 않았습니다.');}
    }
    window.addEventListener('storage', changed);
    return () => {mounted.current = false; stopMonitor(); window.removeEventListener('storage', changed);};
  }, []); // One browser recovery subscription; changing result callbacks never resubmits.

  async function start(payload: VerificationPayload) {
    if (!ready || submitting.current || !['idle', 'succeeded'].includes(phaseRef.current)) return;
    const invalid = validateVerificationInput(payload);
    if (invalid) {setStartIssue(invalid); return;}
    if (!navigator.locks || !globalThis.crypto?.randomUUID) {
      setStartIssue({field: null, message: '안전한 작업 ID·중복 방지 잠금을 지원하는 최신 Edge 또는 Chrome으로 접속해 주세요. 요청을 보내지 않았습니다.'});
      return;
    }
    setStartIssue(null);
    submitting.current = true; updatePhase('submitting'); setMessage('작업 ID를 먼저 보관한 뒤 서버에 접수합니다.');
    try {
      await navigator.locks.request(ACTIVE_JOB_KEY, {mode: 'exclusive'}, async () => {
        const other = readActiveJob(window.localStorage);
        if (other && (other.jobId !== activeRef.current?.jobId || phaseRef.current !== 'submitting')) {
          updateActive(other); request.current = null; callbacks.current.onRestore(other); void watch(other); return;
        }
        const job: ActiveVerificationJob = {schema: ACTIVE_JOB_KEY, jobId: crypto.randomUUID(), question: payload.question.trim(),
          documentName: payload.documentName, submittedAt: Date.now()};
        rememberActiveJob(window.localStorage, job);
        updateActive(job); request.current = {job, payload: {...payload}}; setCanResubmit(false);
        callbacks.current.onStart(job);
        try {await submitVerificationJob<T>(job.jobId, payload);} catch {
          // The POST may have committed even when its response was lost. Never repeat it here.
          setMessage('접수 응답이 끊겼습니다. 새 요청 없이 기존 작업 ID의 상태를 확인합니다.');
        }
        if (mounted.current) void watch(job);
      });
    } catch {
      const message = '작업 복구 ID를 안전하게 보관하지 못해 추가 요청을 보내지 않았습니다. 기존 작업 정보와 브라우저 저장소를 확인해 주세요.';
      updatePhase('paused'); setMessage(message); setStartIssue({field: null, message});
    } finally {submitting.current = false;}
  }

  async function resubmitSameId() {
    const original = request.current;
    if (submitting.current || phaseRef.current !== 'not_found' || !original
      || original.job.jobId !== activeRef.current?.jobId) return;
    if (!window.confirm('현재 서버에는 이 작업이 없습니다. 원래 입력과 같은 작업 ID로 접수할까요? 접수가 성공하면 모델·검색 API 사용량이 발생할 수 있습니다.')) return;
    submitting.current = true; updatePhase('submitting'); setCanResubmit(false);
    try {
      await navigator.locks.request(ACTIVE_JOB_KEY, {mode: 'exclusive'}, async () => {
        const saved = readActiveJob(window.localStorage);
        if (!saved || saved.jobId !== original.job.jobId) {
          if (saved) {updateActive(saved); request.current = null; callbacks.current.onRestore(saved); void watch(saved);}
          else {updatePhase('paused'); setMessage('다른 탭에서 작업 복구 정보가 변경되었습니다. 접수 요청을 보내지 않았습니다.');}
          return;
        }
        try {await submitVerificationJob<T>(original.job.jobId, original.payload);} catch { /* GET resolves ambiguous acknowledgement. */ }
        if (mounted.current) void watch(original.job);
      });
    } catch {updatePhase('paused'); setMessage('동일 작업 ID의 보관 상태를 확인하지 못해 접수하지 않았습니다.');}
    finally {submitting.current = false;}
  }

  function resume() {if (activeRef.current && !submitting.current) void watch(activeRef.current);}
  function releaseCompleted() {
    if (phaseRef.current !== 'succeeded' || !activeRef.current) return;
    try {forgetActiveJob(window.localStorage, activeRef.current.jobId);} catch { /* Existing saved job remains recoverable. */ }
    stopMonitor(); updateActive(null); updatePhase('idle'); request.current = null; setMessage('');
  }
  function prepareNew() {
    if (!activeRef.current || !['failed', 'interrupted', 'not_found'].includes(phaseRef.current)) return;
    if (!window.confirm('이전 작업은 자동 재실행하지 않습니다. 새 요청을 준비할까요? 이후 ‘검증 시작’을 누르면 새 작업 ID로 API 비용이 발생할 수 있습니다.')) return;
    try {
      const saved = readActiveJob(window.localStorage);
      if (saved && saved.jobId !== activeRef.current.jobId) {updateActive(saved); callbacks.current.onRestore(saved); void watch(saved); return;}
      forgetActiveJob(window.localStorage, activeRef.current.jobId);
    } catch {setMessage('작업 복구 정보를 변경하지 못했습니다. 새 작업을 만들지 않았습니다.'); return;}
    stopMonitor(); updateActive(null); updatePhase('idle'); request.current = null; setCanResubmit(false);
    setStartIssue(null);
    setMessage('새 요청을 준비했습니다. 입력을 확인한 뒤 검증 시작을 눌러 주세요.');
  }

  const blocked = !ready || phase !== 'idle' && phase !== 'succeeded';
  return {active, phase, message, ready, blocked, canResubmit, start, resume,
    inputError: startIssue?.message ?? '', inputErrorField: startIssue?.field ?? null, clearInputError,
    resubmitSameId, prepareNew, releaseCompleted};
}
