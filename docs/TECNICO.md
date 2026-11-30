# Documentação técnica

## 1. Arquitetura

```
 App desktop (Tauri 2, WebView2)        Navegador (app.zeusradar.com.br)
          │  HTTPS (sem segredos no cliente)        │
          └──────────────┬──────────────────────────┘
                         ▼
            API ZEUS RADAR (Python, Starlette + Uvicorn)
   ┌──────────┬──────────────┬──────────────┬─────────────┐
   │ Contas e │ Intelligence │ Performance  │ Admin/LGPD  │
   │assinatura│   Engine     │  Center      │             │
   └────┬─────┴──────┬───────┴──────┬───────┴──────┬──────┘
        │            │              │              │
   Stripe/Sandbox  Meta Ad Library  Meta Marketing API, checkouts (webhooks),
   (webhooks)      (coleta agendada) rastreador de cliques, importação CSV
                         ▼
          SQLite (local/servidor único)  |  PostgreSQL (SaaS, ver §6)
```

- **Agendador em segundo plano** (`services/monitoring.py`): a cada minuto executa monitores vencidos, avisos de fim de teste, renovações do sandbox; uma vez ao dia sincroniza a Meta, avalia alertas, aplica a retenção e reprocessa webhooks com falha.
- **Requisições pesadas** rodam em thread pool (`run_in_threadpool`), então a interface segue responsiva durante as coletas.
- **Desktop**: interface empacotada; a URL pública da API é definida na build (`--api`). Links externos (Ad Library, OAuth, Stripe) abrem no navegador padrão. Atualizações assinadas via `tauri-plugin-updater`, sempre perguntando ao usuário antes de instalar.

## 2. Pilha e desvios em relação ao pedido

| Pedido | Usado | Motivo |
|---|---|---|
| FastAPI | **Starlette** (o framework sobre o qual o FastAPI é construído) + Pydantic 2 | FastAPI não estava instalado e o ambiente não tinha acesso à rede para instalar pacotes. A API segue o mesmo modelo (rotas REST, validação Pydantic, ASGI/Uvicorn); migrar para FastAPI é mecânico. |
| Apache ECharts | **Gráficos SVG próprios** (`frontend/src/components/charts.tsx`), com tooltip e tabela acessível | ECharts indisponível offline. Os gráficos só desenham séries vindas da API. |
| Biblioteca de componentes acessíveis | Componentes próprios com HTML semântico, ARIA, foco visível e navegação por teclado | Validado pelos testes E2E, que localizam elementos por papel/nome acessível. `react-aria` pode substituir os componentes base. |
| Polars | Python puro + SQL agregado | Polars indisponível. Os volumes atuais cabem em agregação SQL; para histórico muito grande, recomenda-se Polars no job de agregação. |
| Redis | Não utilizado | Agendador e filas em processo bastam para um servidor único. Para múltiplas instâncias, mover `tick()` para um worker dedicado com fila (Redis/RQ). |
| PostgreSQL | Esquema validado no PostgreSQL 16; **driver de execução não testado** | Ver §6. |

## 3. Módulos do backend (`backend/adradar`)

| Módulo | Responsabilidade |
|---|---|
| `config.py` | Variáveis de ambiente; em produção exige `ADRADAR_JWT_SECRET`, `ADRADAR_ENCRYPTION_KEY`, `ADRADAR_HASH_SALT` e desliga o sandbox |
| `db.py` | Conexão, transações reentrantes (savepoints), migrações, helpers de inserção idempotente |
| `security.py` | Senhas scrypt, JWT HS256 com revogação por `token_version`, Fernet (AES) para credenciais, hash pseudônimo de PII, rate limit |
| `http.py` | Registro de rotas, autenticação, checagem de assinatura (HTTP 402), validação, erros com "como resolver", auditoria |
| `payments/` | Interface de provedor; `stripe_provider` (Checkout com trial_end, verificação `Stripe-Signature`, normalização de eventos); `sandbox_provider` (somente dev/teste) |
| `services/subscription.py` | Máquina de estados da assinatura, webhooks idempotentes, cancelamento, lembretes, reprocessamento |
| `integrations/meta_ad_library.py` | Coleta `/ads_archive`, paginação, erros com retry, normalização, nota de cobertura |
| `integrations/meta_marketing.py` | OAuth, token de longa duração, contas, insights diários por anúncio |
| `integrations/checkouts.py` | Verificação de assinatura e normalização dos 7 checkouts |
| `services/collector.py` | Ingestão com deduplicação, snapshots e detecção de mudanças (`new/changed/stopped/reactivated/unchanged`), classificação de nicho explicável |
| `services/intelligence.py` | Trend Score, Data Confidence e Performance Score |
| `services/trends.py` | Radar global, detalhe de entidade, séries históricas, visão geral |
| `services/creatives.py` | Ganchos, promessas, provas sociais, CTAs, estrutura de copy, agrupamento TF-IDF |
| `services/attribution.py` | Cliques, eventos, pedidos idempotentes, modelos de atribuição, conciliação |
| `services/finance.py` | Métricas e resultado financeiro por conta/campanha/conjunto/anúncio |
| `services/alerts.py` | 11 tipos de alerta com razão e evidências |
| `services/nlsearch.py` | Pesquisa em linguagem natural → filtros (regras; IA opcional só para filtros) |
| `services/importer.py` | CSV de vendas, custos, métricas e anúncios com validação |
| `services/reports.py` | Relatórios PDF (ReportLab) e CSV |
| `services/lgpd.py` | Exclusão, anonimização, retenção |
| `services/demo.py` | Geração dos dados fictícios de demonstração (semente fixa) |

## 4. Intelligence Engine

**Trend Score (0–100)**: sinais observados, comparando a janela atual com a anterior de mesmo tamanho (padrão de 14 dias). Mínimo de 5 anúncios; abaixo disso, `AMOSTRA INSUFICIENTE`.

| Componente | Peso | Cálculo (0–1) |
|---|---|---|
| Crescimento de anúncios observados | 25% | `g = (atual − anterior)/max(anterior,1)`; `(g+1)/3`, limitado: queda total = 0, estável = 0,33, +200% = 1 |
| Persistência | 20% | mediana de dias em veiculação ÷ 21 |
| Diversidade de anunciantes | 20% | `log(1+n)/log(16)` |
| Recência | 15% | proporção iniciada nos últimos 7 dias |
| Repetição de ofertas | 10% | `log(1+média de anúncios por domínio)/log(21)` |
| Crescimento de variações criativas | 10% | mesma fórmula do crescimento, sobre hashes de conteúdo distintos |

**Data Confidence (0–100)**: qualidade da fonte (25%: peso cadastrado em `data_sources`, com fictício = 0), observações (20%, 200+ = máximo), cobertura geográfica (15%: a Meta Ad Library só cobre anúncios comerciais da UE), atualidade (15%: até 24 h = máximo, zera em 14 dias), consistência (15%: anúncios vistos em 2+ coletas), integridade (10%: campos essenciais presentes). Nível: alta ≥ 70, média ≥ 45.

**Performance Score (0–100)**: só com dados próprios; exige 7+ dias com investimento e 10+ vendas conciliadas. CPA/ticket 10%, ROAS 20% (4x = máximo), ROI 15%, margem 15% (40% = máximo), lucro 10%, conversão 10% (5% = máximo), reembolsos 10% (20% = zero), estabilidade 10% (variação diária do ROAS).

Os pesos estão em constantes (`TREND_WEIGHTS`, `CONF_WEIGHTS`, `PERF_WEIGHTS`) e são **parâmetros iniciais**. Para recalibrar com histórico, registrar mensalmente os scores e o desfecho observado (ex.: a oferta continuou ativa e cresceu nas 4 semanas seguintes?) e ajustar os pesos por regressão logística. Isso exige meses de coletas reais.

## 5. Fórmulas financeiras

```
CPA              = investimento em mídia / conversões (pedidos conciliados atribuídos)
ROAS             = receita atribuída / investimento em mídia
ROI              = lucro líquido / investimento total (mídia + comissões + custos cadastrados)
Ticket médio     = receita bruta / pedidos
Receita líquida  = bruta − reembolsos − chargebacks − taxas do checkout − impostos
Lucro líquido    = receita líquida − mídia − comissões − custos cadastrados
Margem líquida   = lucro líquido / receita líquida
```
- Pedido único por `(org, fonte, id externo)`: reenvios de webhook e reimportações não duplicam.
- Insights no nível de anúncio têm prioridade sobre o nível de campanha no mesmo dia e fonte (evita dupla contagem).
- Conversões da plataforma aparecem só para comparação (aba Conciliação) e nunca somam receita.
- Custos recorrentes mensais são rateados por dia (valor/30).

## 6. PostgreSQL

As migrações em `database/migrations` são SQL portátil e foram **aplicadas com sucesso num PostgreSQL 16** (41 tabelas). A execução da aplicação foi testada em **SQLite**. O adaptador `_PgConn` em `db.py` (psycopg 3, ativado por `ADRADAR_DATABASE_URL=postgresql://...`) está implementado, mas **não foi executado** neste ambiente porque o driver não pôde ser instalado. Antes de usar em produção: `pip install "psycopg[binary]"`, rodar `pytest` com `ADRADAR_DATABASE_URL` apontando para um banco de teste e corrigir eventuais diferenças de dialeto. Até lá, a recomendação para o lançamento é **servidor único com SQLite em volume persistente** (WAL, backup diário com verificação de integridade em `deployment/backup.py`), que atende com folga as primeiras centenas de assinantes.

## 7. Segurança

- Senhas: scrypt (N=2^14, r=8, p=1) com sal por usuário; bloqueio por 15 min após 8 erros; rate limit no cadastro, login, recuperação e rastreamento.
- Sessão: JWT de 12 h; troca de senha, redefinição e "sair de todos" invalidam tokens (`token_version`).
- Credenciais de integrações (tokens da Meta, segredos de webhook) criptografadas com Fernet; a chave fica só no servidor.
- O app desktop não contém segredos: só a URL pública da API.
- Webhooks: assinatura verificada (Stripe HMAC com tolerância de 5 min, Shopify/WooCommerce HMAC-SHA256, Kiwify HMAC-SHA1, Eduzz HMAC-SHA256, Hotmart hottok, Monetizze chave única); eventos idempotentes.
- Rastreamento: IP e user-agent salvos só como hash com sal; redirecionamento restrito aos domínios cadastrados (sem open redirect).
- Cabeçalhos: CSP, `X-Frame-Options: DENY`, `nosniff`, HSTS em produção. Cada organização só acessa os próprios dados (testado).
- Auditoria em `audit_logs` (login, cadastro, checkout, cancelamento, conexões, importações, ações de admin, LGPD).
- O painel admin mostra apenas dados de conta e assinatura, nunca campanhas ou vendas dos clientes.

## 8. Build

- Frontend: `node frontend/build.mjs [--out DIR] [--api URL]` (esbuild + Tailwind 4 via API de compilação).
- Checagem de tipos: `npm run typecheck` (com `@types/react`). Neste ambiente offline foi usada `tsconfig.offline.json` com um shim de tipos do React; o restante do código foi checado normalmente.
- Desktop: ver [INSTALADOR_WINDOWS.md](INSTALADOR_WINDOWS.md).
