# Modelo de dados

Convenções: ids `TEXT` (uuid com prefixo), datas `TEXT` ISO-8601 UTC, dinheiro `INTEGER` em centavos, booleanos `0/1`, JSON em `TEXT`. `is_demo = 1` marca registros fictícios. Migrações: `database/migrations/001_init.sql`, `002_seed.sql`, `003_attribution_visitors.sql`.

## Contas, assinatura e governança
| Tabela | Conteúdo | Chaves/relacionamentos |
|---|---|---|
| organizations | Organização (tenant), modelo e janela de atribuição, chave de rastreamento | — |
| users | Usuário, papel (`user`/`admin`), preferências, versão de token, bloqueio | `org_id → organizations`, `email` único |
| consents | Aceites de termos/privacidade/marketing com versão | `user_id → users` |
| password_resets | Tokens de redefinição (só hash), validade de 1 h, uso único | `user_id → users` |
| plans | Planos (BR: AD_RADAR_PRO, 6990 BRL, 7 dias) | `code` único |
| subscriptions | Estado da assinatura, teste, período, autorização, provedor, cartão (marca/últimos 4) | `org_id`, `plan_id` |
| payments | Pagamentos da assinatura (`is_test` separa sandbox/teste) | único `(provider, provider_payment_id)` |
| webhook_events | Eventos recebidos (idempotência, tentativas, erro, payload) | único `(provider, provider_event_id)` |
| audit_logs, app_errors, app_settings, schema_migrations | Auditoria, erros, configurações e limites, controle de migrações | — |

## Fontes e mercado
| Tabela | Conteúdo |
|---|---|
| data_sources | Catálogo de fontes: status, peso de qualidade, último sucesso/erro, notas de limitação |
| source_outages | Registros de indisponibilidade (início, fim, erro) |
| connector_credentials | Credenciais criptografadas por organização e fonte (`UNIQUE(org_id, source_code)`) |
| countries, niches | Referência (nichos com palavras-chave explicáveis) |
| advertisers | Anunciante por fonte (`UNIQUE(source_code, external_id)`), primeira e última observação |
| products, offers | Produto e oferta (domínio de destino) |
| ads | Anúncio observado: textos, CTA, formato, destino, países, idiomas, plataformas, início/fim, hash de conteúdo, cluster, primeira/última observação (`UNIQUE(source_code, external_id)`) |
| ad_snapshots | Histórico: cada observação em cada coleta, com tipo de mudança |
| collection_runs | Execuções de coleta: status, encontrados, novos, alterados, erro |
| monitors | Monitores: termos, países, nichos, anunciantes, fontes, frequência, próxima execução |
| creative_clusters | Grupos de anúncios semelhantes (método registrado) |

## Performance e financeiro
| Tabela | Conteúdo |
|---|---|
| ad_accounts → campaigns → adsets → own_ads | Hierarquia das contas próprias (sempre identificadas por conta/fonte) |
| daily_insights | Métricas diárias por anúncio ou campanha e fonte (`UNIQUE(level, entity_id, day, source_code)`) |
| tracking_sessions | Cliques: click_id, visitor_id, UTMs, ids de campanha/conjunto/anúncio, IP/UA em hash |
| tracking_events | Eventos do site (`UNIQUE(org_id, event_id)` deduplica) |
| orders | Pedidos do checkout: status, bruto, taxas, comissão, imposto, clique, UTMs, atribuição (`UNIQUE(org_id, source_code, external_id)`) |
| order_payments, refunds | Pagamentos e reembolsos/chargebacks do pedido (idempotentes) |
| costs | Custos cadastrados (produto, taxa, comissão, imposto, operacional, outros), únicos ou mensais |
| imports | Registro de importações: arquivo, sha256, linhas ok/duplicadas/rejeitadas, erros |

## Usuário
| Tabela | Conteúdo |
|---|---|
| saved_opportunities | Oportunidades salvas com evidências e observação pessoal |
| alert_rules, alerts | Regras configuráveis e alertas emitidos (razão + evidência + chave de deduplicação) |
| reports | Histórico de relatórios gerados |

## Índices principais
`ads(advertiser_id)`, `ads(offer_id)`, `ads(niche_id)`, `ads(start_date)`, `ad_snapshots(ad_id, collected_at)`, `daily_insights(org_id, day)`, `orders(org_id, ordered_at)`, `orders(org_id, click_id)`, `tracking_sessions(org_id, visitor_id, created_at)`, `alerts(org_id, created_at)`, `audit_logs(org_id, created_at)`.

## Políticas de acesso
Toda consulta de dados próprios filtra por `org_id` do token (testado em `test_org_isolation`). Dados de mercado (anúncios públicos coletados) são compartilhados entre organizações; dados fictícios são filtrados por `is_demo` conforme a preferência do usuário. No PostgreSQL, recomenda-se ativar Row Level Security por `org_id` como defesa adicional.
