from scripts.prepare_random100_review import extract_candidates


def test_raw_candidate_selection_includes_nonwinning_predictions():
    result={'revision_history':[{'iteration':0,'verdicts':[{'claim':'주장','label':'neutral',
      'relation_checks':[{'evidence_id':'1','raw_prediction':{'probabilities':{'supported':.9,'refuted':.05,'neutral':.05}}},
                         {'evidence_id':'2','raw_prediction':{'probabilities':{'supported':.1,'refuted':.8,'neutral':.1}}}],
      'comparison_items':[{'evidence':{'id':'1','text':'근거1'}},{'evidence':{'id':'2','text':'근거2'}}]}]}]}
    rows=extract_candidates(result)
    assert len(rows)==2
    assert rows[1]['prediction']['probabilities']['refuted']==.8
    assert rows[1]['policy_label']=='neutral'


def test_missing_raw_or_input_limit_never_creates_fake_pairs():
    assert extract_candidates({'answer':'보류'})==[]
    result={'revision_history':[{'verdicts':[{'claim':'주장','relation_checks':[],
                  'comparison_items':[{'evidence':{'id':'1','text':'원문'}}]}]}]}
    assert extract_candidates(result)==[]
