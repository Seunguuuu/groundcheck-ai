"""Read-only real retrieval/NLI diagnosis; never calls an LLM provider."""
import json
from urllib.parse import urlencode

from app.services.nli import NLIService
from app.services.retrieval import relevance_score, split_atomic_claims, split_passages
from app.services.web_retrieval import (
    _request_json,
    expanded_retrieval_query,
    retrieval_keywords_for_claim,
)

claim = "달은 치즈로 만들어졌다."
params = {"action": "query", "prop": "extracts|info", "inprop": "url",
          "explaintext": "1", "exchars": "12000", "format": "json",
          "formatversion": "2", "titles": "달", "redirects": "1"}
payload = _request_json("https://ko.wikipedia.org/w/api.php?" + urlencode(params))
page = payload["query"]["pages"][0]
passages = split_passages(page["extract"])
query = expanded_retrieval_query(claim)
keywords = retrieval_keywords_for_claim(claim)
ranked = sorted(passages, key=lambda p: relevance_score(query, p) + min(0.45, sum(k in p for k in keywords) * 0.12), reverse=True)
nli = NLIService()
records = []
for passage in ranked[:6]:
    prediction = nli.predict(passage, claim)
    records.append({"text": passage, "raw_relevance": relevance_score(claim, passage),
                    "prediction": prediction,
                    "sentences": [{"text": s, "score": relevance_score(claim, s)}
                                  for s in split_atomic_claims(passage, limit=200)]})
print(json.dumps({"claim": claim, "title": page["title"], "url": page["fullurl"], "candidates": records}, ensure_ascii=False, indent=2))
