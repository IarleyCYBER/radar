# LGPD: implementação e pendências jurídicas

## Implementado (e testado)
- Consentimentos versionados (termos, privacidade, marketing opcional) na tabela `consents`.
- Exportação completa dos dados da organização em JSON (Configurações › Exportar meus dados).
- Exclusão da conta: remove dados operacionais, credenciais, rastreamento, campanhas, vendas, custos, monitores, alertas, relatórios e importações; anonimiza o usuário; cancela a assinatura.
- Retenção: sessões e eventos de rastreamento são apagados após 13 meses; tokens de senha expirados, após 7 dias.
- Minimização e pseudonimização: IP, user-agent e e-mail do comprador guardados só como hash com sal; cartão só com marca e últimos 4 dígitos informados pelo provedor.
- Criptografia de credenciais de integrações; auditoria de acessos e ações sensíveis.
- O painel administrativo não expõe dados de campanhas e vendas dos clientes.

## Pendências (não técnicas, exigem decisão/assessoria jurídica)
- Razão social, CNPJ, endereço e canal do Encarregado (DPO) nos textos de Termos e Privacidade (`frontend/src/pages/Auth.tsx`, componente `Legal`). Os textos atuais são uma **base** e devem ser revisados por um advogado antes do lançamento.
- Registro das operações de tratamento (ROPA) e contratos com operadores (Stripe, hospedagem, e-mail).
- Prazo de retenção fiscal dos pagamentos (o sistema mantém 5 anos, anonimizados após exclusão): confirmar com contador.
