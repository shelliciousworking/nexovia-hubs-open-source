"""Bounded account directory queries for authorized callers."""


from .text_search import Search


def search_accounts(c, query, active_only=False, exclude=''):
    c.execute('CREATE TABLE IF NOT EXISTS account_overrides (kid TEXT PRIMARY KEY,data TEXT NOT NULL)')
    terms = query.strip().casefold()[:100].split()
    if not terms and active_only:
        return []
    sql = """SELECT k.id,COALESCE(k.display,k.label),COALESCE(a.username,''),
        o.data,m.kid FROM access_keys k LEFT JOIN account_credentials a ON a.kid=k.id
        LEFT JOIN account_overrides o ON o.kid=k.id LEFT JOIN managers m ON m.kid=k.id"""
    conditions = ['k.id!=?']
    params = [exclude]
    if active_only:
        conditions.append("k.status='active' AND k.display!=''")
    where = ' WHERE ' + ' AND '.join(conditions)
    exact = c.execute(sql + where + ' AND k.id=?', (*params, terms[0])).fetchone() if len(terms) == 1 else None
    if exact:
        return [exact]
    eligible=where
    if terms:
        c.create_function('account_casefold', 1, str.casefold, deterministic=True)
        for word in terms:
            where += " AND instr(account_casefold(k.id||' '||COALESCE(k.display,k.label)||' '||COALESCE(a.username,'')),?)>0"
            params.append(word)
    rows=c.execute(sql + where + ' ORDER BY k.created DESC LIMIT 100', params).fetchall()
    search=Search(query)
    if len(rows)>=100 or not search.flexible:
        return rows
    candidates=c.execute(sql+eligible+' ORDER BY k.created DESC LIMIT 1000',(exclude,))
    return search.supplement(rows,candidates,lambda r:((r[1] or '')+' '+r[2],r[0]),100)
