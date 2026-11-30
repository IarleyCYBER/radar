-- Migração 003: identificação de visitante (first-party, pseudônima) para modelos de atribuição multi-toque.
ALTER TABLE tracking_sessions ADD COLUMN visitor_id TEXT;
ALTER TABLE orders ADD COLUMN visitor_id TEXT;
CREATE INDEX IF NOT EXISTS idx_sessions_visitor ON tracking_sessions(org_id, visitor_id, created_at);
ALTER TABLE organizations ADD COLUMN attribution_model TEXT NOT NULL DEFAULT 'last_click';
ALTER TABLE organizations ADD COLUMN attribution_window_days INTEGER NOT NULL DEFAULT 7;
ALTER TABLE organizations ADD COLUMN tracking_key TEXT;
