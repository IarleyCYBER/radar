# Teste automatizado do instalador: instala em modo silencioso, verifica executável e atalho,
# abre o app por 15 s (verifica que não fecha com erro) e desinstala.
param([string]$InstallerDir = "dist")
$ErrorActionPreference = "Stop"
$exe = Get-ChildItem -Path $InstallerDir -Filter "*setup.exe" -Recurse | Select-Object -First 1
if (-not $exe) { throw "Instalador não encontrado em $InstallerDir" }
Write-Host "Instalando $($exe.FullName)"
Start-Process -FilePath $exe.FullName -ArgumentList "/S" -Wait
$installDir = Join-Path $env:LOCALAPPDATA "ZEUS RADAR INTELIGENTE"
$app = Join-Path $installDir "zeus-radar.exe"
if (-not (Test-Path $app)) { throw "Executável não encontrado após instalação: $app" }
$shortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) "ZEUS RADAR INTELIGENTE.lnk"
if (-not (Test-Path $shortcut)) { throw "Atalho na área de trabalho não criado" }
$p = Start-Process -FilePath $app -PassThru
Start-Sleep -Seconds 15
if ($p.HasExited) { throw "O aplicativo encerrou inesperadamente (código $($p.ExitCode))" }
Stop-Process -Id $p.Id -Force
$uninst = Join-Path $installDir "uninstall.exe"
Start-Process -FilePath $uninst -ArgumentList "/S" -Wait
Start-Sleep -Seconds 5
if (Test-Path $shortcut) { throw "Atalho não removido na desinstalação" }
Write-Host "OK: instalação, abertura, atalho e desinstalação verificados."
