"""Verified purchase reviews and their private moderation queue."""
import time


def review_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS sale_review_content (
        enquiry INTEGER PRIMARY KEY, body TEXT NOT NULL, edited REAL NOT NULL,
        hidden INTEGER NOT NULL DEFAULT 0
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS sale_review_reports (
        id INTEGER PRIMARY KEY, enquiry INTEGER NOT NULL, reason TEXT NOT NULL,
        body TEXT NOT NULL, stars INTEGER NOT NULL, version REAL NOT NULL,
        reported REAL NOT NULL, resolution TEXT NOT NULL DEFAULT '',
        UNIQUE(enquiry,version)
    )""")
    c.execute('CREATE INDEX IF NOT EXISTS sale_review_report_queue ON sale_review_reports(resolution,id)')
    c.execute('CREATE TABLE IF NOT EXISTS sale_review_ready (enquiry INTEGER PRIMARY KEY, confirmed REAL NOT NULL)')


def reviews_for_listing(c, listing, seller_view, page):
    return c.execute("""SELECT s.enquiry,s.stars,COALESCE(r.body,''),r.edited,COALESCE(r.hidden,0)
        FROM sale_confirmations s LEFT JOIN sale_review_content r ON r.enquiry=s.enquiry
        WHERE s.listing=? AND s.seller_ok=1 AND s.buyer_ok=1 AND s.stars IS NOT NULL
          AND (? OR COALESCE(r.hidden,0)=0)
        ORDER BY s.enquiry DESC LIMIT 21 OFFSET ?""", (listing, seller_view, page*20)).fetchall()


def review_prompt(c, buyer, login_at):
    if not login_at:
        return None
    row = c.execute("""SELECT e.id,e.title FROM sale_enquiries e
        JOIN sale_confirmations s ON s.enquiry=e.id
        LEFT JOIN sale_review_ready r ON r.enquiry=e.id
        LEFT JOIN sale_review_content v ON v.enquiry=e.id
        WHERE e.buyer=? AND s.seller_ok=1 AND s.buyer_ok=1 AND s.stars IS NULL
          AND COALESCE(v.hidden,0)<>2 AND COALESCE(r.confirmed,0)<=?
        ORDER BY COALESCE(r.confirmed,0) DESC,e.id DESC LIMIT 1""", (buyer, login_at)).fetchone()
    return dict(thread=row[0], title=row[1]) if row else None


def record_ready_review(c, thread):
    c.execute("""INSERT OR IGNORE INTO sale_review_ready
        SELECT enquiry,? FROM sale_confirmations WHERE enquiry=? AND seller_ok=1 AND buyer_ok=1""",
        (time.time(), thread))
