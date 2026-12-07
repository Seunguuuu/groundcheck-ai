"""Read-only, source-linked view; never modifies scores, labels or routing."""
from app.services.completion_policy import source_tier
from app.services.evidence_trace import valid_input_snapshot


def answer_presentation(answer,verdicts,coverage):
    sources=[];pending=[];review_support=[]
    polarity=coverage.get('polarity_audit') or {}
    policy_hold=(coverage.get('web_corroboration') or {}).get('requires_human_review')
    retrieval_conflict=any(r.get('status')=='conflict' for key in ('retrieval','supplemental_research') for r in coverage.get(key,[]))
    conflict=retrieval_conflict or any(v.get('verification_method')=='conflicting_evidence' for v in verdicts)
    excluded={f.get('claim') for f in (coverage.get('answer_quality') or {}).get('findings',[]) if isinstance(f,dict)}
    for v in verdicts:
        claim=v.get('claim'); e=v.get('evidence') or {}; quote=e.get('text');url=e.get('source_url')
        if not claim or claim not in answer or v.get('human_reviewed') or v.get('human_decision'):continue
        accepted=(not (retrieval_conflict or policy_hold) and not any(claim in item for item in coverage.get('scope_issues',[]))
            and claim not in excluded and v.get('label')=='supported' and v.get('verification_method')=='nli'
            and v.get('confidence',0)>=.8 and quote and url and source_tier(e)>=1 and
            any(not r.get('held') and r.get('evidence_id')==e.get('id') and valid_input_snapshot(s:=r.get('input_snapshot'))
                    and s['premise']==quote and s['hypothesis']==claim and
                    (r.get('raw_prediction') or {}).get('label')=='supported' and
                    (r.get('raw_prediction') or {}).get('confidence',0)>=.8 for r in v.get('relation_checks',[])))
        if accepted:sources.append({'claim':claim,'source_url':url,'quote':quote})
        elif v.get('label')!='refuted':pending.append(claim)
        if (retrieval_conflict or policy_hold or v.get('verification_method')!='insufficient_evidence'
                or claim in excluded or any(claim in item for item in coverage.get('scope_issues',[]))):
            continue
        compared={(c.get('evidence') or {}).get('id'):c['evidence']
                  for c in v.get('comparison_items',[]) if c.get('evidence')}
        for row in v.get('relation_checks',[]):
            item=compared.get(row.get('evidence_id'),{})
            raw=row.get('raw_prediction') or {}
            confidence=raw.get('confidence')
            snap=row.get('input_snapshot')
            if (row.get('evidence_role')=='direct_support' and row.get('usable_support') is True and not row.get('held')
                    and item.get('source_url') and source_tier(item)>=1
                    and valid_input_snapshot(snap) and snap['premise']==item.get('text') and snap['hypothesis']==claim
                    and raw.get('label')=='supported' and not raw.get('requires_review')
                    and type(confidence) in (int,float) and .8<=confidence<=1):
                review_support.append({'claim':claim,'source_url':item['source_url'],'quote':item['text']})
                break
    direction=polarity.get('verified_direct_answer')
    conclusion=None
    if (not conflict and not policy_hold and polarity.get('status')=='confirmed_relation' and
            polarity.get('requires_review') is False and direction in {'yes','no'} and polarity.get('proposition')):
        taxonomy=polarity.get('taxonomic_exclusion_proof') or {}
        if taxonomy.get('method')=='same-backbone-class-exclusion-v134' and taxonomy.get('changes_body_verdicts') is False:
            conclusion={'direction':direction,'proposition':polarity['proposition'],'method':'taxonomic_comparison',
                        'source_url':taxonomy['source_url']}
        elif not polarity.get('confirmation_method') and not polarity.get('statute_scope_proof'):
            expected='refuted' if direction=='no' else 'supported'
            row=next((r for r in polarity.get('comparisons',[]) if valid_input_snapshot(s:=r.get('input_snapshot'))
                and s['hypothesis']==polarity['proposition'] and r.get('raw_prediction',{}).get('label')==expected
                and r['raw_prediction'].get('confidence',0)>=.8 and not r['raw_prediction'].get('requires_review')
                and r.get('explicit_rebuttal_condition') and r.get('explicit_predicate_polarity_consistent')),None)
            if row:conclusion={'direction':direction,'proposition':polarity['proposition'],'method':'direct_nli',
                               'source_url':row.get('source_url')}
    recovery=coverage.get('answer_recovery') or {}
    partial=recovery.get('method')=='intent-conflict-partial-v143' and recovery.get('requires_review') is True
    return {'method':'split-answer-evidence-v135','supported':sources[:12],
            **({'review_direct_support':review_support[:12]} if review_support else {}),
            **({'recovered_quote':recovery} if recovery.get('requires_review') is True and recovery.get('quote')==answer else {}),
            **({'intent_partial_answer':recovery} if partial else {}),
            'pending_claims':list(dict.fromkeys(pending))[:12],'question_conclusion':conclusion,
            'source_policy_review':bool(policy_hold),'conflict_review':conflict,'changes_completion_policy':False}
