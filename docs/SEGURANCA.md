# Relatório de segurança — ZEUS RADAR INTELIGENTE

| Controle | Implementação | Verificação |
|---|---|---|
| Senhas | scrypt com sal; mínimo 8 caracteres com letras e números; bloqueio de 15 min após 8 erros | testes de cadastro e bloqueio |
| Sessões | JWT 12 h revogável (`token_version`): troca/redefinição de senha e "sair de todos" | teste de revogação |
| Recuperação de senha | token de uso único, 1 h, só o hash é guardado; resposta igual para e-mail inexistente | teste |
| Controle de acesso | papéis user/admin + **proprietário** (lista `ZEUS_OWNER_EMAILS`), verificados no backend em cada rota | testes: cliente e admin recebem 404 nas rotas privadas |
| Área privada dos agentes | 404 para não proprietários, acessos auditados, pacote de interface separado | teste de privacidade + E2E com URL direta |
| Isolamento entre clientes | toda consulta filtra pela organização do token | teste de isolamento |
| Credenciais de integrações | Fernet (AES) com chave só no servidor; nunca no app desktop | teste (segredo não aparece no banco) |
| Webhooks | autenticação específica por provedor, proteção contra repetição (Stripe e Mercado Pago), idempotência, rotação de URL | testes |
| Limites de requisição | janela deslizante + `Retry-After`; IP do proxy só com `ZEUS_TRUST_PROXY=1` (falsificação de X-Forwarded-For bloqueada) | testes |
| Produção | não inicia sem segredos fortes (JWT ≥ 32, sal ≥ 16) e URL pública HTTPS; sandbox de pagamento desligado | testes |
| Cabeçalhos | CSP (`script-src 'self' blob:` para o pacote privado), X-Frame-Options DENY, nosniff, HSTS em produção | teste |
| Dados pessoais | IP/UA/e-mail de compradores só como hash; cartão só bandeira/últimos dígitos do provedor | — |
| LGPD | exportação, exclusão com anonimização, retenção de 13 meses do rastreamento, consentimentos versionados | testes |
| Agentes | não alteram credenciais, permissões, cobranças nem dados de clientes; patches de código só com aprovação; testes em ambiente limpo (sem credenciais, banco temporário) | testes de nível 3 e de não contaminação |
| Auditoria | `audit_logs` para login, cadastro, checkout, cancelamento, conexões, importações, admin, proprietário e LGPD | — |

## Riscos conhecidos e recomendações
1. **Token no `localStorage`**: exposto a XSS (mitigado pela CSP estrita). Recomendação futura: cookie `HttpOnly` + proteção CSRF.
2. **Bloqueio de conta por tentativas** pode ser usado para incomodar um usuário (15 min). Aceitável; monitorado pelo SECURITY GUARDIAN.
3. **Payloads de webhooks de assinatura** guardados para reprocessamento podem conter e-mail do pagador: definir expurgo após 90 dias (pendente).
4. Os textos de Termos e Privacidade precisam de revisão jurídica e dos dados do controlador.
5. Assinar o executável do Windows com certificado de código.
6. Antes do lançamento: pentest externo e rotação de todos os segredos gerados em teste.
