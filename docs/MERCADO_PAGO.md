# Guia — Mercado Pago (assinaturas do ZEUS RADAR PRO)

As mensalidades caem na **conta Mercado Pago do proprietário**. As credenciais ficam **somente no servidor** (variáveis de ambiente); nunca no frontend, nos logs, no aplicativo desktop ou no chat.

## Como funciona
1. Cadastro → 7 dias grátis, sem cartão.
2. "Contratar" → o backend cria uma assinatura (`POST /preapproval`) com `external_reference` = organização, R$ 69,90/mês, `currency_id` BRL e **`start_date` = fim do teste**. Nada é cobrado antes.
3. O cliente autoriza a cobrança recorrente no checkout do Mercado Pago (`init_point`).
4. O Mercado Pago envia webhooks. O ZEUS **valida a assinatura `x-signature`** (HMAC-SHA256 do modelo `id:[data.id];request-id:[x-request-id];ts:[ts];`, tolerância de 10 min contra repetição) e **consulta o recurso na API** (`/preapproval/{id}`, `/authorized_payments/{id}`, `/v1/payments/{id}`). A assinatura só é liberada pelo que a API do Mercado Pago confirma, nunca pelo retorno do navegador.
5. Eventos idempotentes: o mesmo recurso no mesmo estado nunca é processado duas vezes.
6. Cancelamento: `PUT /preapproval/{id}` com `status: cancelled`. No teste, o acesso vai até o fim dos 7 dias, sem cobrança.

| Estado no Mercado Pago | Efeito no ZEUS |
|---|---|
| preapproval `authorized` | Cobrança autorizada (cartão registrado) |
| authorized_payment com pagamento `approved` | Assinatura ativa por 30 dias; pagamento no histórico |
| authorized_payment `recycling`/`rejected` ou preapproval `paused` | Pagamento pendente (3 dias de carência) |
| preapproval `cancelled` | Cancelada |
| payment `refunded`/`charged_back` | Pagamento marcado como estornado |

## Passo a passo do proprietário (etapa final)
1. Em **mercadopago.com.br/developers › Suas integrações**, crie uma aplicação (produto: Assinaturas).
2. **Credenciais de teste**: copie o *Access Token* de teste (começa com `TEST-`).
3. **Webhooks › Configurar notificações**: URL `https://SEU_DOMINIO/api/webhooks/billing/mercadopago`; eventos **Planos e assinaturas** (`subscription_preapproval`, `subscription_authorized_payment`) e **Pagamentos**. Revele e copie a **assinatura secreta**.
4. No servidor, em `deployment/.env`: `ZEUS_PAYMENT_PROVIDER=mercadopago`, `MP_ACCESS_TOKEN=TEST-...`, `MP_WEBHOOK_SECRET=...` e reinicie.
5. Teste completo com contas de teste do Mercado Pago (comprador de teste): contratar → autorizar → ver "cobrança autorizada" → cancelar.
6. Depois troque para as credenciais de **produção** (`APP_USR-...`) e o segredo de produção.

## Pontos a confirmar na sua conta
- **Assinaturas** habilitado.
- Meios de pagamento oferecidos para assinatura na sua conta (cartão e saldo em conta; Pix em assinaturas depende da disponibilidade). **Pix avulso não é tratado como recorrência.**
- Mapeamento de estornos: o ZEUS associa o estorno pelo `metadata.authorized_payment_id` quando informado; validar com o primeiro estorno de teste.

## O que foi testado aqui
Com a API do Mercado Pago **simulada no formato oficial** e assinatura HMAC real: criação da assinatura (valor, moeda, `start_date` no fim do teste, chave de idempotência), assinatura inválida recusada, repetição antiga recusada, `pending` ignorado, autorização, cobrança aprovada, reenvio deduplicado e cancelamento. **Não testado com a conta real** (falta credencial de teste do proprietário).
