"""Read optional evidence without inventing a replacement source or verdict."""


def evidence_payload(value):
    if not isinstance(value,dict):
        return None
    text=value.get('text')
    url=value.get('source_url')
    if not isinstance(text,str) or not text.strip():
        return None
    if url is not None and not isinstance(url,str):
        return None
    return value  # Exact original; callers must not mutate it.
