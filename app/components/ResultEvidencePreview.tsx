export type PreviewEvidence = {
  url?: string | null;
  title?: string;
  quote?: string;
  note: string;
};

export function safeEvidenceHref(value?: string | null) {
  try {
    const url = new URL(value ?? '');
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : undefined;
  } catch {
    return undefined;
  }
}

export function ResultEvidencePreview({sources}: {sources: PreviewEvidence[]}) {
  const unique = new Map<string, PreviewEvidence & {url:string}>();
  for (const row of sources) {
    const url = safeEvidenceHref(row.url);
    if (!url || !row.quote?.trim() || unique.has(url)) continue;
    unique.set(url, {...row, url});
    if (unique.size === 2) break;
  }
  if (!unique.size) return null;
  return <section className="result-evidence-preview" aria-label="대표 출처">
    <h4>대표 출처</h4>
    <ul>{[...unique.values()].map(({url,title,quote,note})=><li key={url}>
      <a href={url} target="_blank" rel="noopener noreferrer">{title?.trim() || new URL(url).hostname} ↗</a>
      <small>{note}</small>
      <details><summary>원문 구간 보기</summary><blockquote>{quote}</blockquote></details>
    </li>)}</ul>
  </section>;
}
