"""Publication time and editable responses for Community polls."""
import json
import time

VOTE_LOCK_SECONDS = 3600


def publication_time(previous, public, enabled):
    if previous:
        published = previous.get('published_at')
        if published is None:
            return 1  # Polls from older releases were already live.
    else:
        published = 0
    return published or (time.time() if public and enabled else 0)


def mark_public_polls(connection, pid, snapshot):
    if 'community' in snapshot.get('hiddenSections', []):
        return
    connection.execute('CREATE TABLE IF NOT EXISTS community_config(pid TEXT PRIMARY KEY, data TEXT NOT NULL)')
    row = connection.execute('SELECT data FROM community_config WHERE pid=?', (pid,)).fetchone()
    if not row:
        return
    cfg = json.loads(row[0])
    pending = [poll for poll in cfg.get('polls', []) if poll.get('published_at') == 0]
    if cfg.get('enabled') and pending:
        now = time.time()
        for poll in pending:
            poll['published_at'] = now
        connection.execute('UPDATE community_config SET data=? WHERE pid=?', (json.dumps(cfg), pid))


def editable_after(poll):
    published = poll.get('published_at')
    return (published + VOTE_LOCK_SECONDS) if published else 0
