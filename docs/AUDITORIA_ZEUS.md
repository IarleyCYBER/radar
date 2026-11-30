# Auditoria técnica — transformação AD RADAR → ZEUS RADAR INTELIGENTE

Data: 29–30/11/2026. Backup antes das alterações: repositório git com a tag `pre-zeus` (estado original intacto). Todas as migrações novas são aditivas.

## 1. Diagnóstico inicial (estado encontrado)

| Área | Situação encontrada |
|---|---|
| Estrutura | Backend Python (Starlette), frontend React/TS/Tailwind, migrações SQL portáteis, Tauri 2 (não compilado), docs, CI. 46 testes de backend + 17 passos E2E |
| Linha de base dos testes | **1 teste falhando** que antes passava (`test_trend_score_components_and_weights`) |
| Pagamentos | Stripe + sandbox; **sem Mercado Pago** |
| Agentes / autocorreção | Inexistentes |
| Ambiente | Sem rede para instalar pacotes: FastAPI, Polars, driver PostgreSQL (psycopg) e cliente Redis indisponíveis |

## 2. Itens investigados e resultado

| Item pedido | Causa encontrada | Correção |
|---|---|---|
| Teste que voltou a falhar | **Bug real de fuso horário**: partes do sistema usavam a data local do servidor e outras UTC. Entre 21h e 0h (horário de Brasília), indicadores e janelas ficavam desalinhados | `db.today()` único no fuso de negócio (`ZEUS_TIMEZONE`, padrão America/Sao_Paulo, com fallback UTC−3 no Windows sem tzdata). Suíte validada com o servidor em São Paulo, UTC e Tóquio |
| HTTP 429 | Limitador correto, mas (a) sem `Retry-After`, (b) **X-Forwarded-For aceito sem proxy confiável** (qualquer um falsificava o IP e burlava o limite), (c) o front não tinha nova tentativa nem deduplicação, (d) as integrações não tinham backoff | `Retry-After` em todo 429; `ZEUS_TRUST_PROXY` (usa só o último salto do proxy); métricas de bloqueio; `ZEUS_RATE_LIMIT_FACTOR`; o front repete só leituras (GET), no máximo 2×, com backoff exponencial (teto 8 s) e reaproveita GETs idênticos em andamento; Mercado Pago com retry controlado (3 tentativas, backoff) |
| Webhooks em produção | `public_base_url` padrão `http://127.0.0.1` permitiria gerar URLs de webhook locais | Em produção o servidor **não inicia** sem `ZEUS_PUBLIC_URL` HTTPS pública |
| Integrações de checkout | "Conectado" = chave cadastrada; sem registro de eventos | Estados reais, registro de eventos com idempotência, contadores, rotação de URL (invalida a anterior), eventos de assinatura |
| Python 3.15 (PC do proprietário) | `pydantic-core` sem pacote pronto para 3.15 → instalação falhava | Requisito documentado: Python 3.13; o `INICIAR_ZEUS_RADAR.bat` prefere o 3.13 |
| Botão do Trend Score, onboarding, navegação admin, rotas | Já corrigidos na versão anterior; revalidados no E2E (19/19) | — |
| Isolamento entre clientes | Mantido; testado | — |
| Tauri | Configuração coerente; não compilável aqui | Renomeado (binário `zeus-radar`), CSP atualizada |

## 3. Defeitos encontrados durante esta implementação (todos corrigidos e cobertos por teste)
1. **Crítico: o TEST AGENT contaminava o banco real.** Ao rodar a suíte de dentro do servidor, o subprocesso herdava `ZEUS_DB_PATH`, que tem prioridade sobre a variável usada pelos testes; os dados de teste foram gravados no banco em uso (detectado pelo E2E: o modo real exibiu anúncios inexistentes). Correção em duas camadas: testes isolam os dois prefixos e removem variáveis sensíveis; o TEST AGENT executa a suíte num ambiente limpo com banco temporário. Teste de regressão `test_test_agent_never_touches_real_database`.
2. **Pausa ignorada**: uma tarefa reservada antes da pausa sobrescrevia o estado "pausado". Correção: verificação antes de iniciar + interrupção cooperativa a cada passo.
3. Ramo temporário não removido após aprovar patch nível 2.
4. Bandeira do cartão do Mercado Pago não gravada na autorização.
5. Suíte aninhada recursiva (5 min em vez de 30 s): trava de profundidade.
6. Fonte "DADOS FICTÍCIOS" listada no rodapé do gráfico em modo real.
7. Estações do escritório virtual estreitas demais (nomes cortados).

## 4. Pedidos não atendidos integralmente (e por quê)
| Pedido | Situação |
|---|---|
| FastAPI, ECharts, Polars, Redis | Indisponíveis offline. Mantidos Starlette (base do FastAPI), gráficos SVG próprios, SQL agregado e fila no banco (reserva atômica, suporta vários workers). Redis só se torna necessário com muitos workers |
| PostgreSQL em produção | Esquema validado no PostgreSQL 16; o adaptador de execução não pôde ser testado sem o driver |
| Instalador Windows compilado e testado | Não executável aqui (Linux, sem toolchain). Workflow pronto (compila, instala, abre, desinstala) |
| Operação 24 h na nuvem | Implementada e testada localmente como processos separados; **não implantada** (requer servidor e domínio do proprietário) |
| Mercado Pago real | Testado com API simulada no formato oficial e assinatura HMAC real; falta credencial TEST do proprietário |
| Google Ads, Pixel/Conversions API | Não implementados nesta etapa |
