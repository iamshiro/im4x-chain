# im4x-chain: installation on Windows. Started by install.cmd (double-click).
# Installs uv if needed, the im4x-chain CLI from this folder, copies the REAPER scripts and
# creates the settings file. Run it again from a newer archive to update.
param([switch]$FromCmd, [switch]$NonInteractive)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8   # paths from the CLI may be non-Latin
$env:PYTHONUTF8 = '1'
$src = $PSScriptRoot
$code = 0
$interactive = -not $NonInteractive -and [Environment]::UserInteractive -and -not [Console]::IsInputRedirected
function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }

try {
    Step 'uv (устанавливает Python и библиотеки)'
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        Write-Host 'uv уже установлен'
    } else {
        Write-Host 'Устанавливаю uv (права администратора не нужны)...'
        powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
        if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv не установился' }
    }

    Step 'CLI im4x-chain'
    & uv tool install --force --reinstall "$src"
    if ($LASTEXITCODE -ne 0) { throw "uv tool install завершился с кодом $LASTEXITCODE" }
    # Windows PowerShell treats redirected native stderr as an error, even on exit 0.
    & uv tool update-shell
    if ($LASTEXITCODE -ne 0) {
        Write-Warning 'Не удалось обновить PATH. При необходимости добавьте каталог CLI в PATH вручную.'
    }
    $cli = Join-Path $env:USERPROFILE '.local\bin\im4x-chain.exe'
    if (-not (Test-Path $cli)) { $cli = (Get-Command im4x-chain -ErrorAction Stop).Source }
    Write-Host "Установлен: $cli"

    Step 'Скрипты REAPER'
    $reaper = Join-Path $env:APPDATA 'REAPER'
    if (Test-Path $reaper) {
        $dst = Join-Path $reaper 'Scripts\im4x_chain'
        New-Item -ItemType Directory -Force -Path $dst | Out-Null
        Copy-Item -Path (Join-Path $src 'im4x_chain\*') -Destination $dst -Recurse -Force
        Write-Host "Скопированы в $dst"
    } else {
        Write-Host "REAPER не найден в $reaper - скопируйте папку im4x_chain в папку Scripts REAPER вручную"
        Write-Host '(в REAPER: Options -> Show REAPER resource path).'
    }

    Step 'Настройки'
    $cfg = (& $cli config --path | Out-String).Trim()
    if ($LASTEXITCODE -ne 0) { throw "Не удалось определить путь к файлу настроек (код $LASTEXITCODE)" }
    if (Test-Path -LiteralPath $cfg) {
        Write-Host "Файл настроек уже есть: $cfg"
    } else {
        & $cli config --init
        if ($LASTEXITCODE -ne 0) { throw "Не удалось создать файл настроек (код $LASTEXITCODE)" }
    }

    $setupOffered = Join-Path $env:APPDATA 'im4x-chain\rx-setup-offered'
    if ($FromCmd -and $interactive -and -not (Test-Path -LiteralPath $setupOffered)) {
        $openSetup = Read-Host 'Настроить плагины RX в этом терминале? [y/N] (Enter — пропустить)'
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $setupOffered) | Out-Null
        New-Item -ItemType File -Path $setupOffered -Force | Out-Null
        if ($openSetup -match '^\s*(y|yes|д|да)\s*$') {
            & $cli setup-rx
            if ($LASTEXITCODE -ne 0) { Write-Warning 'Настройка RX завершилась с ошибкой.' }
        }
    }

    Step 'Готово'
    Write-Host 'В REAPER один раз: Actions -> Show action list -> New action -> Load ReaScript...'
    Write-Host 'и выберите im4x_chain_overwrite.lua и im4x_chain_take.lua из папки Scripts\im4x_chain.'
    Write-Host 'Команда im4x-chain работает в новых окнах терминала.'
    Write-Host 'Настроить плагины RX позже: im4x-chain setup-rx'
} catch {
    Write-Host "`nОшибка: $_" -ForegroundColor Red
    $code = 1
}
if ($interactive) { Read-Host "`nНажмите Enter, чтобы закрыть" }
exit $code
