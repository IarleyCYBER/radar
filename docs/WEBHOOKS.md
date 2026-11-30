# Guia de webhooks

## Regras
- **Produção**: o servidor só inicia com `ZEUS_PUBLIC_URL` HTTPS pública. Nunca use `localhost` ou `127.0.0.1` em webhooks de produção. Em desenvolvimento, localhost é permitido.
- Cada provedor tem seu próprio método de autenticação (abaixo); o ZEUS não presume um método único.
- Todo evento é registrado (`checkout_events`) com chave de idempotência; reenvios são respondidos com sucesso e não reprocessados.
- Evento válido com erro de processamento → resposta 500 (a plataforma reenvia) e a chave é liberada para o reprocessamento.

## Assinaturas do ZEUS (conta do proprietário)
| Provedor | URL | Autenticação |
|---|---|---|
| Mercado Pago | `/api/webhooks/billing/mercadopago` | `x-signature` HMAC-SHA256 + consulta do recurso na API (ver MERCADO_PAGO.md) |
| Stripe (alternativo) | `/api/webhooks/billing/stripe` | `Stripe-Signature`, tolerância 5 min |

## Checkouts dos clientes
A URL é gerada para cada cliente em **Minhas campanhas › Conexões** (`/api/webhooks/checkout/{plataforma}/{id-secreto}`).

| Plataforma | Autenticação | Eventos tratados |
|---|---|---|
| Hotmart | cabeçalho `X-HOTMART-HOTTOK` = hottok | compra aprovada/completa, reembolso, chargeback, cancelamento, boleto/atraso; cancelamento/alteração de assinatura (registrados) |
| Kiwify | `?signature=` HMAC-SHA1 do corpo | paid/approved, refunded, chargedback, waiting_payment, refused; assinatura cancelada/renovada/atrasada |
| Eduzz | `x-signature` HMAC-SHA256 | paid, refunded, chargeback, open, canceled, expired |
| Monetizze | `chave_unica` no corpo (JSON ou formulário) | Finalizada/Completa, Aguardando, Cancelada, Devolvida, Bloqueada |
| Stripe (do cliente) | `Stripe-Signature` | checkout.session.completed, charge.refunded, charge.dispute.created, customer.subscription.* |
| Shopify | `X-Shopify-Hmac-Sha256` (base64) | financial_status paid/partially_refunded/refunded/pending/authorized/voided |
| WooCommerce | `X-WC-Webhook-Signature` (base64) | processing/completed/refunded/pending/on-hold/cancelled/failed |

## Estados exibidos
**Não configurada** → **Aguardando primeiro evento** (chave cadastrada, nenhum evento válido ainda) → **Recebendo eventos** (último evento válido há menos de 7 dias) / **Conectada** (sem eventos há mais de 7 dias). Erros: **Erro de autenticação** (último evento chegou com assinatura inválida) e **Erro de processamento**. Cadastrar a chave não marca a integração como conectada.

## Rotação
Se uma URL ou segredo vazou: **gerar nova URL** (Conexões). A URL anterior passa a responder 404 imediatamente. Troque também o segredo na plataforma.
