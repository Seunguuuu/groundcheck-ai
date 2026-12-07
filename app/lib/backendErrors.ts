// User-facing failure categories. These never assign factual/NLI judgments.
export function describeBackendFailure(status:number,body:string):string {
  let detail=body;
  try {const parsed=JSON.parse(body);detail=typeof parsed.detail==='string'?parsed.detail:JSON.stringify(parsed.detail??parsed);}catch{}
  let message='검증 파이프라인 처리를 완료하지 못했습니다.';
  if(/RemoteProtocolError|Server disconnected|Connection reset/i.test(detail))
    message='외부 연동 연결이 응답 전에 끊겼습니다. NLI가 지지·모순을 판정한 결과가 아닙니다. 중복 요금이 발생할 수 있으므로 검증 기록을 확인한 뒤 재시도하세요.';
  else if(status===402||/\b402\b|prepayment credits.*depleted/i.test(detail))
    message='외부 API의 선불 크레딧 부족이 보고됐습니다. 근거 부족과 다른 문제이며 결제·잔액 확인이 필요합니다.';
  else if(status===429||/\b429\b|quota exceeded|rate.?limit/i.test(detail))
    message='외부 API의 사용 한도 또는 호출 속도 제한이 보고됐습니다. 제한 종류를 확인해 주세요. 사실 판정 실패로 집계하지 않습니다.';
  else if(status===503||/\b503\b|UNAVAILABLE|high demand/i.test(detail))
    message='외부 서비스가 일시적으로 응답하지 못했습니다. 자동 반복 요청은 하지 않습니다.';
  else if([401,403].includes(status)||/\b(?:401|403)\b|UNAUTHENTICATED|PERMISSION_DENIED/.test(detail))
    message='외부 API의 인증 또는 접근 권한을 확인해야 합니다.';
  else if(status===404||/\b404\b|NOT_FOUND/.test(detail))
    message='요청한 외부 모델 또는 리소스를 찾지 못했습니다. 모델을 임의로 교체하지 않고 설정 확인이 필요합니다.';
  return `${message} (백엔드 HTTP ${status})\n상세: ${detail.slice(0,1800)}`;
}

export function describeTransportFailure(error:unknown):string {
  const name=error instanceof Error?error.name:'';
  return /Timeout|Abort/.test(name)
    ? '검증 응답 대기시간을 초과했습니다. 서버 처리가 계속됐을 수 있으니 검증 기록을 먼저 확인해 주세요. 자동으로 재요청하지 않습니다.'
    : '검증 서버에 연결하지 못했습니다. 서버 주소와 Docker 실행 상태를 확인해 주세요. 사실 검증 결과가 생성된 것은 아닙니다.';
}
