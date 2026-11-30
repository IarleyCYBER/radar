# Funcionalidades — ZEUS RADAR INTELIGENTE

Legenda: ✅ concluído e testado · 🟡 implementado, testado só com simulação ou dependente de credencial · ⛔ não implementado / não executado

## Plataforma e conta
| Funcionalidade | Estado |
|---|---|
| Cadastro com aceite de termos e privacidade, consentimentos versionados | ✅ |
| Login, bloqueio por tentativas, rate limit, sair de todos os dispositivos | ✅ |
| Recuperação de senha (link de uso único, 1 h) | ✅ (e-mail via SMTP 🟡 sem servidor SMTP configurado) |
| Modo simples / avançado, onboarding de 5 etapas que pode ser pulado, ajuda contextual (i) | ✅ |
| Navegação com 6 áreas, pesquisa central em linguagem natural | ✅ |
| Tema escuro, responsivo (desktop e celular), acessibilidade (rótulos, foco, teclado, tabelas para leitores de tela) | ✅ |
| Internacionalização: pt-BR completo; en/es na navegação e termos comuns | ✅ / 🟡 (textos das páginas ainda em pt-BR) |
| Aviso de falta de conexão | ✅ |

## Mercado
| Funcionalidade | Estado |
|---|---|
| GLOBAL TREND RADAR: produtos/ofertas, nichos, anunciantes, países; filtros de termo, país/região, nicho, idioma, período, produtos digitais | ✅ |
| Trend Score e Data Confidence explicáveis (clique mostra componentes, pesos e valores observados) | ✅ |
| "AMOSTRA INSUFICIENTE PARA UMA CONCLUSÃO CONFIÁVEL." | ✅ |
| Detalhe com evolução histórica (novos anúncios e anúncios vistos por coleta) e evidências com link do original | ✅ |
| Monitores programados (termos, países, anunciantes, frequência ≥ 6 h), snapshots, detecção de mudanças, deduplicação, registro de indisponibilidade, fonte desatualizada | ✅ |
| Coleta real da Meta Ad Library | 🟡 requer token; cobertura comercial só na UE |
| Provedor externo de anúncios | ⛔ arquitetura pronta; nenhum provedor contratado |
| Criativos: gancho, promessas, provas sociais, CTA, estrutura de copy, formato, padrões, agrupamento textual (TF-IDF) | ✅ |
| Agrupamento visual de criativos | ⛔ a API oficial não fornece as mídias |

## Performance própria
| Funcionalidade | Estado |
|---|---|
| Performance Center: conta → campanha → conjunto → anúncio; período, filtros; todas as métricas pedidas (investimento, impressões, alcance, cliques, CPC, CPM, CTR, frequência, conversões, CPA, receita, ROAS, ROI, lucro, margem, ticket) | ✅ |
| Contas diferentes sempre identificadas | ✅ |
| Performance Score | ✅ |
| Meta Ads Marketing API (OAuth, contas, insights diários) | 🟡 requer App da Meta com ads_read |
| Webhooks de checkout: Hotmart, Kiwify, Eduzz, Monetizze, Stripe, Shopify, WooCommerce | 🟡 testados com payloads de exemplo |
| Rastreamento de cliques (UTMs, click id, visitante), script de página, eventos deduplicados | ✅ |
| Atribuição configurável (último clique, primeiro clique, linear, janela) | ✅ |
| Receita bruta, líquida, lucro líquido; custos únicos e mensais; reembolsos e chargebacks | ✅ |
| Conciliação checkout × plataforma, vendas sem campanha, cliques desconhecidos | ✅ |
| Importação CSV (vendas, custos, métricas, anúncios) com validação e registro de origem | ✅ |
| Envio de conversões à Meta (CAPI), Google Ads, GA4 | ⛔ etapa posterior |

## Oportunidades, alertas, relatórios, IA
| Funcionalidade | Estado |
|---|---|
| Oportunidades (8 tipos) com justificativa e evidências; salvar e anotar | ✅ |
| Alertas (11 tipos) com razão e dados de origem; regras configuráveis; sem duplicar | ✅ |
| Relatórios (8 tipos) em PDF e CSV, com fonte, período e marcação de demonstração | ✅ |
| Interpretação de pesquisas por regras | ✅ |
| Refinamento por IA (somente filtros validados, nunca métricas) | 🟡 requer ANTHROPIC_API_KEY; não testado com chave |

## Comercial
| Funcionalidade | Estado |
|---|---|
| Plano único ZEUS RADAR PRO R$ 69,90/mês, 7 dias grátis, renovação mensal | ✅ |
| Cobrança somente após autorização expressa; nada cobrado no teste; aviso antes do fim | ✅ |
| Cancelamento simples (no teste: acesso até o fim, sem cobrança) | ✅ |
| Minha assinatura (plano, valor, início do teste, dias restantes, próxima cobrança, histórico, forma de pagamento) | ✅ |
| **Mercado Pago** (assinatura recorrente, início no fim do teste, webhooks validados + consulta à API, renovação, falha, cancelamento, estorno, idempotência) | 🟡 testado com API simulada no formato oficial; requer credenciais do proprietário |
| Stripe (alternativo) | 🟡 testado com simulação; requer chaves |
| Sandbox de pagamentos para desenvolvimento (desligado em produção) | ✅ |
| Painel admin: métricas comerciais (MRR sem testes), usuários, assinaturas, pagamentos, webhooks, fontes, erros, infraestrutura, planos, limites | ✅ |

## Operação
| Funcionalidade | Estado |
|---|---|
| Segurança (scrypt, JWT revogável, Fernet, CSP, isolamento por organização, auditoria) | ✅ |
| LGPD (exportação, exclusão, retenção, pseudonimização) | ✅ (textos jurídicos a revisar) |
| Backup com verificação de integridade | ✅ |
| Docker + HTTPS automático (Caddy) | 🟡 arquivos prontos; não executados aqui (sem Docker) |
| PostgreSQL | 🟡 esquema validado no PG 16; adaptador de execução não testado |
| App desktop Tauri 2, instalador .exe, atalho, desinstalador, atualizações | ⛔ não compilado aqui; projeto e CI prontos |
| Backup e **restauração** com verificação | ✅ |
| Fuso de negócio único (America/Sao_Paulo) | ✅ (corrige divergência de datas entre 21h e 0h) |

## Área privada do proprietário (ZEUS)
| Funcionalidade | Estado |
|---|---|
| 18 agentes com rotinas reais sobre os serviços do ZEUS | ✅ |
| Fila com reserva atômica, prioridade, deduplicação, novas tentativas com backoff, uma tarefa por agente | ✅ |
| Heartbeat de workers, pausa cooperativa, retomar, reiniciar, executar agora, prioridade e intervalo | ✅ |
| Escritório virtual (4 salas, 18 estações) refletindo eventos reais; entregas animadas entre agentes; linha do tempo; indicadores | ✅ |
| Incidentes, correções nível 1 com validação e rollback, nível 2 em ramo git isolado com revisão, testes, aprovação e rollback, nível 3 só por decisão do proprietário | ✅ |
| Privacidade: 404 para não proprietários, auditoria, pacote de interface separado | ✅ |
| Worker separado para 24 h + recuperação de queda | ✅ testado localmente; ⛔ não implantado na nuvem |
| Geração automática de patch por IA | ⛔ não implementada |
| Consumo de tokens/custo de IA | não aplicável (nenhum agente usa IA paga) |
