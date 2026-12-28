# Windows 一键环境检查 + 安装（优先预编译 wheel，避免 Rust/C 编译）
# 用法：powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1
$ErrorActionPreference = "Stop"

function Test-Python($cmd) {
    try {
        $ver = & $cmd -c "import sys;print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
        return $ver.Trim()
    } catch { return $null }
}

$candidates = @("py -3.12", "python")
$chosen = $null
foreach ($c in $candidates) {
    $v = Test-Python $c
    if ($v -and [version]$v -ge [version]"3.12") { $chosen = $c; break }
}
if (-not $chosen) {
    Write-Host "未找到 Python 3.12+。请安装 64 位 Python 3.12（不要用 3.14 预览版或 32 位）。"
    Write-Host "下载：https://www.python.org/downloads/windows/"
    exit 1
}

$bits = & $chosen -c "import struct;print(struct.calcsize('P')*8)"
if ($bits.Trim() -ne "64") {
    Write-Host "检测到 32 位 Python。pydantic-core 等依赖没有 32 位 wheel，会触发源码编译。"
    Write-Host "请卸载后安装 64 位 Python 3.12，再运行本脚本。"
    exit 1
}

Write-Host "使用 Python: $chosen"
& $chosen -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt --prefer-binary

if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "安装失败。最常见原因是当前 Python 没有对应的预编译 wheel，pip 转而源码编译。"
    Write-Host "解决办法（任选其一）："
    Write-Host "  1) 安装 64 位 Python 3.12，并用它重建虚拟环境（推荐，无需 Rust/MSVC）"
    Write-Host "  2) 强制只用 wheel，若缺 wheel 会立刻给出清晰错误："
    Write-Host "     .\.venv\Scripts\python.exe -m pip install -r requirements.txt --only-binary=:all:"
    exit 1
}

& ".\.venv\Scripts\python.exe" -c "import fastapi, uvicorn, yaml, pydantic, cryptography; print('依赖自检通过')"
Write-Host ""
Write-Host "完成。启动："
Write-Host "  .\.venv\Scripts\Activate.ps1"
Write-Host "  python -m game"
# 注：部分内容可能由AI生成
