# Aplicativo desktop e instalador Windows

## Situação
O projeto Tauri 2 está completo em `/app` (código Rust, configuração, ícones, hooks do NSIS, permissões), mas **não foi compilado neste ambiente**: o ambiente de desenvolvimento é Linux, sem toolchain Windows e sem internet para baixar as crates do Tauri. Por isso **não há `.exe` nesta entrega**. A geração e o teste do instalador estão automatizados para rodar num runner Windows do GitHub Actions.

## O que o instalador faz
- Instalador NSIS em português, sem precisar de terminal; instala por usuário (sem permissão de administrador).
- Ícone próprio, atalho no Menu Iniciar e **atalho na área de trabalho** (hook `installer-hooks.nsh`).
- Desinstalador registrado no Windows (remove também o atalho).
- Instala o WebView2 automaticamente, se faltar.
- Instância única: abrir de novo foca a janela existente.
- **Atualizações controladas**: ao abrir, verifica uma versão nova assinada e **pergunta** antes de instalar.
- Sem tokens ou segredos: o app conhece só a URL pública da API, definida na build.
- Sem internet, a interface mostra uma faixa vermelha explicando que a conexão é necessária.

## Gerar pelo GitHub Actions (recomendado)
1. Gere o par de chaves do updater: `npx @tauri-apps/cli signer generate -w ~/.tauri/zeusradar.key`. Coloque a chave **pública** em `app/src-tauri/tauri.conf.json` (`plugins.updater.pubkey`).
2. Crie os segredos no repositório: `ADRADAR_API_URL` (ex.: `https://api.zeusradar.com.br`), `TAURI_SIGNING_PRIVATE_KEY` e `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`.
3. Ajuste o domínio da API no `csp` de `tauri.conf.json`.
4. Rode **Actions › Instalador Windows** (ou publique uma tag `v1.0.0`).
5. O job `build` gera `ZEUS RADAR INTELIGENTE_1.0.0_x64-setup.exe` e o `.sig`. O job `test-install` **instala em modo silencioso, confere o executável e o atalho, abre o app por 15 s, desinstala e confere a remoção** (`deployment/test-windows-install.ps1`).
6. Recomendado: assinar o `.exe` com um certificado de assinatura de código (evita o alerta do SmartScreen).

## Gerar numa máquina Windows
```powershell
# Pré-requisitos: Node 22, Rust (rustup), Visual Studio Build Tools (C++)
cd frontend; npm install; node build.mjs --out ../build/frontend-desktop --api https://api.zeusradar.com.br
cd ../app; npm install --no-save sharp; node make_icons.mjs; npm install; npx tauri build
# Saída: app/src-tauri/target/release/bundle/nsis/
./../deployment/test-windows-install.ps1 -InstallerDir src-tauri/target/release/bundle/nsis
```

## Observação sobre o login da Meta no desktop
A autorização da Meta abre no navegador padrão. Depois de autorizar, volte ao aplicativo e clique em **Minhas campanhas › Conexões**: as contas aparecem para seleção.

> O instalador gerado sem `ADRADAR_API_URL`/`ZEUS` configurado aponta para o servidor local (`http://127.0.0.1:8765`): mantenha `INICIAR_ZEUS_RADAR.bat` aberto. Com o servidor na nuvem, defina o segredo `ADRADAR_API_URL` no GitHub antes de gerar.
