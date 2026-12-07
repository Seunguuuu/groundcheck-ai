// Whitelist one GET-only status endpoint. All inference/review mutations stay blocked.
export async function mockReviewContext(route,pipelineVersion='question-first-v22-field-ranked-20261025'){
  const request=route.request();
  if(request.method()==='GET'&&new URL(request.url()).pathname==='/api/review-context'){
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({pipeline_version:pipelineVersion})});
    return true;
  }
  return false;
}
