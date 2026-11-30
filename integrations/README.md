# Configuração dos conectores

O código dos conectores fica em `backend/adradar/integrations/`. Esta pasta reúne os modelos de configuração.

- `servidor.env.example`: credenciais do SERVIDOR (Meta, Stripe, SMTP, IA). Copie os campos para `deployment/.env`.
- Credenciais de CLIENTES (token da Meta via OAuth, segredos de webhook dos checkouts) nunca vão para arquivos: são informadas na interface e gravadas criptografadas no banco (`connector_credentials`).
- Estado e pendências de cada integração: `docs/INTEGRACOES.md`.

## Checklist por integração
| Integração | Onde configurar | Teste de aceite |
|---|---|---|
| Stripe | Painel Stripe › Produtos (preço mensal R$ 69,90) e Webhooks | Assinatura com cartão 4242 em modo de teste chega a "Ativa" após o fim do teste |
| Meta Ad Library | developers.facebook.com › App › Ad Library API | Monitor com país da UE registra coleta "success" |
| Meta Marketing API | App com ads_read aprovado; redirect URI | Conta aparece em Conexões e a sincronização grava insights |
| Checkouts | Plataforma › Webhooks › URL gerada pelo ZEUS RADAR | Status "recebendo" e pedido visível na Conciliação |
