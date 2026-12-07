"""Offline subject/host quality tests. Search matching never labels truth."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
import app.services.tavily_search as tavily
from app.services.classification_relevance import definition_recovery_search
from app.services.passage_quality import content_runs
from app.services.completion_policy import evidence_quality_reason

ROOT=Path(__file__).resolve().parents[2]


def row(url,title,summary='',score=.8):return {'url':url,'title':title,'content':summary,'score':score}


def test_subject_anchor_excludes_comparison_only_pages_before_dns_or_extract(monkeypatch):
    calls=[]
    monkeypatch.setattr(tavily,'public_host',lambda h:calls.append(h) or True)
    data=[row('https://bird.example.org/a','다온 조류 설명','누리의 분류를 소개합니다.',1.)]
    before=deepcopy(data)
    selected,rejected,_=tavily.select_candidates(data,'"가람" 누리 정의 분류 원출처 설명',2)
    assert not selected and rejected and calls==[] and data==before


def test_quoted_subject_own_article_precedes_broad_typed_page(monkeypatch):
    monkeypatch.setattr(tavily,'public_host',lambda h:True)
    data=[row('https://www.nasa.gov/history','장치 역사','옛 가람과 누리의 기록입니다.',.99),
        row('https://reference.example.org/garam','가람 분류 설명','가람은 누리에 속합니다.',.45)]
    selected,_,details=tavily.select_candidates(data,'"가람" 누리 정의 분류 원출처 설명',1)
    assert list(selected)==['https://reference.example.org/garam']
    assert details[0]['discovery_subject_match']=='title' and details[0]['source_type']=='web'


def test_summary_subject_matches_remain_candidates_not_auto_excluded(monkeypatch):
    monkeypatch.setattr(tavily,'public_host',lambda h:True)
    selected,_,details=tavily.select_candidates([
        row('https://reference.example.org/a','분류 설명','가람은 누리가 아닙니다.')],
        '"가람" 누리 정의 분류 설명 본문',1)
    assert selected and details[0]['discovery_subject_match']=='summary'


def test_unquoted_general_search_preserves_existing_behavior(monkeypatch):
    monkeypatch.setattr(tavily,'public_host',lambda h:True)
    selected,_,details=tavily.select_candidates([row('https://reference.example.org/a','누리 설명')],'가람 누리',1)
    assert selected and details[0]['discovery_subject_match']=='unassessed'


def test_subject_boundaries_do_not_match_embedded_other_entity(monkeypatch):
    monkeypatch.setattr(tavily,'public_host',lambda h:True)
    selected,_,_=tavily.select_candidates([row('https://reference.example.org/a','큰가람의 분류')],'"가람" 분류 설명',1)
    assert not selected


def test_www_alias_uses_one_slot_without_rewriting_url_and_checks_original_dns(monkeypatch):
    checked=[];monkeypatch.setattr(tavily,'public_host',lambda h:checked.append(h) or True)
    data=[row('https://www.example.org/a','가람 설명',score=.99),
        row('https://example.org/b','가람 설명',score=.8),row('https://other.net/c','가람 설명',score=.7)]
    selected,rejected,_=tavily.select_candidates(data,'가람 설명',2)
    assert list(selected)==['https://www.example.org/a','https://other.net/c']
    assert checked==['www.example.org','other.net']
    assert any('www' in reason for reason in rejected)


def test_private_dns_is_still_rejected_for_subject_matching_page(monkeypatch):
    monkeypatch.setattr(tavily,'public_host',lambda h:False)
    assert not tavily.select_candidates([row('https://example.org/a','가람')],'"가람" 분류',1)[0]


@pytest.mark.parametrize('text',[
    '가람 정보를 학명, 분류, 이명, 촬영장소, 원출처로 보여주는 표',
    '+ [분류](/reference/category)', '* [위치](#position)'])
def test_table_accessibility_label_and_pure_relative_link_lists_are_not_evidence(text):
    assert content_runs(text)==[] and evidence_quality_reason(text)


@pytest.mark.parametrize('text',[
    '가람의 정보는 전원이 없으면 저장되지 않습니다.',
    '+ [가람](/reference/a)은 누리에 속하는 장치입니다.',
    '| 속성 | 값 |\n| --- | --- |\n| 분류 | 누리 |'])
def test_real_predicates_and_structured_tables_are_preserved(text):
    assert content_runs(text)==[text] and evidence_quality_reason(text) is None


def test_archived_wrong_bird_selection_excluded_by_copied_subject_anchor(monkeypatch):
    monkeypatch.setattr(tavily,'public_host',lambda h:True)
    path=ROOT/'test-results/v54-retest-two-20261107/N001.json'
    before=path.read_bytes();record=json.loads(before);c=record['result']['answer_coverage']
    first=record['result']['revision_history'][0]['answer_coverage']
    req=first['question_plan']['intents'][0]
    plan=definition_recovery_search(record['question'],req,first['retrieval'],'research')
    assert plan['query'].startswith('"박쥐" ') and plan['discovery_subject']=='박쥐'
    manifest=c['supplemental_research'][0]['semantic_relevance']['candidate_manifest']
    selected_urls=c['supplemental_research'][0]['diagnostics']['providers']['tavily']['selected_sources']
    rows=[row(s['url'],next(m['title'] for m in manifest if m['url']==s['url'])) for s in selected_urls]
    # Exact historic search snippets were not saved: this tests saved titles,
    # not a reconstruction of the original full search result selection.
    assert not tavily.select_candidates(rows,plan['query'],2)[0]
    assert all(content_runs(m['text'])==[] for m in manifest[:4])
    assert path.read_bytes()==before
