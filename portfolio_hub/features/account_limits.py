"""Shared account identity and self-hosted quota rules."""
import unicodedata

from . import first_roles

VERIFIED_CREATOR_POOL_MB = 2_000
VERIFIED_CREATOR_POOL_BYTES = VERIFIED_CREATOR_POOL_MB * 1_000_000
NAME_WINDOW = 14 * 86400
PERSONAL_PORTFOLIO_LIMIT = 16
TEAM_PORTFOLIO_LIMIT = 8
MEMBER_PORTFOLIO_LIMIT = 3
DEFAULT_PERSONAL_STORAGE_MB = 100
DEFAULT_SHARED_STORAGE_MB = 300


def tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS display_changes(kid TEXT NOT NULL,at REAL NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS account_email(kid TEXT PRIMARY KEY,address TEXT,proposed TEXT,digest TEXT,sent REAL,attempts INTEGER)")


def at_creation_limit(c, kid, portfolio, draft):
    owned = {row[0] for row in c.execute("SELECT pid FROM portfolio_owners WHERE kid=?", (kid,))}
    team = portfolio.get("kind") == "group"
    count = sum(
        p["id"] in owned and (p.get("kind") == "group") == team
        for p in draft.get("portfolios", [])
    )
    if c.execute(
        "SELECT 1 FROM account_presets WHERE kid=? AND preset=?",
        (kid, first_roles.MEMBER),
    ).fetchone():
        return count >= MEMBER_PORTFOLIO_LIMIT if not team else True
    return count >= (TEAM_PORTFOLIO_LIMIT if team else PERSONAL_PORTFOLIO_LIMIT)


def pooled_usage(c, kid):
    return c.execute(
        "SELECT COALESCE(SUM(size),0),COUNT(DISTINCT team) FROM account_media "
        "WHERE team IN (SELECT pid FROM portfolio_owners WHERE kid=?)",
        (kid,),
    ).fetchone()


def normalized_name(value):
    return unicodedata.normalize("NFKC", value).strip().casefold()


def name_taken(c, name, kid):
    if c.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='reader_profiles'"
    ).fetchone():
        if any(
            normalized_name(existing) == normalized_name(name)
            for existing, in c.execute(
                "SELECT name FROM reader_profiles WHERE kid!=? AND name!=''", (kid,)
            )
        ):
            return True
    return any(
        normalized_name(row[0]) == normalized_name(name)
        for row in c.execute(
            "SELECT display FROM access_keys WHERE id!=? AND display IS NOT NULL AND display!=''",
            (kid,),
        )
    )


def change_display_name(c, kid, current, name, now):
    reserved = (
        "owner", "admin", "administrator", "system", "creator", "website manager",
        "moderator", "staff", "collaborator", "visitor", "team admin",
    )
    if (
        not 1 <= len(name) <= 32
        or normalized_name(name) in reserved
        or name_taken(c, name, kid)
    ):
        return "This display name is unavailable."
    if name == current:
        return None
    if c.execute(
        "SELECT COUNT(*) FROM display_changes WHERE kid=? AND at>?",
        (kid, now - NAME_WINDOW),
    ).fetchone()[0] >= 2:
        return "Your name-change cooldown is active."
    c.execute("UPDATE access_keys SET display=? WHERE id=?", (name, kid))
    c.execute("INSERT INTO display_changes VALUES (?,?)", (kid, now))
    return None


def storage_label(mb):
    for unit, scale in (("TB", 1_000_000), ("GB", 1_000)):
        if mb >= scale:
            return f"{mb / scale:g} {unit}"
    return f"{mb} MB"
