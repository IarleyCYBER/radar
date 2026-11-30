# Integrações: estado e credenciais necessárias

Legenda: **Testado com serviço real**: nenhum (sem credenciais neste ambiente). **Testado com simulação**: chamadas e respostas reproduzidas nos testes automatizados, seguindo a documentação pública. Nenhuma integração deve ser considerada concluída antes do teste com a conta real correspondente.

| Integração | Implementado | Testado | O que precisa ser fornecido |
|---|---|---|---|
| **Mercado Pago** (assinatura do ZEUS RADAR — provedor padrão) | Assinatura /preapproval com início no fim do teste, webhooks com x-signature + consulta à API, cancelamento, idempotência | Simulação no formato oficial + HMAC real | `MP_ACCESS_TOKEN` e `MP_WEBHOOK_SECRET` da conta do proprietário (ver MERCADO_PAGO.md) |
| **Stripe Billing** (alternativo) | Checkout em modo assinatura com `trial_end`, webhooks assinados, cancelamento, idempotência | Simulação: requisição ao Stripe e webhooks assinados com HMAC real | `STRIPE_SECRET_KEY` (`sk_test_` primeiro), `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_ID` (preço recorrente mensal de R$ 69,90 em BRL). Habilitar cartão e Pix Automático no painel. Webhook: `https://SEU_DOMINIO/api/webhooks/billing/stripe` com os eventos `checkout.session.completed`, `invoice.paid`, `invoice.payment_failed`, `customer.subscription.deleted`, `charge.refunded`, `payment_method.attached` |
| **Meta Ad Library API** | Coleta `/ads_archive`, paginação, limites, normalização, snapshots | Simulação (paginação, erro 613, normalização) | `META_AD_LIBRARY_TOKEN` de um app com acesso à Ad Library API (identidade confirmada na Meta). **Limitação real:** anúncios comerciais só para países da UE; fora dela, apenas anúncios sobre temas sociais, eleições ou política. **Não há acesso programático aos anúncios comerciais do Brasil ou dos EUA por esta fonte.** |
| Provedor externo de anúncios | Arquitetura de conector pronta (fonte `external_provider` desativada) | — | Contratar provedor após validar cobertura, categorias, frequência, histórico, qualidade, permissões de uso, custo e contrato. Nenhum provedor foi avaliado com dados reais |
| **Meta Marketing API** (contas próprias) | OAuth, token de longa duração, seleção de contas, insights diários por anúncio, atualização de dados revisados | Simulação (sincronização sem duplicar) | `META_APP_ID`, `META_APP_SECRET`; App com permissão `ads_read` aprovada na revisão da Meta; URI de redirecionamento `https://SEU_DOMINIO/api/connect/meta/callback` |
| Pixel da Meta / Conversions API | Não implementado o envio à Meta | — | Etapa futura: enviar eventos de compra conciliados à CAPI (requer token do pixel do usuário) |
| Google Ads, GA4 | Não implementados | — | Etapa posterior, conforme o pedido |
| **Hotmart** | Webhook (hottok), compra, reembolso, chargeback, cancelamento, comissões, `sck/src` | Simulação | Hottok da conta; cadastrar a URL gerada em Ferramentas › Webhooks |
| **Kiwify** | Webhook (assinatura HMAC-SHA1 em `?signature=`) | Simulação | Token do webhook |
| **Eduzz** | Webhook (`x-signature` HMAC-SHA256), formato MyEduzz | Simulação (o formato pode variar entre versões; validar com o primeiro evento real) | Segredo do webhook |
| **Monetizze** | Postback (`chave_unica`), JSON ou form | Simulação | Chave única |
| **Stripe** (vendas do usuário) | `checkout.session.completed`, `charge.refunded`, `charge.dispute.created` | Simulação com assinatura real | Segredo do endpoint de webhook da conta do usuário |
| **Shopify** | `orders/*` com HMAC base64, UTMs do `landing_site`, `note_attributes` | Simulação | Segredo do app/webhook |
| **WooCommerce** | `order.*` com HMAC base64, `meta_data` | Simulação | Segredo do webhook |
| Rastreamento ZEUS RADAR | Link `/t/{chave}`, cookie de visitante, script `t.js`, eventos deduplicados | **Testado** (redirecionamento, proteção de domínio, deduplicação) | Cadastrar os domínios do usuário |
| Importação CSV | Vendas, custos, métricas, anúncios | **Testado** | — |
| SMTP (e-mails) | Recuperação de senha, aviso de fim do teste | Testado com caixa de saída local | `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` |
| IA (opcional) | Interpretação de pesquisa restrita a filtros validados | Não testado com chave real; sem chave usa regras (testado) | `ANTHROPIC_API_KEY` (opcional) |

## Convenção de rastreamento com checkouts
O link rastreado acrescenta `adr_click=<id>` e `sck=<id>` ao destino. O script `t.js` repassa o id para links de checkout (`sck`/`src`). Os normalizadores procuram `adr_<id>` em `sck`, `src`, `utm_term`, `client_reference_id` ou metadados e ligam a venda ao clique (campanha, conjunto, anúncio).
