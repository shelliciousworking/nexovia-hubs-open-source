CREATE TABLE IF NOT EXISTS chat_filter_terms (term TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS chat_language_state ( kid TEXT PRIMARY KEY, violations BIGINT NOT NULL DEFAULT 0, suspended_until DOUBLE PRECISION, support_count BIGINT NOT NULL DEFAULT 0, support_started DOUBLE PRECISION NOT NULL DEFAULT 0 );
CREATE TABLE IF NOT EXISTS language_attempts(pid TEXT PRIMARY KEY, actor TEXT, version TEXT, hits TEXT, journalist BIGINT);
CREATE TABLE IF NOT EXISTS language_requests(pid TEXT,version TEXT,actor TEXT,kind TEXT,hits TEXT,explanation TEXT,background TEXT,status TEXT,at DOUBLE PRECISION, PRIMARY KEY(pid,version));
CREATE INDEX IF NOT EXISTS language_requests_actor ON language_requests(actor,at);
CREATE TABLE IF NOT EXISTS language_documents(name TEXT PRIMARY KEY,rules TEXT,hits TEXT);
