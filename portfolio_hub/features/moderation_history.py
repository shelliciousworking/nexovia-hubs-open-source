"""Account-linked moderation records, without returning retained report evidence."""
from contextlib import closing

from .text_search import Search
from flask import abort, render_template, request

from .account_directory import search_accounts


# Fixed table/column names. Values from the request are always bound separately.
RECORDS = (
    ('Account reports', 'account_reports', "reporter||' / '||target", "'Filed'", 'target=? OR reporter=?'),
    ('Sensitive post reports', 'sensitive_post_reports', 'post', "'Filed'", 'reporter=?'),
    ('Chat reports', 'message_reports', 'id', "CASE WHEN resolved=1 THEN 'Closed' ELSE 'Open' END", 'reporter=? OR sender=?'),
    ('Content reports', 'moderation_cases', 'id', "CASE WHEN resolved=1 THEN 'Closed' ELSE 'Open' END",
     'reporter=? OR portfolio IN (SELECT pid FROM portfolio_owners WHERE kid=?)'),
    ('Support and applications', 'support_requests', 'id', 'status', 'actor=? OR id IN (SELECT id FROM creator_application_contacts WHERE invitation=?)'),
    ('Bug reports', 'bug_reports', 'id', 'status', 'actor=?'),
    ('Account appeals', 'ban_appeals', 'kid', 'status', 'kid=?'),
    ('Sign-in incidents', 'auth_incidents', 'kid', "CASE WHEN resolved=1 THEN 'Closed' ELSE 'Open' END", 'kid=?'),
    ('Professional verification', 'professional_profiles', 'profession', 'status', 'kid=?'),
    ('Creator verification', 'creator_qualification', 'kid', 'state', 'kid=?'),
    ('Sale listings', 'sale_listings', 'id', "CASE WHEN active=1 THEN 'Active' ELSE 'Inactive' END", 'seller=?'),
    ('Offer publication reviews', 'offer_publication_reviews', "kind||' / '||item", 'status',
     "(kind='listing' AND item IN (SELECT CAST(id AS TEXT) FROM sale_listings WHERE seller=?)) OR "
     "(kind='commission' AND item IN (SELECT pid FROM portfolio_owners WHERE kid=?))"),
    ('External sales proof', 'external_sales_claims', 'id', 'status', 'seller=?'),
    ('Payment link reviews', 'seller_checkouts', 'kind', 'state', 'seller=?'),
    ('Customer review reports', 'sale_review_reports', 'id', "CASE WHEN resolution='' THEN 'Open' ELSE 'Closed' END",
     'enquiry IN (SELECT id FROM sale_enquiries WHERE seller=? OR buyer=?)'),
    ('Showcase requests', 'showcase', 'pid', 'status', 'pid IN (SELECT pid FROM portfolio_owners WHERE kid=?)'),
    ('FTC awards', 'ftc_awards', 'id', 'status', 'pid IN (SELECT pid FROM portfolio_owners WHERE kid=?)'),
    ('Publication language reviews', 'language_requests', 'pid', 'status', 'actor=?'),
    ('Public website reviews', 'website_reviews', 'kid', 'status', 'kid=?'),
    ('School registrations', 'school_applications', 'school', 'status', 'person=?'),
)


# Indexed references where possible. Text matching covers public metadata and
# request subjects without searching private messages, attachments or evidence.
LOOKUP_FIELDS = {
    'moderation_cases': ('id', 'portfolio', 'reporter'),
    'message_reports': ('id', 'message', 'sender', 'reporter'),
    'account_reports': ('target', 'reporter'),
    'bug_reports': ('id', 'actor', 'subject'),
    'support_requests': ('id', 'actor', 'subject'),
    'language_requests': ('pid', 'actor', 'version'),
    'website_reviews': ('kid',),
    'professional_profiles': ('kid', 'profession'),
    'creator_qualification': ('kid',),
    'sale_listings': ('id', 'seller'),
    'offer_publication_reviews': ('item', 'kind'),
    'external_sales_claims': ('id', 'seller'),
    'seller_checkouts': ('kind', 'seller'),
    'sale_review_reports': ('id', 'enquiry'),
    'showcase': ('pid',),
    'ftc_awards': ('id', 'pid'),
    'school_applications': ('school', 'person'),
    'sensitive_post_reports': ('post', 'reporter'),
    'ban_appeals': ('kid',),
    'auth_incidents': ('kid',),
}
OWNER_ONLY = {'support_requests', 'ban_appeals', 'auth_incidents'}


def register(app, db, management_actor, access_tables):
    @app.get('/management/account-history')
    def moderation_account_history():
        query = request.args.get('q', '').strip()[:100]
        account = request.args.get('account', '').strip()[:100]
        matches = []
        groups = []
        with closing(db()) as connection, connection:
            actor = management_actor(connection)
            access_tables(connection)
            if query:
                matches = [(kid, name, username) for kid, name, username, _, manager in search_accounts(connection, query)
                           if actor=='owner' or not manager]
                from . import readers, browsing_profiles
                readers.tables(connection)
                browsing_profiles.tables(connection)
                pattern = '%' + query.lower().replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'
                reader_rows=connection.execute(
                    """SELECT a.id,COALESCE(NULLIF(p.name,''),'Browsing account') FROM reader_accounts a
                       LEFT JOIN reader_profiles p ON p.kid=a.id WHERE a.id=? OR lower(p.name) LIKE ? ESCAPE '!'
                       ORDER BY a.created DESC LIMIT 50""", (query, pattern)).fetchall()
                search=Search(query)
                if search.flexible and len(reader_rows)<50:
                    readers_by_name=connection.execute("""SELECT a.id,p.name FROM reader_accounts a
                        JOIN reader_profiles p ON p.kid=a.id WHERE p.name!='' ORDER BY a.created DESC LIMIT 1000""")
                    reader_rows=search.supplement(reader_rows,readers_by_name,lambda r:(r[1],r[0]),50)
                matches.extend((kid,name,'') for kid,name in reader_rows)
            if account:
                if actor!='owner' and (account=='owner' or connection.execute(
                        'SELECT 1 FROM managers WHERE kid=?', (account,)).fetchone()):
                    abort(403)
            if account or query:
                available = {name for name, in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                dependencies = {'support_requests': 'creator_application_contacts', 'sale_review_reports': 'sale_enquiries'}
                for label, table, ref, status, where in RECORDS:
                    if table not in available or (not account and actor != 'owner' and table in OWNER_ONLY):
                        continue
                    if account and 'portfolio_owners' in where and 'portfolio_owners' not in available:
                        continue
                    if table == 'support_requests' and dependencies[table] not in available:
                        where = 'actor=?'
                    elif table in dependencies and dependencies[table] not in available:
                        continue
                    if account:
                        values = (account,) * where.count('?')
                    else:
                        fields = LOOKUP_FIELDS[table]
                        where = ' OR '.join(f"lower(CAST({field} AS TEXT)) LIKE ? ESCAPE '!'" for field in fields)
                        values = (pattern,) * len(fields)
                    rows = connection.execute(f'SELECT {ref}, {status} FROM {table} WHERE {where} LIMIT 51',
                                              values).fetchall()
                    if not account and search.flexible and len(rows)<50:
                        names=[field for field in fields if field in ('subject','profession','kind','school','person')]
                        if names:
                            columns=','.join(names)
                            candidates=connection.execute(f'SELECT {ref},{status},{columns} FROM {table} LIMIT 300')
                            extra=search.ranked(candidates,lambda row:(' '.join(str(v or '') for v in row[2:]),))
                            rows.extend((row[0],row[1]) for row in extra if (row[0],row[1]) not in rows)
                    if rows:
                        groups.append((label, rows[:50], len(rows)>50))
        return render_template('moderation_history.html', title='Search report history', query=query,
                               account=account, matches=matches, groups=groups)
