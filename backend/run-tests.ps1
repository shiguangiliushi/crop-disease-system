# ============================================================================
# 一键跑完整后端测试（第 526 批）
# ============================================================================
# 存在的原因很简单：完整套件要列 17 个测试模块，手打必错；而且必须用
# `settings_test`（MD5 哈希）才跑得动 —— 用默认设置要 40 分钟以上。
#
# 用法（在 backend 目录下）：
#
#   .\run-tests.ps1                 # 并行跑全量（约 40 秒）
#   .\run-tests.ps1 -Serial         # 串行跑（排查偶发失败时用，约 70 秒）
#   .\run-tests.ps1 -Coverage       # 带覆盖率报告（约 2 分 45 秒，门槛 60%）
#   .\run-tests.ps1 api.tests_guest # 只跑指定模块（跑得快，改哪测哪）
#
# 脚本自己负责设置/清除 DJANGO_SETTINGS_MODULE —— 不会污染你的终端环境
# （留着它去 runserver 会用 MD5 校验密码，那不是你想要的行为）。
# ============================================================================

[CmdletBinding()]
param(
    [switch]$Serial,
    [switch]$Coverage,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Modules
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

$python = Join-Path $PSScriptRoot 'venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    Write-Host "找不到虚拟环境：$python" -ForegroundColor Red
    Write-Host "先在 backend 目录建环境：python -m venv venv; .\venv\Scripts\pip install -r requirements.txt" -ForegroundColor Yellow
    exit 1
}

# 没指定模块就自动收集 api.tests*（顺序稳定，便于比对）
if (-not $Modules -or $Modules.Count -eq 0) {
    $Modules = Get-ChildItem -LiteralPath 'api' -Filter 'tests*.py' |
        Sort-Object Name |
        ForEach-Object { 'api.' + $_.BaseName }
}

$previousSettings = $env:DJANGO_SETTINGS_MODULE
$env:DJANGO_SETTINGS_MODULE = 'crop_disease_backend.settings_test'

try {
    Write-Host "模块（$($Modules.Count) 个）：$($Modules -join ' ')" -ForegroundColor Cyan

    # Django 会把 "Creating test database..." 打到 stderr；在 PowerShell 里
    # $ErrorActionPreference=Stop 会把任何 stderr 当成异常直接中断 —— 所以
    # 调外部程序前改成 Continue，靠 $LASTEXITCODE 判断成败。
    $ErrorActionPreference = 'Continue'

    $args = @('manage.py', 'test') + $Modules + @('--noinput')
    if (-not $Serial) { $args += @('--parallel', '4') }

    $watch = [System.Diagnostics.Stopwatch]::StartNew()

    if ($Coverage) {
        & $python -m coverage run --source=api @args
        if ($LASTEXITCODE -ne 0) { Write-Host "❌ 测试失败" -ForegroundColor Red; exit $LASTEXITCODE }
        & $python -m coverage report -m
        $code = $LASTEXITCODE
    } else {
        & $python @args
        $code = $LASTEXITCODE
    }

    $watch.Stop()
    Write-Host ("耗时：{0:N0} 秒" -f $watch.Elapsed.TotalSeconds) -ForegroundColor Cyan
    if ($code -ne 0) { Write-Host "❌ 有失败（退出码 $code）" -ForegroundColor Red }
    else { Write-Host "✅ 全部通过" -ForegroundColor Green }
    exit $code
}
finally {
    # 恢复原来的环境变量（原来没有就删掉）
    if ($null -eq $previousSettings) { Remove-Item Env:DJANGO_SETTINGS_MODULE -ErrorAction SilentlyContinue }
    else { $env:DJANGO_SETTINGS_MODULE = $previousSettings }
}
