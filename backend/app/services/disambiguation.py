"""Detect a narrow homonym-list structure, not the meaning of an entity."""
import re
from app.services.nli_input import plain_inline


def disambiguation_listing(text):
    plain,_=plain_inline(text)
    if len(plain)>2400:return False
    lines=[s.strip().removeprefix('- ').strip() for s in plain.splitlines() if s.strip()]
    # A single definition or repeated subject in an explanatory paragraph is
    # not a homonym list. Require a complete, repeated aliased-head listing.
    if not 3<=len(lines)<=12:return False
    pattern=re.compile(r'(?P<subject>[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39})'
        r'\([^()\n]{1,100}\)(?:은|는|이|가)\s+(?P<tail>[^.!?。\n]{2,160}(?:이다|입니다))[.。]?')
    rows=[pattern.fullmatch(line) for line in lines]
    return bool(all(rows) and len({r['subject'] for r in rows})==1
                and len({r['tail'] for r in rows})>=3)
