# Relatório de testes — ZEUS RADAR INTELIGENTE

Data: 30/11/2026 · Linux, Python 3.13, Node 22, Chromium (Playwright), PostgreSQL 16. Resultados copiados das execuções reais.

## Resumo
| Suíte | Resultado |
|---|---|
| Backend (pytest) | **65 passed in 22.37s** |
| Interface E2E (Chromium) | **19 de 19 passos aprovados, 0 erros de JavaScript** |
| Migrações 001–004 no PostgreSQL 16 | **Aprovadas** (49 tabelas) |
| Suíte com o servidor em 3 fusos (São Paulo, UTC, Tóquio) | **Aprovada** |
| Backup + restauração com verificação de integridade | **Aprovado** (contagens idênticas após restaurar) |
| Worker em processo separado (modo nuvem) + queda forçada (`kill -9`) e recuperação | **Aprovado** (manual, registrado em docs/AGENTES.md) |
| Checagem de tipos TypeScript | **Aprovada** (shim offline dos tipos React) |

## Não executados (e motivo)
| Teste | Motivo |
|---|---|
| Mercado Pago com conta real (sandbox do proprietário) | Sem credenciais `TEST-` do proprietário. Coberto com API simulada no formato oficial e HMAC real |
| Checkouts e Meta com contas reais | Sem credenciais |
| Compilação do app desktop e instalação no Windows | Ambiente Linux sem toolchain; automatizado em `.github/workflows/windows-installer.yml` |
| Implantação na nuvem e operação 24 h real | Sem servidor/domínio do proprietário |
| Adaptador PostgreSQL em execução | Driver psycopg indisponível offline (o esquema foi validado) |

## Backend — casos
| Caso | Resultado |
|---|---|
| `test_account_billing.py::test_signup_requires_terms_and_strong_password` | OK |
| `test_account_billing.py::test_signup_login_duplicate_and_consents` | OK |
| `test_account_billing.py::test_lockout_after_failed_logins` | OK |
| `test_account_billing.py::test_password_reset_flow_and_token_revocation` | OK |
| `test_account_billing.py::test_admin_role_and_access_control` | OK |
| `test_account_billing.py::test_trial_expires_without_charge` | OK |
| `test_account_billing.py::test_trial_reminder_sent_once` | OK |
| `test_account_billing.py::test_sandbox_checkout_trial_then_renewal_and_idempotency` | OK |
| `test_account_billing.py::test_cancel_during_trial_keeps_access_and_never_charges` | OK |
| `test_account_billing.py::test_payment_failure_grace_then_unpaid` | OK |
| `test_account_billing.py::test_stripe_signature_and_event_normalization` | OK |
| `test_account_billing.py::test_stripe_webhook_end_to_end_with_real_signature` | OK |
| `test_account_billing.py::test_stripe_checkout_request_shape` | OK |
| `test_account_billing.py::test_admin_mrr_excludes_trials_and_test_payments` | OK |
| `test_account_billing.py::test_lgpd_export_and_delete` | OK |
| `test_account_billing.py::test_org_isolation` | OK |
| `test_account_billing.py::test_security_headers_and_error_format` | OK |
| `test_intelligence.py::test_trend_insufficient_sample` | OK |
| `test_intelligence.py::test_trend_score_components_and_weights` | OK |
| `test_intelligence.py::test_performance_score_requires_minimum` | OK |
| `test_intelligence.py::test_ingest_dedup_snapshots_and_changes` | OK |
| `test_intelligence.py::test_meta_ad_library_fetch_pagination_errors_and_normalize` | OK |
| `test_intelligence.py::test_monitor_pending_credentials_and_run_with_fetcher` | OK |
| `test_intelligence.py::test_radar_real_mode_never_shows_demo` | OK |
| `test_intelligence.py::test_radar_results_have_evidence_and_sources` | OK |
| `test_intelligence.py::test_checkout_normalizers_signatures` | OK |
| `test_intelligence.py::test_checkout_webhook_dedup_and_refund` | OK |
| `test_intelligence.py::test_finance_formulas_exact` | OK |
| `test_intelligence.py::test_attribution_models` | OK |
| `test_intelligence.py::test_reconciliation_shows_divergence` | OK |
| `test_intelligence.py::test_meta_marketing_sync_updates_without_duplicates` | OK |
| `test_intelligence.py::test_csv_import_orders_validation_and_duplicates` | OK |
| `test_intelligence.py::test_csv_import_insights_costs_and_ads` | OK |
| `test_intelligence.py::test_reports_pdf_csv_and_demo_marking` | OK |
| `test_intelligence.py::test_alert_cpa_increase_with_evidence` | OK |
| `test_intelligence.py::test_natural_language_examples[Quais` | OK |
| `test_intelligence.py::test_natural_language_examples[Quais` | OK |
| `test_intelligence.py::test_natural_language_examples[Quais` | OK |
| `test_intelligence.py::test_natural_language_examples[Quais` | OK |
| `test_intelligence.py::test_natural_language_examples[Quais` | OK |
| `test_intelligence.py::test_natural_language_examples[Quero` | OK |
| `test_intelligence.py::test_natural_language_examples[Quero` | OK |
| `test_intelligence.py::test_natural_language_examples[Quero` | OK |
| `test_intelligence.py::test_tracking_redirect_and_event_dedup` | OK |
| `test_intelligence.py::test_opportunities_have_justification` | OK |
| `test_intelligence.py::test_migrations_idempotent` | OK |
| `test_zeus.py::test_mp_signature_manifest_and_replay` | OK |
| `test_zeus.py::test_mp_full_subscription_flow` | OK |
| `test_zeus.py::test_mp_not_configured_falls_back_to_sandbox_only_in_dev` | OK |
| `test_zeus.py::test_production_requires_public_https_url` | OK |
| `test_zeus.py::test_owner_area_invisible_to_clients_and_admins` | OK |
| `test_zeus.py::test_agents_cycle_real_tasks_and_handoffs` | OK |
| `test_zeus.py::test_pause_is_cooperative_resume_restart_and_run` | OK |
| `test_zeus.py::test_atomic_claim_with_concurrent_workers` | OK |
| `test_zeus.py::test_failed_task_retries_with_backoff_and_logs_error` | OK |
| `test_zeus.py::test_self_healing_level1_stuck_tasks_full_flow` | OK |
| `test_zeus.py::test_self_healing_rollback_when_verification_fails` | OK |
| `test_zeus.py::test_bug_hunter_groups_errors_and_escalates_unknown` | OK |
| `test_zeus.py::test_level3_never_automatic` | OK |
| `test_zeus.py::test_level2_patch_pipeline_isolated_review_tests_approval_rollback` | OK |
| `test_zeus.py::test_rate_limit_returns_retry_after` | OK |
| `test_zeus.py::test_forwarded_for_not_trusted_by_default` | OK |
| `test_zeus.py::test_checkout_states_event_log_and_rotation` | OK |
| `test_zeus.py::test_business_timezone_today` | OK |
| `test_zeus.py::test_test_agent_never_touches_real_database` | OK |

## E2E — passos
| Passo | Resultado |
|---|---|
| tela de login carrega | OK |
| cadastro com aceite de termos | OK |
| onboarding (5 etapas) e entrar na demonstração | OK |
| explicação do Trend Score abre | OK |
| radar com filtros | OK |
| pesquisa em linguagem natural | OK |
| anúncios e criativos + padrões + semelhantes | OK |
| minhas campanhas (modo avançado) + conciliação + custos | OK |
| oportunidades com justificativa e salvar | OK |
| relatório PDF e CSV | OK |
| alertas com dados de origem | OK |
| assinatura: teste ativo, contratar via sandbox, cancelar | OK |
| sair da demonstração mostra estado vazio real (sem dados inventados) | OK |
| logout e login | OK |
| responsivo (celular) | OK |
| admin: acesso negado para usuário comum | OK |
| admin: painel do proprietário | OK |
| cliente comum não acessa a central privada (URL direta) | OK |
| proprietário: escritório virtual com agentes reais | OK |

## Defeitos encontrados e corrigidos nesta etapa
Ver `docs/AUDITORIA_ZEUS.md` §2 e §3. O mais grave: o TEST AGENT contaminava o banco real ao rodar a suíte (detectado pelo E2E, corrigido e coberto por teste de regressão).

## Regressão contínua
Nenhum teste foi desativado para obter aprovação. O TEST AGENT executa a suíte diariamente num ambiente limpo e abre incidente se ela falhar; os workflows do GitHub executam pytest, migrações no PostgreSQL e E2E a cada envio.
