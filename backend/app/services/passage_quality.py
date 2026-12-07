"""Structural boilerplate filtering; never rewrites or joins source claims."""
import re


def rhetorical_evidence_reason(text):
    """Reject rhetorical windows, not their topic or truth value.

    Never trim a question into an assertion. The selector can instead use an
    independently eligible, contiguous declarative child window from the same
    source. Conditions, negation and attribution in that child stay untouched.
    Narrow full-sentence teaser patterns avoid rejecting ordinary explanations.
    """
    sentences = [s.strip() for s in re.split(r'(?<=[.!?。？！])\s+|\n+', text) if s.strip()]
    if any(s.endswith(('?', '？')) for s in sentences):
        return '질문을 포함한 구간: 질문의 전제를 사실 근거로 사용하지 않음'
    teaser = re.compile(
        r'^(?:정답|답|해답|비밀|이유)(?:은|는|이|가)\s+'
        r'(?:아래(?:에)?|다음(?:에)?|본문(?:에)?|뒤(?:에)?)\s*'
        r'(?:(?:숨어|담겨|나와)\s*)?(?:있습니다|있다|공개됩니다|나옵니다)[.!。]?$', re.I)
    # Location/suspense language is presentation, not an answer. This does not
    # reject "정답은 17개입니다" or "이유는 열팽창 때문입니다".
    suspense = re.compile(r'^(?:정답|해답|비밀)(?:은|는|이|가)\s+[^.!?。？！\n]{1,60}에\s+숨어\s*(?:있습니다|있다)[.!。]?$')
    if sentences and all(teaser.fullmatch(s) or suspense.fullmatch(s) for s in sentences):
        return '정답·이유의 위치만 예고하는 문구: 사실 설명 없음'
    return None

# Match UI labels, not arbitrary occurrences of words such as 검색/공유 in prose.
JUMP = r'(?:메뉴\s*바로가기|본문(?:으로)?\s*(?:바로가기|이동)|주메뉴\s*바로가기|Skip to (?:main )?content|Back to top|맨\s*위로)'
JUMP_PREFIX = re.compile(r'^\s*(?:(?:[-*+]\s*)?(?:\['+JUMP+r'\]\([^\n)]*\)|'+JUMP+r')[\s|·›>]*)+',re.I)
UI_LINE = re.compile(r'^(?:로그인|로그아웃|회원가입|공유하기|인쇄하기|글자\s*크기|전체\s*메뉴|메뉴\s*열기|메뉴\s*닫기|쿠키\s*설정|개인정보\s*처리방침|이용약관|접근성|사이트맵|저작권정책|이메일무단수집거부|Sign in|Log in|Share|Print|Cookie settings)$',re.I)
NAV_LABELS={'홈','메인','메뉴','뉴스','소개','공지사항','고객센터','찾아오시는 길','이용안내','페이스북','트위터','카카오톡'}
UI_FRAGMENT=re.compile(r'^(?:HOME|Home|Sitemap|패밀리\s*사이트|모바일\s*검색\s*모바일\s*메뉴열기|닫기/열기|(?:블로그|페이스북|트위터|카카오톡)\s*\(새창\)|복사\s*프린트하기["\);]*|.{0,70}오신\s*것을\s*환영합니다\.?|메뉴\s*이동[;\)]*)$')


def structural_nonbody(text):
    value=text.strip()
    if re.fullmatch(r'[-*+]\s*\[[^\]\n]+\]\((?:/|#)[^\n)]*\)',value):return True
    if re.fullmatch(r'[^\n.!?。]{1,80}정보를\s+[^\n0-9]{1,240}(?:보여주는|제공하는)\s*표[.。]?',value):return True
    # Standalone nominal captions/list labels, not full predicates containing
    # the same nouns. Never remove words from a factual sentence.
    if re.fullmatch(r'[^.!?。\n]{1,70}(?:의\s*(?:구조|모습|사진|이미지)|(?:와|과)\s*연관된\s*캐릭터|캐릭터\s*목록)[.。]?',value):return True
    if re.fullmatch(r'#{1,6}\s+[^\n]+',value):return True
    if re.fullmatch(r'(?:비상업적\s*용도|Non-commercial use)[^\n]{0,100}\bDMCA\b[^\n]*',value,re.I):return True
    # Explicit field syntax only: words in normal prose are not UI metadata.
    if re.fullmatch(r'(?:[-*+]\s*)?\*\*(?:주제어|저작권|미디어\s*ID|작성자|등록일)\*\*\s*[^\n]{0,200}',value):return True
    if re.fullmatch(r'#{1,6}\s*\[(?:블로그|카테고리\s*이동)\]\([^\n)]*\)(?:\s*\[[^\n]*\]\([^\n)]*\))?',value):return True
    if re.fullmatch(r'=+\s*[^=\n]+\s*=+',value):return True
    if re.fullmatch(r'!\[[^\]]*\]\([^\n]+\)|!\[\[[^\n]+\]\([^\n]+\)',value):return True
    if re.fullmatch(r'(?:함께\s*읽을\s*기사|추천\s*(?:기사|뉴스)|관련\s*(?:기사\s*보기|뉴스\s*더보기)|많이\s*본\s*뉴스|Related articles|Recommended stories)',value,re.I):return True
    if re.fullmatch(r'(?:!\[[^\]]*\]\([^\n]*?\)\s*)?이\s*누리집은\s*대한민국\s*공식\s*전자정부\s*누리집입니다[.!。]?',value):return True
    if re.fullmatch(r'[-*+]\s*\[[^\]]+\]\(#[^\n]*\)',value):return True
    return False


def has_explanatory_body(text):
    """Availability diagnostic, not an evidence eligibility/truth decision."""
    for run in content_runs(text):
        for sentence in re.split(r'(?<=[.!?。])\s+|\n+',run):
            if len(sentence)<16 or navigation_only(sentence):continue
            if re.search(r'(?:이다|입니다|한다|합니다|된다|됩니다|있다|있습니다|없다|없습니다)[.!。]?$',sentence):return True
            if re.search(r'\b(?:is|are|was|were|belongs?|consists?)\b.+[.!]$',sentence,re.I):return True
    return False


def navigation_only(text):
    value=text.strip()
    if structural_nonbody(value):return True
    # Markdown anchor wrappers can surround the exact UI label.
    value=re.sub(r'^\[([^]\n]+)\]\([^\n)]*\)$',r'\1',value)
    value=re.sub(r'^[-*+]\s+','',value).strip()
    if UI_FRAGMENT.fullmatch(value):return True
    labels=re.sub(r'\[([^]\n]+)\]\([^\n)]*\)',r'\1',value)
    parts=[p.strip() for p in re.split(r'\s*[|›>·]\s*',labels)]
    if len(parts)>=2 and all(p in NAV_LABELS or UI_LINE.fullmatch(p) for p in parts):return True
    return bool(UI_LINE.fullmatch(value) or (value and not JUMP_PREFIX.sub('',value).strip())
        or re.match(r'^(?:©|Copyright\s|All rights reserved\b)',value,re.I))


def navigation_cluster_lines(text):
    """Short link-label clusters require an explicit UI anchor, not a topic list."""
    lines=text.splitlines();removed=set();cluster=[]
    def flush(next_prose=False):
        if len(cluster)>=4 and any(navigation_only(lines[i]) or NAVIGATION.fullmatch(lines[i].strip()) for i in cluster):
            keep=cluster[-1] if next_prose and not navigation_only(lines[cluster[-1]]) else None
            removed.update(i for i in cluster if i!=keep)
        cluster.clear()
    for i,line in enumerate(lines):
        s=line.strip()
        fragment=bool(s and not s.startswith('|') and (navigation_only(s) or
            (len(s)<=70 and not re.search(r'[.!?。]$|(?:니다|이다|한다|된다|있다|없다)\b',s))))
        if fragment:cluster.append(i)
        else:flush(next_prose=bool(s and not s.startswith('|')))
    flush()
    return removed


def table_segments(text):
    """Partition contiguous pipe-table and prose spans; never join distant rows."""
    rows=[];start=0;offset=0;previous=None
    for line in text.splitlines(keepends=True):
        table=line.lstrip().startswith('|')
        if previous is not None and table!=previous:
            if text[start:offset].strip():rows.append((text[start:offset].strip(),previous))
            start=offset
        previous=table;offset+=len(line)
    if text[start:].strip():rows.append((text[start:].strip(),bool(previous)))
    return rows


def valid_markdown_table(text, *, allow_blank_corner=False):
    """Conservative rectangular tables only. No missing header/merged cell repair."""
    lines=[line.strip() for line in text.strip().splitlines() if line.strip()]
    if len(lines)<3 or not all(line.startswith('|') and line.endswith('|') for line in lines):return False
    cells=[line[1:-1].split('|') for line in lines]
    width=len(cells[0])
    if not 2<=width<=12 or any(len(row)!=width for row in cells):return False
    if not all(re.fullmatch(r'\s*:?-{3,}:?\s*',cell) for cell in cells[1]):return False
    header=cells[0][1:] if allow_blank_corner and not cells[0][0].strip() else cells[0]
    if any(not cell.strip() for row in [header,*cells[2:]] for cell in row):return False
    if any(not re.search(r'[가-힣A-Za-z]',cell) for cell in header):return False
    if re.search(r'<(?:table|tr|td|th)\b|rowspan|colspan',text,re.I):return False
    return True


def valid_key_value_table(text):
    """Original technical field/value rows, not an inferred missing header.

    Eligible for relevance selection only. Automatic table NLI remains held.
    Reject numeric keys, duplicates, empty/merged cells and ragged rows.
    """
    lines=[line.strip() for line in text.strip().splitlines() if line.strip()]
    if not 3 <= len(lines) <= 30 or re.search(r'<(?:table|tr|td|th)\b|rowspan|colspan',text,re.I):
        return False
    if not all(line.startswith('|') and line.endswith('|') for line in lines):return False
    rows=[[cell.strip() for cell in line[1:-1].split('|')] for line in lines]
    if any(len(row)!=2 or not all(row) for row in rows):return False
    # Validate visible field labels, preserving original link wrappers in output.
    keys=[re.sub(r'^\[([^]\n]+)\]\([^\n]+\)$',r'\1',row[0]).casefold() for row in rows]
    return len(set(keys))==len(keys) and all(re.fullmatch(r'[A-Za-z_][A-Za-z0-9 _/-]{0,39}',key) for key in keys)

NAVIGATION = re.compile(
    r'^(?:본문으로 이동|검색|목차|외관|도구|새 주제|다른 프로젝트|'
    r'책 만들기|PDF로 다운로드|인쇄용 판|위키데이터 항목|'
    r'위키미디어 공용|전거 통제.*|.*위키데이터에서 편집하기.*|'
    r'위키데이터 속성 P\d+을 사용하는 문서|'
    r'위키데이터 속성 P\d+를 사용하는 문서|'
    r'[+*#]\s*\d+(?:\.\d+)*\s+[^.!?。]{1,90})$')


def content_runs(text):
    """Return contiguous verbatim spans separated by removed UI/navigation lines."""
    runs=[]; start=None; offset=0; in_contents=False
    clustered=navigation_cluster_lines(text)
    for line_index,line in enumerate(text.splitlines(keepends=True)):
        stripped=line.strip()
        prefix=JUMP_PREFIX.match(line)
        prefix_end=prefix.end() if prefix else 0
        # Navigation prefix and body on one line: retain the exact body suffix.
        if prefix_end and line[prefix_end:].strip():
            if start is not None and text[start:offset].strip():runs.append(text[start:offset].strip())
            start=offset+prefix_end
            stripped=line[prefix_end:].strip()
        # Wiki footer categories/authority identifiers are discovery metadata,
        # not prose. Stop here instead of passing date-bearing categories on.
        if re.match(r'^(?:원본 주소|숨은 분류:)',stripped):
            if start is not None and text[start:offset].strip():
                runs.append(text[start:offset].strip())
            return runs
        if stripped=='목차':
            in_contents=True
        elif not stripped or (in_contents and not re.match(r'^[+*#\s]*\d+(?:\.\d+)*\s+',stripped)):
            in_contents=False
        if line_index in clustered or navigation_only(stripped) or NAVIGATION.fullmatch(stripped) or (in_contents and re.fullmatch(r'[+*#\s]*\d+(?:\.\d+)*\s+[^.!?。]{1,90}',stripped)):
            if start is not None and text[start:offset].strip():
                runs.append(text[start:offset].strip())
            start=None
        elif start is None:
            start=offset
        offset+=len(line)
    if start is not None and text[start:].strip():
        runs.append(text[start:].strip())
    return runs
