"""Provenance heuristics: distinct hosts do not prove independent reporting."""
from datetime import datetime, timezone
import hashlib
import re
from urllib.parse import urlsplit


def host_key(url):
    try:
        host = (urlsplit(url or "").hostname or "").lower()
        return host.removeprefix("www.")
    except ValueError:
        return ""


def body_key(text):
    normalized = re.sub(r"\W+", "",text).lower()
    return hashlib.sha256(normalized.encode()).hexdigest()


def diverse_evidence(items, limit):
    """Keep highest-ranked evidence first, then prefer new hosts before repeats."""
    ranked = sorted(items,key=lambda r:r["score"],reverse=True)
    unique, seen = [], set()
    for item in ranked:
        key = body_key(item["text"])
        if key not in seen:
            unique.append(item)
            seen.add(key)
    first, rest, hosts = [], [], set()
    for item in unique:
        host = host_key(item.get("source_url"))
        if host and host not in hosts:
            first.append(item)
            hosts.add(host)
        else:
            rest.append(item)
    return (first+rest)[:limit]


def audit_evidence(question, items, now=None):
    now = now or datetime.now(timezone.utc)
    hosts = {host_key(r.get("source_url")) for r in items} - {""}
    keys = [body_key(r["text"]) for r in items]
    # An event-relative cutoff is not a request for this year's publication.
    freshness_query=re.sub(r'(?:선거일|공고일|접수일|신청일|채용일|시험일|시행일|등록일|기준일)\s*현재','',question)
    temporal = bool(re.search(r"현재|지금|최신|올해|최근|오늘",freshness_query))
    dates = []
    for item in items:
        date = str(item.get("published_at") or "")
        year = re.match(r"(\d{4})",date)
        dates.append({"source":item["source"],"host":host_key(item.get("source_url")),
                      "published_at":date or None,"publisher":item.get("publisher", ""),
                      "date_status":"unknown" if not year else "future" if int(year[1]) > now.year
                          else "prior_year" if int(year[1]) < now.year else "current_year"})
    # Publication year is not freshness of a stable definition. "현재" alone
    # must not demand a newly published page for SI units or taxonomy. Explicit
    # latest/as-of/volatile requests remain date-sensitive and reviewed.
    volatile = bool(re.search(r'최신|올해|최근|오늘|지금|현황|가격|주가|환율|대통령|장관|대표|순위|몇\s*개|\d{4}년.*(?:기준|현재)', question))
    date_uncertain = temporal and volatile and any(r["date_status"] != "current_year" for r in dates)
    return {"host_count":len(hosts),"passage_count":len(items),"duplicate_body_count":len(keys)-len(set(keys)),
            "independence":"unverified", "temporal_query":temporal,"date_review_required":date_uncertain,
            "sources":dates,"retrieved_at":now.isoformat(),
            "freshness_policy":"volatile_or_explicit_asof" if volatile else "stable_reference",
            "note":"서로 다른 호스트도 독립 출처라는 보장은 없습니다. 발행일은 사건 발생일·사실 최신성과 다릅니다."}
