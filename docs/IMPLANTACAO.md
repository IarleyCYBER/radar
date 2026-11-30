# Implantação em produção

## Opção recomendada para o lançamento: servidor único com Docker
Requisitos: VPS Linux (2 vCPU, 4 GB), Docker e Compose, domínio com DNS apontando para o servidor (`api.` e `app.`).

```bash
git clone <repo> adradar && cd adradar/deployment
cp .env.example .env            # preencha todos os campos obrigatórios
# ajuste os domínios no Caddyfile
docker compose up -d --build
curl https://api.SEUDOMINIO/api/health
```
- O Caddy emite e renova o certificado HTTPS automaticamente.
- Dados em volume `adradar-data` (SQLite em WAL). Backups diários em `deployment/backups/`, com verificação de integridade e retenção de 30 dias. Copie-os para outro local (ex.: armazenamento de objetos).
- Em `ZEUS_ENV=production`, o sistema recusa iniciar sem os segredos obrigatórios e desliga o sandbox de pagamentos.

## Serviços
| Serviço | Função |
|---|---|
| `web` | API e interface (`ZEUS_AGENTS_IN_PROCESS=0`) |
| `worker` | Agentes 24 h (`python backend/worker.py`); pode ter mais de uma réplica |
| `caddy` | HTTPS automático |
| `backup` | Cópia diária com verificação de integridade (30 cópias) |

Variáveis obrigatórias em produção: `ZEUS_ENV=production`, `ZEUS_PUBLIC_URL` (HTTPS público), `ZEUS_JWT_SECRET` (32+), `ZEUS_ENCRYPTION_KEY`, `ZEUS_HASH_SALT` (16+), `ZEUS_OWNER_EMAILS`, `ZEUS_TRUST_PROXY=1`, `MP_ACCESS_TOKEN`, `MP_WEBHOOK_SECRET`. As variáveis antigas `ADRADAR_*` continuam aceitas.

## Restauração de backup (testada)
```bash
docker compose stop web worker
python deployment/restore.py backups/adradar-AAAAMMDD-HHMMSS.db /var/lib/docker/volumes/deployment_zeus-data/_data/adradar.db
docker compose start web worker
```
O restore verifica a integridade do backup, preserva o banco atual com sufixo `.antes-da-restauracao-…` e confere as migrações.

## Ambientes
| Ambiente | Configuração |
|---|---|
| Desenvolvimento | `ZEUS_ENV=development`, sandbox de pagamentos ativo, SMTP opcional |
| Testes (homologação) | `ZEUS_ENV=production` + Stripe `sk_test_`, banco separado, domínio `staging.` |
| Produção | `ZEUS_ENV=production` + Stripe `sk_live_` |

## Webhooks a cadastrar
- Stripe: `https://api.SEUDOMINIO/api/webhooks/billing/stripe`
- Meta OAuth (redirect URI): `https://api.SEUDOMINIO/api/connect/meta/callback`
- Checkouts: URLs geradas para cada cliente em Minhas campanhas › Conexões

## Monitoramento e logs
- `GET /api/health` para o monitor de disponibilidade (ex.: UptimeRobot).
- Erros da aplicação: tabela `app_errors` (painel admin › Sistema) e saída do container (`docker compose logs app`).
- Fontes desatualizadas e indisponibilidades: painel admin › Sistema.
- Recomendado: encaminhar os logs do container para um serviço externo (Grafana Loki, Better Stack etc.).

## Escala
- Até centenas de assinantes: um servidor, SQLite.
- Além disso: PostgreSQL (validar o adaptador conforme docs/TECNICO.md §6), várias réplicas da API atrás do proxy e o agendador (`tick`) num worker único.

## Atualizações
- Backend: `git pull && docker compose up -d --build` (as migrações rodam sozinhas ao iniciar).
- Desktop: publique uma tag `v1.0.x`. O workflow gera o instalador e o arquivo `.sig`. Hospede o manifesto do updater no endpoint configurado em `tauri.conf.json`.
