# Проверка установщика расширений для браузера (вкладка «Плагины → Для браузера») на Windows-машине GitHub:
# скачивает настоящий релиз лаунчера, проверяет сумму и файлы, повторную установку, отказ от опасных архивов, удаление.
# Запускать ПОСЛЕ слияния в main (нужен релиз с MaskPlus-extension.zip).
param([string]$Out = 'results-browser')
New-Item -ItemType Directory -Force $Out | Out-Null
$outFull = (Resolve-Path $Out).Path
$log = Join-Path $outFull 'run.txt'
function Say($t) { $t | Tee-Object -FilePath $log -Append }
$exe = (Resolve-Path 'out-test/BattleLauncher.exe').Path

$p = Start-Process -FilePath $exe -ArgumentList "--selftest-browser=$(Join-Path $outFull 'self')" -PassThru
if (-not $p.WaitForExit(240000)) { $p.Kill(); Say 'selftest-browser: не завершился за 4 минуты' } else { Say "selftest-browser: код $($p.ExitCode)" }
$rep = Join-Path $outFull 'self/report.txt'
if (Test-Path $rep) { Get-Content $rep | ForEach-Object { Say $_ } } else { Say 'report.txt не появился' }

# Обновление плагина не должно его выключать: настоящий релиз Icon Plus ставится, запускается, обновляется поверх работающего и запускается снова
Say ''
Say '=== обновление работающего плагина ==='
$upd = Join-Path $outFull 'update'
$p2 = Start-Process -FilePath $exe -ArgumentList "--selftest-update=$upd" -PassThru
if (-not $p2.WaitForExit(300000)) { $p2.Kill(); Say 'selftest-update: не завершился за 5 минут' } else { Say "selftest-update: код $($p2.ExitCode)" }
$rep2 = Join-Path $upd 'report.txt'
if (Test-Path $rep2) { Get-Content $rep2 | ForEach-Object { Say $_ } } else { Say 'report.txt обновления не появился' }

# Очередь менеджера обновлений: по одной, отмена ожидающих, причины неудач, подписи фаз (без окна и без сети)
Say ''
Say '=== очередь менеджера обновлений ==='
$ops = Join-Path $outFull 'ops'
$p3 = Start-Process -FilePath $exe -ArgumentList "--selftest-ops=$ops" -PassThru
if (-not $p3.WaitForExit(120000)) { $p3.Kill(); Say 'selftest-ops: не завершился за 2 минуты' } else { Say "selftest-ops: код $($p3.ExitCode)" }
$rep3 = Join-Path $ops 'report.txt'
if (Test-Path $rep3) { Get-Content $rep3 | ForEach-Object { Say $_ } } else { Say 'report.txt очереди не появился' }

# Установка программы из архива (Ghost Shell Gram): раскладка, обновление поверх, архивы с подвохом
Say ''
Say '=== установка из архива ==='
$zp = Join-Path $outFull 'zip'
$p5 = Start-Process -FilePath $exe -ArgumentList "--selftest-zip=$zp" -PassThru
if (-not $p5.WaitForExit(120000)) { $p5.Kill(); Say 'selftest-zip: не завершился за 2 минуты' } else { Say "selftest-zip: код $($p5.ExitCode)" }
$rep5 = Join-Path $zp 'report.txt'
if (Test-Path $rep5) { Get-Content $rep5 | ForEach-Object { Say $_ } } else { Say 'report.txt архива не появился' }

# Самообновление лаунчера: новый выпуск находится прямыми адресами github.com (без лимита API), «не новее» не предлагается
Say ''
Say '=== самообновление лаунчера ==='
$su = Join-Path $outFull 'selfupdate'
$p4 = Start-Process -FilePath $exe -ArgumentList "--selftest-selfupdate=$su" -PassThru
if (-not $p4.WaitForExit(120000)) { $p4.Kill(); Say 'selftest-selfupdate: не завершился за 2 минуты' } else { Say "selftest-selfupdate: код $($p4.ExitCode)" }
$rep4 = Join-Path $su 'report.txt'
if (Test-Path $rep4) { Get-Content $rep4 | ForEach-Object { Say $_ } } else { Say 'report.txt самообновления не появился' }
