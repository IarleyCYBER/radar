# ZEUS RADAR INTELIGENTE

Plataforma SaaS de inteligência de mercado (anúncios, ofertas, tendências, criativos) e de performance (campanhas, vendas conciliadas, lucro real), com dados verificáveis: fonte, data, período, método e confiança em cada informação. Nada é inventado; amostras pequenas mostram **"AMOSTRA INSUFICIENTE PARA UMA CONCLUSÃO CONFIÁVEL."**

Inclui uma **área privada do proprietário** (ZEUS AI COMMAND CENTER) com 18 agentes que executam rotinas reais, autocorreção em 3 níveis e escritório virtual em tempo real — invisível para os clientes.

## Estado da entrega
| Item | Estado |
|---|---|
| Backend, banco (4 migrações aditivas), 6 áreas, modos simples/avançado | **Pronto e testado** |
| Testes | **65 testes de backend + 19 passos E2E (Chromium) aprovados** |
| Assinatura ZEUS RADAR PRO R$ 69,90 + 7 dias via **Mercado Pago** | **Testado com API simulada no formato oficial e assinatura HMAC real**; falta credencial de teste do proprietário |
| Agentes, central privada, autocorreção, worker 24 h | **Implementado e testado localmente**; operação 24 h depende de implantar o worker na nuvem |
| Checkouts (7 plataformas) | Testados com payloads de exemplo; nenhum com conta real |
| Meta Ad Library / Marketing API | Testados com respostas simuladas; dependem de credenciais |
| App desktop Tauri 2 + instalador .exe | **Não compilado aqui**; workflow do GitHub compila e testa a instalação |

Detalhes: [docs/AUDITORIA_ZEUS.md](docs/AUDITORIA_ZEUS.md) · [docs/FUNCIONALIDADES.md](docs/FUNCIONALIDADES.md)

## Rodar no seu PC (Windows)
Requer **Python 3.13** (o 3.15 ainda não tem todas as bibliotecas). Extraia o zip e dê dois cliques em `INICIAR_ZEUS_RADAR.bat`, ou no PowerShell, dentro da pasta:
```powershell
py -3.13 -m pip install -r backend\requirements.txt
$env:ZEUS_OWNER_EMAILS="seu-email@exemplo.com"; py -3.13 backend\run.py
```
Abra http://127.0.0.1:8765. Para manter seus dados de uma instalação anterior, copie a pasta `build\data` antiga para dentro da nova.

## Documentação
[Manual do usuário](docs/MANUAL_USUARIO.md) · [Manual administrativo](docs/MANUAL_ADMIN.md) · [Agentes, central, autocorreção e 24 h](docs/AGENTES.md) · [Mercado Pago](docs/MERCADO_PAGO.md) · [Webhooks](docs/WEBHOOKS.md) · [Integrações](docs/INTEGRACOES.md) · [Implantação, backup e recuperação](docs/IMPLANTACAO.md) · [Instalador Windows](docs/INSTALADOR_WINDOWS.md) · [Técnico](docs/TECNICO.md) · [Modelo de dados](docs/MODELO_DE_DADOS.md) · [Segurança](docs/SEGURANCA.md) · [LGPD](docs/LGPD.md) · [Testes](docs/RELATORIO_TESTES.md) · [Auditoria](docs/AUDITORIA_ZEUS.md)
