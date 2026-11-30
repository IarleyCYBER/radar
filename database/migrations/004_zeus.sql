-- ZEUS RADAR INTELIGENTE — migração 004 (somente aditiva: nenhuma tabela ou dado existente é removido).

UPDATE plans SET name = 'ZEUS RADAR PRO' WHERE code = 'AD_RADAR_PRO';
UPDATE data_sources SET name = 'Rastreamento ZEUS RADAR (UTMs e cliques)' WHERE code = 'tracker';
INSERT INTO data_sources (code, name, kind, status, quality_weight, realtime, notes) VALUES
('mercadopago', 'Mercado Pago (assinaturas do ZEUS)', 'billing', 'pending_credentials', 1.0, 1,
 'Conta recebedora do proprietário. Requer MP_ACCESS_TOKEN e MP_WEBHOOK_SECRET no servidor.')
ON CONFLICT (code) DO NOTHING;

-- Estado detalhado das conexões de checkout
ALTER TABLE connector_credentials ADD COLUMN last_event_at TEXT;
ALTER TABLE connector_credentials ADD COLUMN last_error_kind TEXT;
ALTER TABLE connector_credentials ADD COLUMN last_error_at TEXT;
ALTER TABLE connector_credentials ADD COLUMN events_ok INTEGER NOT NULL DEFAULT 0;
ALTER TABLE connector_credentials ADD COLUMN events_duplicate INTEGER NOT NULL DEFAULT 0;
ALTER TABLE connector_credentials ADD COLUMN events_invalid INTEGER NOT NULL DEFAULT 0;

-- Registro de todos os eventos de checkout recebidos (auditoria, idempotência, reenvios)
CREATE TABLE IF NOT EXISTS checkout_events (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL,
  platform TEXT NOT NULL,
  credential_id TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  event_type TEXT,
  status TEXT NOT NULL,
  error TEXT,
  order_external_id TEXT,
  received_at TEXT NOT NULL,
  UNIQUE (credential_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS idx_checkout_events_org ON checkout_events(org_id, received_at);

-- ===================== Agentes (área privada do proprietário) =====================
CREATE TABLE IF NOT EXISTS agents (
  code TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  role TEXT NOT NULL,
  description TEXT NOT NULL,
  team TEXT NOT NULL,
  status TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  priority INTEGER NOT NULL DEFAULT 5,
  interval_minutes INTEGER NOT NULL,
  current_task_id TEXT,
  current_step TEXT,
  progress DOUBLE PRECISION NOT NULL DEFAULT 0,
  status_reason TEXT,
  last_heartbeat_at TEXT,
  last_started_at TEXT,
  last_finished_at TEXT,
  last_result TEXT,
  last_error TEXT,
  tasks_done INTEGER NOT NULL DEFAULT 0,
  tasks_failed INTEGER NOT NULL DEFAULT 0,
  total_ms INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_tasks (
  id TEXT PRIMARY KEY,
  agent_code TEXT NOT NULL REFERENCES agents(code),
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  status TEXT NOT NULL,
  priority INTEGER NOT NULL DEFAULT 5,
  params_json TEXT NOT NULL,
  progress DOUBLE PRECISION NOT NULL DEFAULT 0,
  step TEXT,
  result_json TEXT,
  error TEXT,
  parent_id TEXT,
  origin_agent TEXT,
  created_by TEXT NOT NULL,
  dedupe_key TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 3,
  run_after TEXT NOT NULL,
  claimed_by TEXT,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT,
  duration_ms INTEGER
);
CREATE INDEX IF NOT EXISTS idx_agent_tasks_queue ON agent_tasks(status, run_after, priority);
CREATE INDEX IF NOT EXISTS idx_agent_tasks_agent ON agent_tasks(agent_code, created_at);
CREATE INDEX IF NOT EXISTS idx_agent_tasks_dedupe ON agent_tasks(dedupe_key, status);

CREATE TABLE IF NOT EXISTS agent_events (
  id TEXT PRIMARY KEY,
  agent_code TEXT NOT NULL,
  task_id TEXT,
  kind TEXT NOT NULL,
  message TEXT NOT NULL,
  to_agent TEXT,
  data_json TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_events_agent ON agent_events(agent_code, id);

CREATE TABLE IF NOT EXISTS incidents (
  id TEXT PRIMARY KEY,
  fingerprint TEXT NOT NULL UNIQUE,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  severity TEXT NOT NULL,
  risk_level INTEGER NOT NULL,
  status TEXT NOT NULL,
  occurrences INTEGER NOT NULL DEFAULT 1,
  sample TEXT,
  diagnosis TEXT,
  playbook TEXT,
  resolution TEXT,
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status, last_seen);

CREATE TABLE IF NOT EXISTS fix_actions (
  id TEXT PRIMARY KEY,
  incident_id TEXT,
  level INTEGER NOT NULL,
  playbook TEXT NOT NULL,
  description TEXT NOT NULL,
  status TEXT NOT NULL,
  before_json TEXT,
  after_json TEXT,
  review_json TEXT,
  test_json TEXT,
  branch TEXT,
  patch TEXT,
  requested_by TEXT NOT NULL,
  decided_by TEXT,
  decided_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fix_actions_status ON fix_actions(status, created_at);

CREATE TABLE IF NOT EXISTS worker_heartbeats (
  worker_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  host TEXT,
  pid INTEGER,
  started_at TEXT NOT NULL,
  last_beat_at TEXT NOT NULL,
  info_json TEXT
);

CREATE TABLE IF NOT EXISTS agent_reports (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  summary_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
