"""Pending counts for queues available to moderation staff."""
from . import offer_review, website_reviews, team_capacity
from .helpdesk import APPLICATIONS, FEEDBACK_QUEUES, ILLEGAL_CONTENT_SUBJECTS, support_tables


OPEN_CASES = {
    'product-photos': ('sale_photos', "status='pending'"),
    'publication-language': ('language_requests', "status='pending'"),
    'platform-inbox': ('moderation_cases', 'resolved=0'),
    'account-moderation': ('account_reports', '1=1'),
    'message-reports': ('message_reports', 'resolved=0'),
    'bug-reports': ('bug_reports', "status IN ('new','reviewing')"),
    'professional-reviews': ('professional_profiles', "status='pending'"),
    'creator-requests': ('creator_qualification', "state='pending'"),
    'showcase-reviews': ('showcase', "status='pending'"),
    'payment-reviews': ('seller_checkouts', "state='pending'"),
    'external-sales': ('external_sales_claims', "status='pending'"),
    'customer-review-reports': ('sale_review_reports', "resolution=''"),
    'ftc-awards': ('ftc_awards', "status='pending'"),
}
OWNER_ONLY = {
    'authentication-activity': ('auth_incidents', 'resolved=0'),
    'ban-appeals': ('ban_appeals', "status='pending'"),
}


def counts(connection, owner, school_approval):
    support_tables(connection)
    subjects=dict(connection.execute("""SELECT subject,COUNT(*) FROM support_requests
        WHERE status='open' GROUP BY subject"""))
    result={key:subjects.get(subject,0) for key,subject in FEEDBACK_QUEUES.items()}
    result['team-limit-requests']=subjects.get(team_capacity.SUBJECT,0)
    website_reviews.tables(connection)
    result['public-website-reviews']=connection.execute("SELECT COUNT(*) FROM website_reviews WHERE status='pending'").fetchone()[0]
    if school_approval or owner:
        result['school-approval']=subjects.get(APPLICATIONS['school'],0)
    if owner:
        illegal=(*ILLEGAL_CONTENT_SUBJECTS.values(),'DMCA removal notice','DMCA counter-notice')
        result['illegal-content-reports']=sum(subjects.get(subject,0) for subject in illegal)
        result['creator-applications']=subjects.get(APPLICATIONS['creator'],0)
        excluded=set(illegal)|set(APPLICATIONS.values())|set(FEEDBACK_QUEUES.values())|{team_capacity.SUBJECT}
        result['support-queue']=sum(amount for subject,amount in subjects.items() if subject not in excluded)
    available={name for name, in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for key,(table,predicate) in (OPEN_CASES | (OWNER_ONLY if owner else {})).items():
        result[key]=connection.execute(f'SELECT COUNT(*) FROM {table} WHERE {predicate}').fetchone()[0] if table in available else 0
    _,offers=offer_review.review_queue(connection)
    result['offer-reviews']=sum(offer['status']=='pending' for offer in offers)
    return result
