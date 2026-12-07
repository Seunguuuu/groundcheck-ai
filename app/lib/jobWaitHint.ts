export function jobWaitHint(phase:string, submittedAt:number, now:number) {
  if (!['queued','running','checking'].includes(phase) || !Number.isFinite(submittedAt) || !Number.isFinite(now)) return null;
  const seconds=Math.max(0,Math.floor((now-submittedAt)/1000));
  return {seconds, delayed:seconds>=90, message:seconds>=90
    ? '90초 이상 경과했습니다. 서버 작업이 계속될 수 있으니 새 요청 대신 같은 ID의 상태를 확인하세요. 시간 초과·실패가 확정된 것은 아닙니다.'
    : '접수 후 경과시간입니다. 예상 완료시간·실제 진행률은 아닙니다.'};
}
