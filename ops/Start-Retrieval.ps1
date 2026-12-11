param([switch]$Prepare)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $projectRoot 'data/runtime'
$qdrantDir = Join-Path $runtime 'qdrant'
$ollamaDir = Join-Path $runtime 'ollama'
New-Item -ItemType Directory -Path $qdrantDir, $ollamaDir -Force | Out-Null
$qdrant = Join-Path $qdrantDir 'qdrant.exe'
$qdrantUrl = 'http://127.0.0.1:6333'
$ollamaUrl = 'http://127.0.0.1:11435'
$model = 'qwen3-embedding:0.6b'
$pathDigest = [Convert]::ToHexString(
    [Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($projectRoot))
).Substring(0, 12).ToLowerInvariant()
$qdrantStore = Join-Path ([IO.Path]::GetTempPath()) "zx-qdrant-$pathDigest"

function Read-RetrievalEndpoint($Endpoint) {
    try { Invoke-RestMethod -Uri $Endpoint -TimeoutSec 2 }
    catch { $null }
}

function Wait-RetrievalEndpoint($Endpoint, $Process) {
    for ($attempt = 0; $attempt -lt 40; $attempt++) {
        $result = Read-RetrievalEndpoint $Endpoint
        if ($null -ne $result) { return $result }
        if ($Process.HasExited) { throw "服务已退出，请检查 $runtime 下的日志。" }
        Start-Sleep -Milliseconds 250
    }
    throw "服务尚未就绪 $Endpoint"
}

$qdrantInfo = Read-RetrievalEndpoint $qdrantUrl
if ($null -eq $qdrantInfo) {
    if (!(Test-Path -LiteralPath $qdrant)) {
        if (!$Prepare) { throw '请先使用 -Prepare 下载 Qdrant 发布件。' }
        $zip = Join-Path $qdrantDir 'qdrant-1.20.3.zip'
        Invoke-WebRequest -Uri 'https://github.com/qdrant/qdrant/releases/download/v1.20.3/qdrant-x86_64-pc-windows-msvc.zip' -OutFile $zip
        if ((Get-FileHash -LiteralPath $zip).Hash -ne '209ccb4f18e78d3b04f8b180658a6b9977261f4745a0f2bafc1425fe400c99b5') {
            throw 'Qdrant 发布件 SHA-256 校验失败。'
        }
        Expand-Archive -LiteralPath $zip -DestinationPath $qdrantDir
        Remove-Item -LiteralPath $zip
    }
    $env:QDRANT__SERVICE__HOST = '127.0.0.1'
    $env:QDRANT__SERVICE__HTTP_PORT = '6333'
    $env:QDRANT__TELEMETRY_DISABLED = 'true'
    $env:QDRANT__STORAGE__STORAGE_PATH = Join-Path $qdrantStore 'db'
    $env:QDRANT__STORAGE__SNAPSHOTS_PATH = Join-Path $qdrantStore 'snapshots'
    $process = Start-Process -FilePath $qdrant -WorkingDirectory $qdrantDir -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $qdrantDir 'server.log') -RedirectStandardError (Join-Path $qdrantDir 'server-error.log')
    $qdrantInfo = Wait-RetrievalEndpoint $qdrantUrl $process
}
if ($qdrantInfo.version -ne '1.20.3') { throw '本机 6333 端口未运行项目固定版本 Qdrant 1.20.3。' }

$tags = Read-RetrievalEndpoint "$ollamaUrl/api/tags"
$ollama = (Get-Command ollama.exe -ErrorAction Stop).Source
$env:OLLAMA_HOST = '127.0.0.1:11435'
$env:OLLAMA_MODELS = Join-Path $ollamaDir 'models'
if ($null -eq $tags) {
    $process = Start-Process -FilePath $ollama -ArgumentList 'serve' -WorkingDirectory $ollamaDir -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $ollamaDir 'server.log') -RedirectStandardError (Join-Path $ollamaDir 'server-error.log')
    $tags = Wait-RetrievalEndpoint "$ollamaUrl/api/tags" $process
}
if ($model -notin $tags.models.name) {
    if (!$Prepare) { throw "嵌入模型 $model 未就绪。首次运行请使用 -Prepare。" }
    & $ollama pull $model
    if ($LASTEXITCODE -ne 0) { throw '嵌入模型下载失败。' }
}
$policyUrl = $env:GROUP8_POLICY_OLLAMA_URL
if ($env:GROUP8_POLICY_MODEL -and (!$policyUrl -or $policyUrl.TrimEnd('/') -eq $ollamaUrl) -and $env:GROUP8_POLICY_MODEL -notin $tags.models.name) {
    if (!$Prepare) { throw "政策问答模型 $env:GROUP8_POLICY_MODEL 未就绪。首次运行请使用 -Prepare。" }
    & $ollama pull $env:GROUP8_POLICY_MODEL
    if ($LASTEXITCODE -ne 0) { throw '政策问答模型下载失败。' }
}
Write-Output "Qdrant $qdrantUrl，Ollama $ollamaUrl，嵌入模型 $model"
