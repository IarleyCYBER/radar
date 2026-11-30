# Agentes ZEUS, ZEUS AI COMMAND CENTER, autocorreção e operação 24 h

> **Documento interno e confidencial do proprietário.** A existência, os nomes e o funcionamento dos agentes não são expostos aos clientes.

## 1. Arquitetura
```
 web (API + interface)  ──┐            ┌── worker 1 (agentes) ─┐
                          ├── banco ───┤                        ├─ heartbeat a cada 2 s
 ZEUS AI COMMAND CENTER ──┘  (fila de  └── worker N (opcional) ─┘
 (somente proprietário)       tarefas, eventos, incidentes, correções)
```
- **Fila no banco** (`agent_tasks`): prioridade, `run_after`, deduplicação, até 3 tentativas com backoff exponencial (30 s, 60 s…, máx. 30 min). **Reserva atômica**: vários workers podem rodar em paralelo sem executar a mesma tarefa (testado com 4 threads).
- **Uma tarefa por agente por vez**; concorrência total configurável (`--concurrency`).
- **Eventos** (`agent_events`): cada início, passo, dado encontrado, entrega entre agentes, erro, correção, teste e conclusão. O escritório virtual desenha **somente** esses eventos.
- **Heartbeat** (`worker_heartbeats`): worker sem sinal por 3 min é considerado parado; o RECOVERY AGENT reenfileira as tarefas dele.
- **Pausa cooperativa**: a tarefa em execução para no próximo passo e volta para a fila; agente pausado não recebe tarefas.
- **Custos**: nenhum agente consome IA paga nesta configuração (custo de tokens não aplicável). Intervalos, deduplicação e o ZEUS MASTER evitam execuções repetidas sem necessidade.

## 2. Os 18 agentes (rotinas reais)
| Agente | Intervalo | O que faz de verdade | Quando aguarda |
|---|---|---|---|
| ZEUS MASTER | 5 min | Verifica a agenda de cada agente e **distribui** as tarefas vencidas (entregas visíveis no escritório), cancela tarefas duplicadas (conflitos), consolida a última hora | — |
| RADAR GLOBAL | 60 min | Executa os monitores de mercado vencidos (Meta Ad Library); entrega anúncios novos ao TREND DETECTOR, CREATIVE ANALYST e DATA VALIDATOR | Sem monitores; sem token da Ad Library |
| META INTELLIGENCE | 6 h | Sincroniza as contas Meta Ads autorizadas; mede peças novas e mudanças da Ad Library em 24 h | Sem credenciais Meta |
| CREATIVE ANALYST | 3 h | Agrupa anúncios semelhantes (TF-IDF), mede promessas, provas, CTAs e estruturas. Não gera vídeos | Sem anúncios reais |
| OFFER HUNTER | 3 h | Ofertas (domínios) observadas pela primeira vez nos últimos 7 dias. Não raspa páginas externas | — |
| TREND DETECTOR | 2 h | Compara 7 dias × 7 anteriores por oferta, nicho e anunciante; gera alertas de mercado | — |
| PERFORMANCE AGENT | 6 h | Resultado de 7 dias de cada cliente com campanhas; alertas de CPA, ROAS, margem e lucro | Sem clientes conectados |
| CHECKOUT MONITOR | 1 h | Estados das conexões, conexões sem eventos há 3 dias, erros de autenticação, reenvios, inconsistências de vendas; abre incidente se houver webhook de assinatura com falha | — |
| DATA VALIDATOR | 4 h | Registros incompletos, conteúdo duplicado, fontes desatualizadas, nota de qualidade | Sem dados |
| COMPETITOR WATCHER | 4 h | Peças novas e mudanças dos anunciantes monitorados em 24 h. Nunca estima vendas | Sem concorrentes configurados |
| REPORT GENERATOR | 24 h | Relatório consolidado interno com o último resultado de todos os agentes | — |
| SYSTEM GUARDIAN | 5 min | Integridade do banco, disco, workers sem heartbeat, tarefas presas, erros recentes, fontes fora; abre incidentes e aciona agentes | — |
| BUG HUNTER | 10 min | Agrupa exceções novas por assinatura (tipo + local), diagnostica e classifica o risco | — |
| AUTO FIXER | 15 min | Executa procedimentos nível 1; prepara patches nível 2 em ramo git isolado | — |
| CODE REVIEWER | 1 h | Revisa patches: padrões proibidos, remoção de asserções, migrações alteradas, compilação, tamanho | — |
| TEST AGENT | 24 h | Valida cada correção; roda a suíte de regressão em ambiente limpo (banco temporário, sem credenciais) | Suíte indisponível no servidor |
| RECOVERY AGENT | 10 min | Workers parados → tarefas reenfileiradas; fontes fora → novas tentativas com backoff (15 min, dobrando, máx. 12 h); agentes em erro → reinício | — |
| SECURITY GUARDIAN | 1 h | Sandbox em produção, proprietário configurado, CORS, administradores fora da lista autorizada, picos de login falho, assinaturas inválidas, tentativas de acesso à área privada. Não altera nada | — |

## 3. Autocorreção (ZEUS AUTONOMOUS SELF-HEALING)
Fluxo: erro → registro (`app_errors`) → BUG HUNTER/SYSTEM GUARDIAN abre **incidente** → diagnóstico e risco → procedimento → **TEST AGENT valida** → resolvido, ou **rollback** + escalonamento + e-mail ao proprietário.

**Nível 1 — automático, sempre validado:**
| Procedimento | Gatilho | Validação | Rollback |
|---|---|---|---|
| Liberar tarefas presas | tarefa em execução há mais de 15 min | nenhuma das tarefas segue presa | restaura o estado anterior |
| Reprocessar webhooks de assinatura | webhooks com falha | menos falhas que antes | idempotente |
| Checkpoint do banco (WAL) | "database is locked" | `quick_check` ok | — |
| Novas tentativas de fontes | falhas de comunicação externa | monitores reagendados | restaura agendas |
| Reiniciar agente | falhas repetidas na rotina de um agente | agente volta a "aguardando" | — |

**Nível 2 — patch isolado, aprovação obrigatória:** patch (enviado pelo proprietário na central) → AUTO FIXER cria `git worktree` + ramo `zeus-fix/…` (o código principal fica intocado) → CODE REVIEWER → TEST AGENT roda a suíte no ramo → **aguardando sua aprovação** → aprovar faz merge (`--no-ff`) → **rollback** disponível (`git revert` do merge). Exceções desconhecidas geram automaticamente uma proposta "aguardando patch". A geração automática de patch por IA **não está ativa** (exige integração com um modelo de IA; não implementada nem testada).

**Nível 3 — nunca automático:** dados de clientes, cobrança, reembolsos, credenciais, permissões, segurança crítica, integridade do banco, disco cheio. O agente abre o incidente e notifica; aprovar apenas registra a decisão; a ação é manual.

Testes automatizados cobrem: fluxo completo nível 1, rollback quando a validação falha, agrupamento e escalonamento do BUG HUNTER, nível 3 sem alteração de permissão, e pipeline nível 2 completo num repositório git real (patch bom → aprovado → aplicado → revertido; patch que desativa teste → barrado na revisão).

## 4. Manual do ZEUS AI COMMAND CENTER
Acesso: entre com um e-mail listado em `ZEUS_OWNER_EMAILS` → menu **⚡ Central do proprietário**.
- **Escritório**: 4 salas (Coordenação, Inteligência de Mercado, Operações, Engenharia e Manutenção). Cada estação mostra estado real (trabalhando, aguardando tarefa, aguardando dados, aguardando credenciais, pausado, erro), tarefa atual, passo, progresso real, último resultado, contadores e tempo médio. O monitor da estação só "acende" quando o agente está trabalhando. Entregas entre agentes aparecem como uma linha animada da estação de origem à de destino, no instante do evento.
- **Atividades em tempo real**: linha do tempo (atualiza a cada 2 s), com filtro por agente; entregas mostram origem → destino, motivo e tarefa.
- **Indicadores**: ativos, aguardando, pausados, em execução, na fila, concluídas e falhas em 24 h, correções ok/pendentes, tempo médio, incidentes, workers.
- **Clique numa estação**: pausar, retomar, reiniciar, executar agora, prioridade e intervalo, histórico de tarefas (resultado, duração, tentativas, erro) e eventos.
- **Incidentes e correções**: incidentes com diagnóstico, aprovar/rejeitar/reverter correções, enviar patch nível 2.
- **Logs**: erros da aplicação, acessos à área privada (inclusive tentativas negadas) e relatórios internos.
- Aviso amarelo no topo: os agentes estão rodando só dentro do servidor local; implante o worker na nuvem para 24 h.

## 5. Privacidade (como é garantida)
- Toda rota `/api/owner/*` exige, no backend, um usuário autenticado cujo e-mail esteja em `ZEUS_OWNER_EMAILS`. Clientes, administradores comuns e visitantes recebem **404** (a área nem parece existir) e a tentativa é **auditada** (`owner_area.denied`).
- A interface da central é um **pacote JavaScript separado**, entregue pelo backend só ao proprietário. O pacote dos clientes não contém nomes de agentes, textos ou rotas da central (verificado em teste automatizado).
- Resultados comerciais (alertas, oportunidades) continuam disponíveis aos clientes sem nenhuma menção aos agentes.

## 6. Operação 24 horas na nuvem
Os agentes só funcionam 24 h se o serviço **worker** estiver implantado num servidor. Ver `deployment/docker-compose.yml` (serviços `web`, `worker`, `caddy`, `backup`) e `docs/IMPLANTACAO.md`.
- `web` com `ZEUS_AGENTS_IN_PROCESS=0`; `worker` = `python backend/worker.py --concurrency 4`, reiniciado automaticamente pelo Docker.
- **Testado localmente**: web e worker em processos separados compartilhando o banco (12 tarefas concluídas pelo worker); queda forçada do worker (`kill -9`) → novo worker assume e o RECOVERY AGENT reenfileira a tarefa interrompida.
- **Não implantado** ainda: depende de servidor e domínio do proprietário.
