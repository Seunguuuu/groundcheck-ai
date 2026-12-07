"""Delivery is distinct from verification; drafts never improve verdict metrics."""
from app.services.verdict_provenance import completion_kind
def valid_unverified_draft(item):
    return (isinstance(item,dict) and item.get('status')=='unverified'
        and item.get('origin')=='llm_prior_knowledge'
        and item.get('included_in_verification') is False and item.get('usable_as_evidence') is False
        and isinstance(item.get('text'),str) and bool(item['text'].strip()))


def response_delivery(status, answer, verdicts, coverage):
    fact=bool(answer and answer.strip() and verdicts and status in {'completed','needs_review'})
    draft=status=='no_claims' and not verdicts and valid_unverified_draft(coverage.get('reference_explanation'))
    provisional=bool(coverage.get('web_corroboration',{}).get('requires_human_review'))
    completed_as = completion_kind(status, verdicts, coverage)
    return {'kind':'provisional_web_answer' if fact and provisional and status=='needs_review' else
            'verification_answer' if fact else 'unverified_draft' if draft else 'no_answer',
        'response_available':bool(fact or draft),'fact_answer_available':fact,
        'unverified_draft_available':bool(draft),'automatic_verification_completed':fact and completed_as=='automatic_verified',
        'web_corroboration_requires_review':provisional and status=='needs_review',
        'source_consistency_is_factual_truth':False,
        'partial_fact_answer_available':fact and status=='needs_review' and (coverage.get('question_conclusion') or {}).get('status')=='partial_supported',
        'draft_included_in_verification':False,'draft_included_in_generated_answer_count':False}
