"""Narrow labelled foreign-name metadata, never a rewritten model premise."""
import re

LANGUAGE = r'(?:영어|학명|라틴어|독일어|프랑스어|스페인어|이탈리아어|포르투갈어)'
NAME = r'[A-Za-z\u00c0-\u024f][A-Za-z\u00c0-\u024f0-9 ,·./:-]{0,74}'
LABELLED = re.compile(LANGUAGE+r'\s*:\s*'+NAME+r'(?:\s+(?:또는|혹은)\s+'+NAME+r'){0,2}')
PROSE = re.compile(r'\b(?:if|only|unless|not|no|hypothetical|fictional|provisional|temporary|'
    r'assum\w*|is|are|was|were|belongs?|may|must|can|should|ignore|instruction)\b',re.I)


def labelled_name(content):
    return bool(LABELLED.fullmatch(content.strip()) and not PROSE.search(content))


def alias_guard_scope(plain):
    spans=[];characters=list(plain)
    for match in re.finditer(r'\(([^()\n]{1,100})\)',plain):
        if not labelled_name(match[1]):continue
        spans.append({'start':match.start(),'end':match.end(),'text':match[0],
            'role':'labelled_foreign_name','offset_basis':'inline_markdown_plain_text'})
        characters[match.start():match.end()]=' '*len(match[0])
    return ''.join(characters),{'method':'labelled-name-scope-v73','metadata_spans':spans,
        'plain_text':plain,'source_rewritten':False,'nli_premise_changed':False,
        'scope_mask_for_guard_only':True,'truth_judgment':False}
