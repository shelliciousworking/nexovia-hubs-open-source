-- Add the opt-in public website review workflow.
CREATE TABLE IF NOT EXISTS website_reviews (kid TEXT PRIMARY KEY, score BIGINT NOT NULL CHECK (score BETWEEN 0 AND 50), body TEXT NOT NULL, named BIGINT NOT NULL, status TEXT NOT NULL, updated DOUBLE PRECISION NOT NULL, revision BIGINT NOT NULL, reason TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS website_reviews_queue ON website_reviews(status,updated,kid);
ALTER TABLE website_reviews ADD COLUMN IF NOT EXISTS labels BIGINT NOT NULL DEFAULT 0;
