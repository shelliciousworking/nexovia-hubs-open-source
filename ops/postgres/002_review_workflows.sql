-- Add the reviewed creator, privacy and marketplace workflow tables. Existing data is preserved.

CREATE TABLE IF NOT EXISTS creator_application_contacts ( id TEXT PRIMARY KEY, email TEXT NOT NULL, invitation TEXT, sending DOUBLE PRECISION NOT NULL DEFAULT 0 );
CREATE TABLE IF NOT EXISTS creator_application_verification ( id TEXT PRIMARY KEY, email TEXT NOT NULL, note TEXT NOT NULL, media TEXT NOT NULL, network TEXT NOT NULL, proof TEXT NOT NULL, created DOUBLE PRECISION NOT NULL, attempts BIGINT NOT NULL );
CREATE TABLE IF NOT EXISTS creator_deletion_requests (kid TEXT PRIMARY KEY,due DOUBLE PRECISION NOT NULL,credential TEXT NOT NULL,transfers TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS creator_qualification ( kid TEXT PRIMARY KEY, evidence TEXT NOT NULL, state TEXT NOT NULL, submitted DOUBLE PRECISION NOT NULL, reviewed DOUBLE PRECISION, reviewer TEXT, note TEXT NOT NULL DEFAULT '' );
CREATE TABLE IF NOT EXISTS external_sales_claims ( id TEXT PRIMARY KEY, listing BIGINT NOT NULL, seller TEXT NOT NULL, source TEXT NOT NULL, source_key TEXT NOT NULL, product TEXT NOT NULL, amount BIGINT NOT NULL, status TEXT NOT NULL, submitted DOUBLE PRECISION NOT NULL, reviewed DOUBLE PRECISION, reviewer TEXT, note TEXT NOT NULL DEFAULT '' );
CREATE TABLE IF NOT EXISTS external_sales_evidence (claim TEXT PRIMARY KEY, image BYTEA NOT NULL);
CREATE TABLE IF NOT EXISTS ftc_awards ( id TEXT PRIMARY KEY, pid TEXT NOT NULL, number TEXT NOT NULL, name TEXT NOT NULL, amount BIGINT NOT NULL, evidence TEXT NOT NULL, status TEXT NOT NULL );
CREATE TABLE IF NOT EXISTS ftc_captains (pid TEXT PRIMARY KEY, kid TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS google_creator_signin ( kid TEXT PRIMARY KEY, subject TEXT NOT NULL UNIQUE, credential TEXT NOT NULL );
CREATE TABLE IF NOT EXISTS language_reviews (pid TEXT PRIMARY KEY, version TEXT NOT NULL, approved BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS offer_publication_reviews ( kind TEXT NOT NULL, item TEXT NOT NULL, version TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY(kind,item) );
CREATE TABLE IF NOT EXISTS profile_report_protection (kid TEXT PRIMARY KEY, actor TEXT NOT NULL, expires DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS report_retention (kind TEXT,id TEXT,PRIMARY KEY(kind,id));
CREATE TABLE IF NOT EXISTS report_submit_limits (kind TEXT,actor TEXT,submitted DOUBLE PRECISION,PRIMARY KEY(kind,actor));
CREATE TABLE IF NOT EXISTS sensitive_portfolios (pid TEXT PRIMARY KEY, actor TEXT NOT NULL, marked DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS trusted_creators (kid TEXT PRIMARY KEY, actor TEXT NOT NULL, reviewed DOUBLE PRECISION NOT NULL);
CREATE INDEX IF NOT EXISTS creator_application_email ON creator_application_verification(email,created);
CREATE INDEX IF NOT EXISTS creator_application_network ON creator_application_verification(network,created);
CREATE INDEX IF NOT EXISTS creator_deletion_due ON creator_deletion_requests(due);
CREATE INDEX IF NOT EXISTS creator_qualification_queue ON creator_qualification(state,submitted);
CREATE INDEX IF NOT EXISTS external_sales_listing ON external_sales_claims(listing,status);
CREATE INDEX IF NOT EXISTS ftc_awards_portfolio ON ftc_awards(pid,status);
CREATE UNIQUE INDEX IF NOT EXISTS external_sales_approved_source ON external_sales_claims(source_key) WHERE status='approved';
CREATE UNIQUE INDEX IF NOT EXISTS external_sales_pending_source ON external_sales_claims(listing,source_key) WHERE status='pending';
