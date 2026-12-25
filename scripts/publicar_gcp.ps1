<#
.SYNOPSIS
    Publica o Constituição e o Supremo no Google Cloud Run + Firebase Hosting.
.DESCRIPTION
    Executa verificações locais (ruff + unittest), garante o snapshot SQLite verificado
    no Google Cloud Storage sem sobrescrever decisões já salvas em /revisao (a menos que
    -EnviarBanco seja informado), constrói a imagem via Cloud Build, atualiza o serviço
    Cloud Run em southamerica-east1, publica o Firebase Hosting e executa smoke tests HTTP.
.EXAMPLE
    .\scripts\publicar_gcp.ps1 -ProjectId constituicao-e-o-supremo
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectId,

    [string]$Region = 'southamerica-east1',
    [string]$ServiceName = 'constituicao-e-o-supremo',
    [string]$RepoName = 'constituicao',
    [string]$BucketName = '',
    [string]$ServiceAccountName = 'constituicao-run',
    [string]$PublicUrl = 'https://constituicaoeosupremo.com.br',
    [string]$DbLocal = 'instance/cf-stf.sqlite3',
    [string]$ObjetoGcs = 'producao/cf-stf.sqlite3',
    [switch]$EnviarBanco,
    [switch]$PularTestes,
    [switch]$PularFirebase,
    [switch]$AtualizarJobVigilancia
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if (-not $BucketName) {
    $BucketName = "$ProjectId-backups"
}

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Comando,
        [Parameter(Mandatory = $true)]
        [string[]]$Argumentos
    )
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $Comando @Argumentos | Out-Host
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
    if ($code -ne 0) {
        throw "Falha ao executar: $Comando $($Argumentos -join ' ') (exit code $code)"
    }
}

function Invoke-HttpCheck {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Url,
        [int]$StatusEsperado = 200,
        [string]$TrechoEsperado = '',
        [string]$LocationEsperada = ''
    )

    $req = [System.Net.HttpWebRequest]::Create($Url)
    $req.Method = 'GET'
    $req.AllowAutoRedirect = $false
    $req.Timeout = 20000
    $req.UserAgent = 'constituicao-smoke-check/1.0'

    $resp = $null
    try {
        try {
            $resp = [System.Net.HttpWebResponse]$req.GetResponse()
        } catch [System.Net.WebException] {
            if ($null -eq $_.Exception.Response) {
                throw "Falha de rede ao consultar $Url : $($_.Exception.Message)"
            }
            $resp = [System.Net.HttpWebResponse]$_.Exception.Response
        }

        $status = [int]$resp.StatusCode
        $location = [string]$resp.Headers['Location']
        $stream = $resp.GetResponseStream()
        $reader = New-Object System.IO.StreamReader($stream, [System.Text.Encoding]::UTF8)
        $corpo = $reader.ReadToEnd()
        $reader.Dispose()

        if ($status -ne $StatusEsperado) {
            throw "Smoke check falhou em $Url : esperado HTTP $StatusEsperado, obtido HTTP $status."
        }
        if ($LocationEsperada -and ($location -notlike "*$LocationEsperada*")) {
            throw "Smoke check falhou em $Url : Location esperada contendo '$LocationEsperada', obtida '$location'."
        }
        if ($TrechoEsperado -and ($corpo -notlike "*$TrechoEsperado*")) {
            throw "Smoke check falhou em $Url : corpo não contém '$TrechoEsperado'."
        }

        Write-Host "  [OK] $Url -> HTTP $status"
        return $corpo
    } finally {
        if ($null -ne $resp) {
            $resp.Close()
        }
    }
}

Write-Host "=== Publicação GCP - Constituição e o Supremo ==="
Write-Host "Projeto: $ProjectId | Serviço: $ServiceName ($Region) | URL pública: $PublicUrl"

if (-not (Get-Command gcloud -ErrorAction SilentlyContinue)) {
    throw 'CLI gcloud não encontrada no PATH.'
}

if (-not $PularTestes) {
    Write-Host "1/6 Validando lint, formato e testes automatizados..."
    Invoke-Checked -Comando 'uv' -Argumentos @('run', '--locked', 'ruff', 'check', '.')
    Invoke-Checked -Comando 'uv' -Argumentos @('run', '--locked', 'ruff', 'format', '--check', '.')
    Invoke-Checked -Comando 'uv' -Argumentos @('run', '--locked', 'python', '-X', 'utf8', '-m', 'unittest', 'discover', '-s', 'tests', '-v')
} else {
    Write-Host "1/6 Testes locais pulados por -PularTestes."
}

$gcsDbUri = "gs://$BucketName/$ObjetoGcs"
$gcsShaUri = "$gcsDbUri.sha256"

Write-Host "2/6 Verificando snapshot SQLite em $gcsDbUri..."
$prevEap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'; try { & gcloud storage ls $gcsDbUri --project $ProjectId *>$null } finally { $ErrorActionPreference = $prevEap }
$snapshotExisteNoGcs = ($LASTEXITCODE -eq 0)

if (-not $snapshotExisteNoGcs -or $EnviarBanco) {
    if (-not (Test-Path -LiteralPath $DbLocal)) {
        throw "Banco local não encontrado em '$DbLocal'. Gere o banco com 'python -m constituicao.ingestao' antes do primeiro deploy."
    }

    $tmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("cf-deploy-" + [System.Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tmpDir | Out-Null
    $tmpDb = Join-Path $tmpDir 'cf-stf.sqlite3'
    $tmpSha = "$tmpDb.sha256"
    try {
        Write-Host "Gerando backup consistente e validado de $DbLocal..."
        Invoke-Checked -Comando 'uv' -Argumentos @('run', '--locked', 'python', '-X', 'utf8', '-m', 'constituicao.backup', 'criar', $tmpDb, '--db', $DbLocal)
        Write-Host "Enviando snapshot e checksum SHA-256 ao GCS..."
        Invoke-Checked -Comando 'gcloud' -Argumentos @('storage', 'cp', $tmpDb, $gcsDbUri, '--project', $ProjectId, '--quiet')
        Invoke-Checked -Comando 'gcloud' -Argumentos @('storage', 'cp', $tmpSha, $gcsShaUri, '--project', $ProjectId, '--quiet')
    } finally {
        if (Test-Path -LiteralPath $tmpDir) {
            Remove-Item -LiteralPath $tmpDir -Recurse -Force
        }
    }
} else {
    Write-Host "Snapshot já existente no GCS preservado (use -EnviarBanco apenas quando desejar substituir explicitamente)."
}

$gitSha = (& git rev-parse --short HEAD 2>$null) -join ''
if ([string]::IsNullOrWhiteSpace($gitSha)) {
    $gitSha = 'local'
}
$timestamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddHHmmss')
$tag = "$gitSha-$timestamp"
$imageUri = "$Region-docker.pkg.dev/$ProjectId/$RepoName/${ServiceName}:$tag"

Write-Host "3/6 Construindo imagem de container via Cloud Build ($imageUri)..."
Invoke-Checked -Comando 'gcloud' -Argumentos @('builds', 'submit', '--project', $ProjectId, '--tag', $imageUri, '--quiet', '.')

$saEmail = "$ServiceAccountName@$ProjectId.iam.gserviceaccount.com"
$envVars = "CONSTITUICAO_ENV=production,CONSTITUICAO_PUBLIC_URL=$PublicUrl,CONSTITUICAO_GCS_BUCKET=$BucketName,CONSTITUICAO_GCS_OBJECT=$ObjetoGcs"
$secrets = 'CONSTITUICAO_SECRET_KEY=CONSTITUICAO_SECRET_KEY:latest,CONSTITUICAO_REVISAO_TOKEN=CONSTITUICAO_REVISAO_TOKEN:latest'

Write-Host "4/6 Publicando revisão no Cloud Run ($ServiceName em $Region)..."
Invoke-Checked -Comando 'gcloud' -Argumentos @(
    'run', 'deploy', $ServiceName,
    '--project', $ProjectId,
    '--region', $Region,
    '--image', $imageUri,
    '--service-account', $saEmail,
    '--allow-unauthenticated',
    '--port', '8080',
    '--memory', '1Gi',
    '--cpu', '1',
    '--concurrency', '80',
    '--min-instances', '0',
    '--max-instances', '1',
    '--timeout', '60',
    '--update-env-vars', $envVars,
    '--update-secrets', $secrets,
    '--quiet'
)
# O deploy pelo GitHub cria revisões sem tráfego. Aqui o site passa sempre para a revisão nova.
Invoke-Checked -Comando 'gcloud' -Argumentos @(
    'run', 'services', 'update-traffic', $ServiceName,
    '--project', $ProjectId,
    '--region', $Region,
    '--to-latest',
    '--quiet'
)

$runUrl = (& gcloud run services describe $ServiceName --project $ProjectId --region $Region --format="value(status.url)") -join ''
$runUrl = $runUrl.Trim().TrimEnd('/')
Write-Host "URL Cloud Run: $runUrl"

if ($AtualizarJobVigilancia) {
    $jobName = "$ServiceName-vigilancia"
    $jobEnvVars = "CONSTITUICAO_ENV=production,CONSTITUICAO_GCS_BUCKET=$BucketName,CONSTITUICAO_GCS_OBJECT=$ObjetoGcs,VIGILANCIA_MAX_PAGINAS=3"
    Write-Host "4b/6 Atualizando Cloud Run Job de vigilância semanal ($jobName em $Region)..."
    Invoke-Checked -Comando 'gcloud' -Argumentos @(
        'run', 'jobs', 'deploy', $jobName,
        '--project', $ProjectId,
        '--region', $Region,
        '--image', $imageUri,
        '--service-account', $saEmail,
        '--command', '/app/executar_vigilancia_cloud.sh',
        '--memory', '1Gi',
        '--cpu', '1',
        '--max-retries', '1',
        '--task-timeout', '600',
        '--update-env-vars', $jobEnvVars,
        '--quiet'
    )
}

if (-not $PularFirebase) {
    Write-Host "5/6 Publicando Firebase Hosting (CDN + rewrite para Cloud Run)..."
    Invoke-Checked -Comando 'npx' -Argumentos @('--yes', 'firebase-tools', 'deploy', '--only', 'hosting', '--project', $ProjectId)
} else {
    Write-Host "5/6 Deploy do Firebase Hosting pulado por -PularFirebase."
}

Write-Host "6/6 Executando smoke checks pós-deploy..."
$alvos = @($runUrl)
if (-not $PularFirebase) {
    $alvos += "https://$ProjectId.web.app"
}

foreach ($base in $alvos) {
    Write-Host "Verificando $base ..."
    $saudeJson = Invoke-HttpCheck -Url "$base/saude" -StatusEsperado 200
    $saude = $saudeJson | ConvertFrom-Json
    if ($saude.status -ne 'ok' -or [int]$saude.schema_version -lt 2) {
        throw "Smoke check falhou em $base/saude : resposta inesperada ($saudeJson)."
    }
    Invoke-HttpCheck -Url "$base/robots.txt" -StatusEsperado 200 -TrechoEsperado 'Sitemap:' | Out-Null
    Invoke-HttpCheck -Url "$base/sitemap.xml" -StatusEsperado 200 -TrechoEsperado '<urlset' | Out-Null
    Invoke-HttpCheck -Url "$base/" -StatusEsperado 200 -TrechoEsperado 'Constituição e o Supremo' | Out-Null
    Invoke-HttpCheck -Url "$base/sobre" -StatusEsperado 200 -TrechoEsperado 'Constituição e o Supremo' | Out-Null
    Invoke-HttpCheck -Url "$base/titulo/titulo-1" -StatusEsperado 200 -TrechoEsperado 'Constituição' | Out-Null
    Invoke-HttpCheck -Url "$base/cf/art-5-inc-lv" -StatusEsperado 200 -TrechoEsperado 'Constituição' | Out-Null
    Invoke-HttpCheck -Url "$base/conta" -StatusEsperado 302 -LocationEsperada '/entrar' | Out-Null
    Invoke-HttpCheck -Url "$base/revisao" -StatusEsperado 302 -LocationEsperada '/revisao/entrar' | Out-Null
    Invoke-HttpCheck -Url "$base/planos" -StatusEsperado 200 -TrechoEsperado 'Planos Constituição e o Supremo' | Out-Null
    Invoke-HttpCheck -Url "$base/entrar" -StatusEsperado 200 -TrechoEsperado 'Entrar' | Out-Null
    Invoke-HttpCheck -Url "$base/api/conta/me" -StatusEsperado 200 -TrechoEsperado 'autenticado' | Out-Null
}

Write-Host ""
Write-Host "Publicação concluída e verificada com sucesso."
Write-Host "Domínio esperado após DNS no Registro.br: $PublicUrl"
