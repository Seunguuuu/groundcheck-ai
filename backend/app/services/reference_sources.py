"""Allowlisted public sources. Keep original text, never generate missing evidence."""
from html.parser import HTMLParser
import re
from typing import Any

from app.schemas import ExternalEvidence
from app.services.retrieval import relevance_score

# A small, explicit vocabulary for bilingual retrieval, not automatic translation.
SUBJECT_ALIASES = {
    "길이": ("length",),
    "태양계": ("Solar System",),
    "시간": ("time",), "질량": ("mass",), "열역학적 온도": ("온도", "thermodynamic temperature"),
    "전류": ("electric current",), "물질량": ("amount of substance",), "광도": ("luminous intensity",),
    "제임스 웹 우주망원경": ("제임스웹 우주망원경", "제임스 웹", "제임스웹", "James Webb Space Telescope", "Webb"),
    "허블 우주망원경": ("허블 우주 망원경", "허블", "Hubble Space Telescope", "Hubble"),
    "명왕성": ("Pluto",),
    "호주": ("오스트레일리아", "Australia"),
    "파리 협정": ("파리협정", "Paris Agreement"),
    "유엔 안전보장이사회": ("유엔 안보리", "UN Security Council", "United Nations Security Council"),
    "달": ("Moon",), "태양": ("Sun",), "지구": ("Earth",),
    "목성": ("Jupiter",), "화성": ("Mars",), "금성": ("Venus",),
    "수성": ("Mercury",), "토성": ("Saturn",), "천왕성": ("Uranus",),
    "해왕성": ("Neptune",), "훈민정음": ("훈민-정음", "Hunminjeongeum"), "한글": ("Hangul",),
    "항생제": ("antibiotics", "antibiotic"), "백신": ("vaccines", "vaccine"),
    "카페인": ("caffeine",), "당뇨병": ("diabetes",), "수면": ("sleep",),
    "운동": ("exercise",), "흡연": ("smoking",), "비타민": ("vitamin",),
}
NASA_PAGES = {
    "제임스 웹 우주망원경": ("mission/webb/orbit/", "Webb Orbit"),
    "허블 우주망원경": ("mission/hubble/overview/about-hubble/", "About Hubble"),
    "명왕성": ("dwarf-planets/pluto/facts/", "Pluto Facts"),
    "달": ("moon/facts/", "Moon Facts"),
    "태양": ("sun/facts/", "Sun Facts"),
    "지구": ("earth/facts/", "Earth Facts"),
    "목성": ("jupiter/jupiter-facts/", "Jupiter Facts"),
    "화성": ("mars/facts/", "Mars Facts"),
    "금성": ("venus/venus-facts/", "Venus Facts"),
    "수성": ("mercury/facts/", "Mercury Facts"),
    "토성": ("saturn/facts/", "Saturn Facts"),
    "천왕성": ("uranus/facts/", "Uranus Facts"),
    "해왕성": ("neptune/facts/", "Neptune Facts"),
}
KOREAN_LANGUAGE_URL = "https://korean.go.kr/front/onlineQna/onlineQnaView.do?mn_id=&pageIndex=1&qna_seq=323250"


def claim_subject(claim: str) -> str:
    # Preserve explicitly known multiword entities; no invented factual answer.
    for canonical, aliases in sorted(SUBJECT_ALIASES.items(), key=lambda pair: -len(pair[0])):
        for name in (canonical, *aliases):
            if re.match(rf"^{re.escape(name)}(?=(?:은|는|이|가|의|을|를|에|\s|[?.,]|$))", claim.strip(), re.I):
                return canonical
    words = re.findall(r"[\w가-힣]+", claim)
    if not words:
        return ""
    marked = re.match(r"^([가-힣A-Za-z0-9][가-힣A-Za-z0-9 _-]{1,60}?)(?:은|는|이|가|의|에는|에서)\s", claim.strip())
    if marked:
        return marked[1].strip()
    return re.sub(r"(에서는|에게서|에서|으로는|로는|이라는|라는|은|는|이|가|을|를|의|에|로)$", "", words[0]) or words[0]


def subject_aliases(claim: str) -> list[str]:
    subject = claim_subject(claim)
    if not subject:
        return []
    if subject in SUBJECT_ALIASES:
        return [subject, *SUBJECT_ALIASES[subject]]
    for korean, aliases in SUBJECT_ALIASES.items():
        if subject.lower() in [a.lower() for a in aliases]:
            return list(dict.fromkeys([subject, korean, *aliases]))
    return [subject]


def attribute_terms(claim: str) -> list[str]:
    terms = []
    if re.search(r"수도|capital", claim, re.I):
        terms += ["수도", "capital"]
    if re.search(r"채택|adopt", claim, re.I):
        terms += ["채택", "adopted"]
    if re.search(r"발효|entry into force|entered into force", claim, re.I):
        terms += ["발효", "entered into force"]
    if re.search(r"만들|구성|재료|성분|compos|made of", claim, re.I):
        terms += ["rock", "rocky", "basalt", "lava", "composition", "hydrogen", "helium", "crust", "mantle", "core", "minerals"]
    if re.search(r"항성|행성|위성|star|planet|satellite", claim, re.I):
        terms += ["항성", "행성", "위성", "star", "planet", "satellite", "moon"]
    if re.search(r"창제|발명", claim):
        terms += ["창제", "발명", "created", "invented"]
    elif re.search(r"반포", claim):
        terms += ["반포", "promulgated", "proclaimed"]
    if re.search(r"평평|둥글|구형|모양|형태", claim):
        terms += ["shape", "sphere", "spherical", "round", "radius", "diameter"]
    if re.search(r"세균|bacter", claim, re.I):
        terms += ["세균", "bacteria", "bacterial"]
    if re.search(r"바이러스|virus|viral", claim, re.I):
        terms += ["바이러스", "virus", "viral"]
    if re.search(r"치료|treat", claim, re.I):
        terms += ["치료", "treat", "treatment"]
    return terms


def reference_query(claim: str) -> str:
    return " ".join([claim, *subject_aliases(claim), *attribute_terms(claim)])


def contains_subject(claim: str, text: str) -> bool:
    for term in subject_aliases(claim):
        suffix = r"(?:에서는|에는|에도|에서|으로|은|는|이|가|의|을|를|에|과|와|로)?" if re.search(r"[가-힣]", term) else ""
        if re.search(rf"(?<![\w가-힣]){re.escape(term)}{suffix}(?=[\W]|$)", text, re.I):
            return True
    return False


def contains_term(term: str, text: str) -> bool:
    if re.search(r"[가-힣]", term):
        return term in text
    # Don't match Moon in honeymoon or Sun in Sunday.
    return bool(re.search(rf"\b{re.escape(term)}(?:s)?\b", text, re.I))


def relation_alignment(claim: str, text: str) -> float:
    """Prefer a subject's defining sentence over incidental mentions of it."""
    if re.search(r"항성|행성|위성|star|planet|satellite", claim, re.I):
        scores = []
        for subject in subject_aliases(claim):
            if re.search(r"[가-힣]", subject):
                continue
            match = re.search(rf"\b{re.escape(subject)}\s+(?:is|was|are)\s+([^.!?]{{0,100}}?)\b(?:star|planet|satellite|giant)\b", text, re.I)
            if match:
                scores.append(.45 / (1 + len(match[1]) / 100))
        return max(scores, default=0.)
    if re.search(r"창제|발명", claim) and re.search(r"(?:창제|발명)(?:한|했|하였|되|하신|하였다)", text):
        return .4
    return 0.


def relation_compatible(claim: str, text: str, publisher: str, kind: str = 'body') -> bool:
    if publisher == 'NASA Science' and re.search(r"항성|행성|위성|star|planet|satellite", claim, re.I):
        return relation_alignment(claim, text) > 0
    if publisher == '국립국어원' and re.search(r"창제|발명", claim):
        return relation_alignment(claim, text) > 0
    if kind == 'abstract' and re.search(r"치료|treat", claim, re.I):
        return bool(re.search(r"\b(?:treat\w*|therap\w*)\b|치료", text, re.I))
    return True


def needs_language_review(claim: str, text: str) -> bool:
    # Live checks exposed confident cross-language errors. Do not silently use
    # English sources to auto-reject a Korean document until this is validated.
    # Link targets are transport metadata, not the language of visible prose.
    # This view is used ONLY for language detection; raw model inputs stay exact.
    visible = re.sub(r'!?\[([^]\n]*)\]\([^\n)]*\)', r'\1', text)
    visible = re.sub(r'https?://[^\s)]+', '', visible)
    korean_claim = len(re.findall(r'[가-힣]', claim))
    korean_text = len(re.findall(r'[가-힣]', visible))
    english_text = len(re.findall(r'[A-Za-z]', visible))
    return korean_claim >= 2 and english_text > max(20, korean_text * 5)


class TextBlocks(HTMLParser):
    """Extract text blocks; skip navigation, scripts, forms and hidden furniture."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, bool]] = []
        self.current: list[str] | None = None
        self.block_depth = 0
        self.blocks: list[str] = []
        self.main_blocks: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"br", "hr", "img", "input", "meta", "link", "source", "wbr", "area", "embed", "param", "col", "base"}:
            if tag == "br" and self.current is not None:
                self.current.append(" ")
            return
        attributes = dict(attrs)
        ui_tokens=set(re.split(r'[\s_-]+',(attributes.get('id','')+' '+attributes.get('class','')).lower()))
        blocked = (tag in {"script", "style", "nav", "header", "footer", "aside", "form", "button", "noscript"}
                   or attributes.get('role','').lower() in {'navigation','banner','contentinfo','search'}
                   or bool(ui_tokens & {'navbar','breadcrumb','breadcrumbs','skiplink','footer','sidebar','share','social'})
                   or "hidden" in attributes or attributes.get("aria-hidden") == "true"
                   or bool(self.stack and self.stack[-1][1]))
        self.stack.append((tag, blocked))
        if not blocked and self.current is None and tag in {"p", "li", "dd"}:
            self.current = []
            self.block_depth = len(self.stack)

    def handle_data(self, text):
        if self.current is not None and self.stack and not self.stack[-1][1]:
            self.current.append(text)

    def handle_endtag(self, tag):
        index = next((i for i in range(len(self.stack)-1, -1, -1) if self.stack[i][0] == tag), None)
        if index is None:
            return
        if self.current is not None and index < self.block_depth:
            value = re.sub(r"\s+", " ", "".join(self.current)).strip()
            if 30 <= len(value) <= 6000:
                self.blocks.append(value)
                if any(t == "main" for t, _ in self.stack):
                    self.main_blocks.append(value)
            self.current = None
        self.stack = self.stack[:index]


def parse_reference_page(html: str, claim: str, title: str, url: str,
                         publisher: str, top_k: int = 1) -> list[ExternalEvidence]:
    parser = TextBlocks()
    parser.feed(html)
    keywords = attribute_terms(claim)
    ranked = []
    for text in dict.fromkeys(parser.main_blocks or parser.blocks):
        if not contains_subject(claim, text):
            continue
        if not relation_compatible(claim, text, publisher):
            continue
        hits = sum(contains_term(term, text) for term in keywords)
        if keywords and not hits:
            continue
        score = min(1., relevance_score(reference_query(claim), text) + min(.24, hits * .12) + relation_alignment(claim, text))
        ranked.append(ExternalEvidence(title=title, url=url, text=text, score=round(score, 4),
                                       source_type="government", publisher=publisher, content_kind="body",
                                       requires_language_review=needs_language_review(claim, text)))
    ranked.sort(key=lambda r: r.score, reverse=True)
    return ranked[:max(0, top_k)]


def academic_query(claim: str) -> str:
    if not re.search(r"[가-힣]", claim):
        # Keep user text literal rather than accepting arbitrary provider query operators.
        words = [word.lower() for word in re.findall(r"[A-Za-z0-9]+", claim)
                 if word.lower() not in {'the', 'a', 'an', 'is', 'are', 'of', 'and', 'or', 'not', 'src', 'ppr', 'treat', 'treats'}]
        return " AND ".join(words[:10])
    mapped = [terms[0] for word, terms in SUBJECT_ALIASES.items()
              if word in claim and word in {"항생제", "백신", "카페인", "당뇨병", "수면", "운동", "흡연", "비타민"}]
    if "바이러스" in claim:
        mapped.append("virus")
    if "세균" in claim:
        mapped.append("bacteria")
    if "감염" in claim:
        mapped.append("infection")
    if "치료" in claim:
        mapped.append("treatment")
    return " AND ".join(mapped)  # Unsupported Korean topics skip; no invented translation.


def parse_europe_pmc(payload: dict[str, Any], claim: str, top_k: int) -> list[ExternalEvidence]:
    rows = []
    for item in payload.get("resultList", {}).get("result", []):
        abstract = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(item.get("abstractText") or ""))).strip()
        identifier = str(item.get("id", ""))
        if (item.get("source") != "MED" or not identifier.isdigit() or len(abstract) < 80
                or item.get("isRetracted") == "Y"
                or "Retracted Publication" in item.get("pubTypeList", {}).get("pubType", [])):
            continue
        rows.append(ExternalEvidence(title=str(item.get("title") or "Europe PMC article"),
            url=f"https://europepmc.org/article/MED/{identifier}", text=abstract,
            score=round(relevance_score(reference_query(claim), abstract), 4),
            source_type="academic", publisher="Europe PMC / "+str(item.get("journalInfo", {}).get("journal", {}).get("title") or "PubMed"),
            published_at=str(item.get("firstPublicationDate") or item.get("pubYear") or "") or None,
            content_kind="abstract", requires_language_review=needs_language_review(claim, abstract)))
    rows.sort(key=lambda row: row.score, reverse=True)
    return rows[:max(0, top_k)]
