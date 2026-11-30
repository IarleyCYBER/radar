-- ZEUS RADAR INTELIGENTE — migração 001
-- SQL portátil: executa em SQLite 3.35+ e PostgreSQL 14+.
-- Convenções: ids TEXT (uuid4), datas TEXT ISO-8601 UTC, dinheiro INTEGER em centavos,
-- booleanos INTEGER 0/1, JSON em TEXT. is_demo = 1 marca dados FICTÍCIOS de demonstração.

CREATE TABLE IF NOT EXISTS organizations (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  email TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'user',
  locale TEXT NOT NULL DEFAULT 'pt-BR',
  ui_mode TEXT NOT NULL DEFAULT 'simple',
  onboarding_done INTEGER NOT NULL DEFAULT 0,
  show_demo INTEGER NOT NULL DEFAULT 0,
  token_version INTEGER NOT NULL DEFAULT 0,
  failed_logins INTEGER NOT NULL DEFAULT 0,
  locked_until TEXT,
  terms_version TEXT,
  terms_accepted_at TEXT,
  created_at TEXT NOT NULL,
  deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_users_org ON users(org_id);

CREATE TABLE IF NOT EXISTS consents (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  kind TEXT NOT NULL,
  granted INTEGER NOT NULL,
  version TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_consents_user ON consents(user_id);

CREATE TABLE IF NOT EXISTS password_resets (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  token_hash TEXT NOT NULL UNIQUE,
  expires_at TEXT NOT NULL,
  used_at TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plans (
  id TEXT PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  price_cents INTEGER NOT NULL,
  currency TEXT NOT NULL,
  billing_interval TEXT NOT NULL,
  trial_days INTEGER NOT NULL,
  country TEXT NOT NULL,
  provider_price_id TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subscriptions (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  plan_id TEXT NOT NULL REFERENCES plans(id),
  status TEXT NOT NULL,
  trial_start TEXT,
  trial_end TEXT,
  current_period_start TEXT,
  current_period_end TEXT,
  cancel_at_period_end INTEGER NOT NULL DEFAULT 0,
  canceled_at TEXT,
  billing_authorized_at TEXT,
  provider TEXT,
  provider_customer_id TEXT,
  provider_subscription_id TEXT,
  payment_method_brand TEXT,
  payment_method_last4 TEXT,
  trial_reminder_sent_at TEXT,
  is_test INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_subs_org ON subscriptions(org_id);
CREATE INDEX IF NOT EXISTS idx_subs_provider ON subscriptions(provider, provider_subscription_id);

CREATE TABLE IF NOT EXISTS payments (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  subscription_id TEXT REFERENCES subscriptions(id),
  provider TEXT NOT NULL,
  provider_payment_id TEXT NOT NULL,
  amount_cents INTEGER NOT NULL,
  currency TEXT NOT NULL,
  status TEXT NOT NULL,
  is_test INTEGER NOT NULL DEFAULT 0,
  period_start TEXT,
  period_end TEXT,
  paid_at TEXT,
  created_at TEXT NOT NULL,
  UNIQUE (provider, provider_payment_id)
);
CREATE INDEX IF NOT EXISTS idx_payments_org ON payments(org_id);

CREATE TABLE IF NOT EXISTS webhook_events (
  id TEXT PRIMARY KEY,
  provider TEXT NOT NULL,
  provider_event_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  org_id TEXT,
  status TEXT NOT NULL,
  error TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  payload TEXT,
  received_at TEXT NOT NULL,
  processed_at TEXT,
  UNIQUE (provider, provider_event_id)
);

CREATE TABLE IF NOT EXISTS data_sources (
  code TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL,
  status TEXT NOT NULL,
  quality_weight DOUBLE PRECISION NOT NULL,
  realtime INTEGER NOT NULL DEFAULT 0,
  last_success_at TEXT,
  last_error_at TEXT,
  last_error TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS connector_credentials (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  source_code TEXT NOT NULL,
  encrypted_blob TEXT NOT NULL,
  expires_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (org_id, source_code)
);

CREATE TABLE IF NOT EXISTS source_outages (
  id TEXT PRIMARY KEY,
  source_code TEXT NOT NULL,
  started_at TEXT NOT NULL,
  ended_at TEXT,
  error TEXT
);

CREATE TABLE IF NOT EXISTS countries (
  code TEXT PRIMARY KEY,
  name_pt TEXT NOT NULL,
  region TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS niches (
  id TEXT PRIMARY KEY,
  slug TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  keywords TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS advertisers (
  id TEXT PRIMARY KEY,
  source_code TEXT NOT NULL,
  external_id TEXT NOT NULL,
  name TEXT NOT NULL,
  page_url TEXT,
  first_seen_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  is_demo INTEGER NOT NULL DEFAULT 0,
  UNIQUE (source_code, external_id)
);

CREATE TABLE IF NOT EXISTS products (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  niche_id TEXT REFERENCES niches(id),
  is_demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS offers (
  id TEXT PRIMARY KEY,
  product_id TEXT REFERENCES products(id),
  landing_domain TEXT NOT NULL,
  name TEXT NOT NULL,
  niche_id TEXT REFERENCES niches(id),
  is_demo INTEGER NOT NULL DEFAULT 0,
  first_seen_at TEXT NOT NULL,
  UNIQUE (landing_domain, is_demo)
);

CREATE TABLE IF NOT EXISTS creative_clusters (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  method TEXT NOT NULL,
  size INTEGER NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ads (
  id TEXT PRIMARY KEY,
  source_code TEXT NOT NULL,
  external_id TEXT NOT NULL,
  advertiser_id TEXT REFERENCES advertisers(id),
  offer_id TEXT REFERENCES offers(id),
  niche_id TEXT REFERENCES niches(id),
  cluster_id TEXT REFERENCES creative_clusters(id),
  body_text TEXT,
  title TEXT,
  description TEXT,
  cta TEXT,
  media_type TEXT,
  snapshot_url TEXT,
  landing_url TEXT,
  landing_domain TEXT,
  languages TEXT,
  countries TEXT,
  platforms TEXT,
  start_date TEXT,
  end_date TEXT,
  is_active INTEGER NOT NULL DEFAULT 1,
  content_hash TEXT,
  first_seen_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  is_demo INTEGER NOT NULL DEFAULT 0,
  UNIQUE (source_code, external_id)
);
CREATE INDEX IF NOT EXISTS idx_ads_advertiser ON ads(advertiser_id);
CREATE INDEX IF NOT EXISTS idx_ads_offer ON ads(offer_id);
CREATE INDEX IF NOT EXISTS idx_ads_niche ON ads(niche_id);
CREATE INDEX IF NOT EXISTS idx_ads_start ON ads(start_date);
CREATE INDEX IF NOT EXISTS idx_ads_demo ON ads(is_demo);

CREATE TABLE IF NOT EXISTS collection_runs (
  id TEXT PRIMARY KEY,
  source_code TEXT NOT NULL,
  monitor_id TEXT,
  query_json TEXT,
  status TEXT NOT NULL,
  items_found INTEGER NOT NULL DEFAULT 0,
  items_new INTEGER NOT NULL DEFAULT 0,
  items_changed INTEGER NOT NULL DEFAULT 0,
  error TEXT,
  started_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_source ON collection_runs(source_code, started_at);

CREATE TABLE IF NOT EXISTS ad_snapshots (
  id TEXT PRIMARY KEY,
  ad_id TEXT NOT NULL REFERENCES ads(id),
  run_id TEXT REFERENCES collection_runs(id),
  collected_at TEXT NOT NULL,
  is_active INTEGER NOT NULL,
  content_hash TEXT NOT NULL,
  change_kind TEXT NOT NULL,
  is_demo INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_snap_ad ON ad_snapshots(ad_id, collected_at);
CREATE INDEX IF NOT EXISTS idx_snap_time ON ad_snapshots(collected_at);

CREATE TABLE IF NOT EXISTS monitors (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  name TEXT NOT NULL,
  terms TEXT NOT NULL,
  countries TEXT NOT NULL,
  niches TEXT NOT NULL,
  advertisers TEXT NOT NULL,
  sources TEXT NOT NULL,
  frequency_hours INTEGER NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  last_run_at TEXT,
  next_run_at TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ad_accounts (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  source_code TEXT NOT NULL,
  external_id TEXT NOT NULL,
  name TEXT NOT NULL,
  currency TEXT NOT NULL,
  status TEXT NOT NULL,
  is_demo INTEGER NOT NULL DEFAULT 0,
  connected_at TEXT NOT NULL,
  last_sync_at TEXT,
  UNIQUE (org_id, source_code, external_id)
);

CREATE TABLE IF NOT EXISTS campaigns (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  ad_account_id TEXT NOT NULL REFERENCES ad_accounts(id),
  external_id TEXT NOT NULL,
  name TEXT NOT NULL,
  status TEXT,
  objective TEXT,
  is_demo INTEGER NOT NULL DEFAULT 0,
  UNIQUE (ad_account_id, external_id)
);
CREATE INDEX IF NOT EXISTS idx_campaigns_org ON campaigns(org_id);

CREATE TABLE IF NOT EXISTS adsets (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  campaign_id TEXT NOT NULL REFERENCES campaigns(id),
  external_id TEXT NOT NULL,
  name TEXT NOT NULL,
  status TEXT,
  is_demo INTEGER NOT NULL DEFAULT 0,
  UNIQUE (campaign_id, external_id)
);

CREATE TABLE IF NOT EXISTS own_ads (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  adset_id TEXT NOT NULL REFERENCES adsets(id),
  external_id TEXT NOT NULL,
  name TEXT NOT NULL,
  status TEXT,
  is_demo INTEGER NOT NULL DEFAULT 0,
  UNIQUE (adset_id, external_id)
);

CREATE TABLE IF NOT EXISTS daily_insights (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  level TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  campaign_id TEXT NOT NULL,
  day TEXT NOT NULL,
  spend_cents INTEGER NOT NULL DEFAULT 0,
  impressions INTEGER NOT NULL DEFAULT 0,
  reach INTEGER NOT NULL DEFAULT 0,
  clicks INTEGER NOT NULL DEFAULT 0,
  platform_conversions INTEGER NOT NULL DEFAULT 0,
  platform_revenue_cents INTEGER NOT NULL DEFAULT 0,
  source_code TEXT NOT NULL,
  collected_at TEXT NOT NULL,
  is_demo INTEGER NOT NULL DEFAULT 0,
  UNIQUE (level, entity_id, day, source_code)
);
CREATE INDEX IF NOT EXISTS idx_insights_org_day ON daily_insights(org_id, day);

CREATE TABLE IF NOT EXISTS tracking_sessions (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  click_id TEXT NOT NULL,
  fbclid TEXT,
  gclid TEXT,
  utm_source TEXT,
  utm_medium TEXT,
  utm_campaign TEXT,
  utm_content TEXT,
  utm_term TEXT,
  campaign_id TEXT,
  adset_id TEXT,
  ad_id TEXT,
  landing_url TEXT,
  ip_hash TEXT,
  ua_hash TEXT,
  is_demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  UNIQUE (org_id, click_id)
);
CREATE INDEX IF NOT EXISTS idx_sessions_org_time ON tracking_sessions(org_id, created_at);

CREATE TABLE IF NOT EXISTS tracking_events (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  event_id TEXT NOT NULL,
  click_id TEXT,
  name TEXT NOT NULL,
  value_cents INTEGER,
  currency TEXT,
  source TEXT NOT NULL,
  is_demo INTEGER NOT NULL DEFAULT 0,
  occurred_at TEXT NOT NULL,
  UNIQUE (org_id, event_id)
);

CREATE TABLE IF NOT EXISTS orders (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  source_code TEXT NOT NULL,
  external_id TEXT NOT NULL,
  status TEXT NOT NULL,
  gross_cents INTEGER NOT NULL,
  fees_cents INTEGER NOT NULL DEFAULT 0,
  commission_cents INTEGER NOT NULL DEFAULT 0,
  tax_cents INTEGER NOT NULL DEFAULT 0,
  currency TEXT NOT NULL,
  product_ref TEXT,
  customer_hash TEXT,
  click_id TEXT,
  utm_source TEXT,
  utm_campaign TEXT,
  utm_content TEXT,
  campaign_id TEXT,
  adset_id TEXT,
  ad_id TEXT,
  ordered_at TEXT NOT NULL,
  paid_at TEXT,
  refunded_at TEXT,
  is_demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (org_id, source_code, external_id)
);
CREATE INDEX IF NOT EXISTS idx_orders_org_time ON orders(org_id, ordered_at);
CREATE INDEX IF NOT EXISTS idx_orders_click ON orders(org_id, click_id);

CREATE TABLE IF NOT EXISTS order_payments (
  id TEXT PRIMARY KEY,
  order_id TEXT NOT NULL REFERENCES orders(id),
  external_ref TEXT NOT NULL,
  amount_cents INTEGER NOT NULL,
  status TEXT NOT NULL,
  occurred_at TEXT NOT NULL,
  UNIQUE (order_id, external_ref)
);

CREATE TABLE IF NOT EXISTS refunds (
  id TEXT PRIMARY KEY,
  order_id TEXT NOT NULL REFERENCES orders(id),
  kind TEXT NOT NULL,
  amount_cents INTEGER NOT NULL,
  external_ref TEXT NOT NULL,
  occurred_at TEXT NOT NULL,
  UNIQUE (order_id, external_ref)
);

CREATE TABLE IF NOT EXISTS costs (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  kind TEXT NOT NULL,
  description TEXT NOT NULL,
  amount_cents INTEGER NOT NULL,
  day TEXT NOT NULL,
  campaign_id TEXT,
  recurring TEXT NOT NULL DEFAULT 'none',
  is_demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_costs_org_day ON costs(org_id, day);

CREATE TABLE IF NOT EXISTS imports (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  user_id TEXT NOT NULL,
  filename TEXT NOT NULL,
  kind TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  rows_total INTEGER NOT NULL,
  rows_ok INTEGER NOT NULL,
  rows_rejected INTEGER NOT NULL,
  rows_duplicated INTEGER NOT NULL,
  errors_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS saved_opportunities (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  user_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  ref_id TEXT NOT NULL,
  title TEXT NOT NULL,
  evidence_json TEXT NOT NULL,
  note TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (org_id, kind, ref_id)
);

CREATE TABLE IF NOT EXISTS alert_rules (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  kind TEXT NOT NULL,
  params_json TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  rule_id TEXT,
  kind TEXT NOT NULL,
  severity TEXT NOT NULL,
  title TEXT NOT NULL,
  reason TEXT NOT NULL,
  evidence_json TEXT NOT NULL,
  dedupe_key TEXT NOT NULL,
  is_demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  read_at TEXT,
  UNIQUE (org_id, dedupe_key)
);
CREATE INDEX IF NOT EXISTS idx_alerts_org ON alerts(org_id, created_at);

CREATE TABLE IF NOT EXISTS reports (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES organizations(id),
  user_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  file_format TEXT NOT NULL,
  params_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
  id TEXT PRIMARY KEY,
  org_id TEXT,
  user_id TEXT,
  action TEXT NOT NULL,
  target TEXT,
  ip_hash TEXT,
  meta_json TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_org ON audit_logs(org_id, created_at);

CREATE TABLE IF NOT EXISTS app_errors (
  id TEXT PRIMARY KEY,
  path TEXT,
  error TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schema_migrations (
  version TEXT PRIMARY KEY,
  applied_at TEXT NOT NULL
);
