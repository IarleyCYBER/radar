# Manual administrativo

## Acesso
Só e-mails listados em `ZEUS_ADMIN_EMAILS` recebem o papel de administrador, no cadastro ou no próximo login. O item **Administração** aparece no rodapé do menu. Toda rota `/api/admin/*` recusa outros usuários (HTTP 403, testado).

## Abas
- **Visão comercial**: usuários, testes ativos (e quantos já autorizaram cobrança), assinaturas pagas ativas, **MRR**, cancelamentos em 30 dias, inadimplência, conversão de teste para pago e receita confirmada por mês.
  - **Não contam como receita:** testes gratuitos, pagamentos do sandbox e pagamentos do Stripe em modo de teste (`is_test`). Esses aparecem à parte.
  - Com menos de 20 testes encerrados, a conversão mostra "AMOSTRA INSUFICIENTE".
- **Usuários**: busca, situação da assinatura, **+7 dias de teste** e **cancelar**. Não exibe campanhas, vendas ou dados financeiros dos clientes.
- **Pagamentos**: pagamentos (real ou teste), webhooks recebidos (status, tentativas, erro) e **Reprocessar webhooks com falha**. O reprocessamento também roda uma vez ao dia.
- **Sistema**: saúde das fontes (conectada, pendente, desatualizada, último erro), coletas e indisponibilidades, infraestrutura (tamanho do banco, registros por tabela, uso por organização), **limites** (monitores por organização, anúncios por coleta, intervalo mínimo, linhas por importação), **planos** (o brasileiro de R$ 69,90 é bloqueado; planos internacionais podem ser preparados inativos) e erros recentes com rastreamento.

## Rotinas
| Rotina | Frequência |
|---|---|
| Monitores vencidos, avisos de fim de teste | a cada minuto |
| Sincronização Meta Ads, avaliação de alertas, retenção LGPD, reprocessamento de webhooks | diária |
| Backup do banco (`deployment/backup.py`, com checagem de integridade, 30 cópias) | diária (docker-compose) |

## Checklist de lançamento
1. Preencher `deployment/.env` (segredos gerados, Stripe em `sk_test_`, Meta, SMTP).
2. Fazer uma assinatura completa em modo de teste do Stripe com o cartão `4242 4242 4242 4242`: checkout → `invoice.paid` no fim do teste → cancelamento.
3. Trocar para `sk_live_` e o preço real; validar um pagamento real de baixo risco.
4. Conectar uma conta Meta de teste e um checkout real, e conferir a conciliação.
5. Gerar o instalador pelo workflow, assinar o executável (certificado de assinatura de código) e publicar.
6. Preencher os dados do controlador na Política de Privacidade (docs/LGPD.md).

## Proprietário e ZEUS AI COMMAND CENTER
- O proprietário é definido por `ZEUS_OWNER_EMAILS` (também recebe o papel de administrador). Só ele vê **⚡ Central do proprietário**.
- Administradores comuns têm o painel administrativo, mas **não** a central de agentes (recebem 404).
- Manual completo da central, dos agentes e da autocorreção: `docs/AGENTES.md`.
- E-mails de alerta da autocorreção (incidentes nível 2/3, correção reprovada, patch aguardando aprovação) vão para os e-mails do proprietário (requer SMTP).
