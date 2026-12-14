<#
.SYNOPSIS
    Provisionamento inicial e idempotente do Google Cloud para o Constituição e o Supremo.
.DESCRIPTION
    Habilita APIs necessárias, cria conta de serviço de menor privilégio para o Cloud Run,
    repositório Artifact Registry, bucket GCS versionado para snapshots SQLite e segredos
    no Secret Manager sem exibir valores sensíveis no terminal.
.EXAMPLE
    .\scripts\setup_gcp.ps1 -ProjectId constituicao-e-o-supremo -CriarProjeto
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectId,

    [string]$Region = 'southamerica-east1',
    [string]$RepoName = 'constituicao',
    [string]$BucketName = '',
    [string]$ServiceAccountName = 'constituicao-run',
    [string]$BillingAccountId = '',
    [switch]$CriarProjeto,
    [switch]$RotacionarSegredos,
    [switch]$HabilitarSaaS
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if (-not $BucketName) {
    $BucketName = "$ProjectId-backups"
}

function Invoke-GCloud {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$ArgsGcloud,
        [switch]$PermitirErro
    )
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        if ($PermitirErro) {
            & gcloud @ArgsGcloud *>$null
        } else {
            & gcloud @ArgsGcloud | Out-Host
        }
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
    if (-not $PermitirErro -and $code -ne 0) {
        throw "Falha ao executar: gcloud $($ArgsGcloud -join ' ') (exit code $code)"
    }
    return [int]$code
}

function New-HexAleatorio {
    param([int]$Bytes = 32)
    $buf = New-Object byte[] $Bytes
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($buf)
    } finally {
        $rng.Dispose()
    }
    return ([System.BitConverter]::ToString($buf) -replace '-', '').ToLowerInvariant()
}

function Ensure-Secret {
    param(
        [Parameter(Mandatory = $true)]
        [string]$SecretName,
        [Parameter(Mandatory = $true)]
        [string]$Project,
        [switch]$Rotacionar
    )

    $existe = Invoke-GCloud -PermitirErro -ArgsGcloud @('secrets', 'describe', $SecretName, '--project', $Project, '--quiet')
    if ($existe -ne 0) {
        Write-Host "Criando segredo $SecretName no Secret Manager..."
        Invoke-GCloud -ArgsGcloud @(
            'secrets', 'create', $SecretName,
            '--project', $Project,
            '--replication-policy', 'automatic',
            '--quiet'
        ) | Out-Null
    }

    $prevEap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'; try { $versoes = & gcloud secrets versions list $SecretName --project $Project --filter="state=ENABLED" --format="value(name)" 2>$null } finally { $ErrorActionPreference = $prevEap }
    $temVersaoAtiva = ($LASTEXITCODE -eq 0) -and (-not [string]::IsNullOrWhiteSpace(($versoes -join '')))

    if ($Rotacionar -or -not $temVersaoAtiva) {
        $acao = if ($temVersaoAtiva) { 'Rotacionando' } else { 'Gerando primeira versão de' }
        Write-Host "$acao $SecretName (valor mantido fora de logs)..."
        $tmpFile = Join-Path ([System.IO.Path]::GetTempPath()) ("cf-secret-" + [System.Guid]::NewGuid().ToString('N') + ".tmp")
        try {
            $valor = New-HexAleatorio -Bytes 32
            [System.IO.File]::WriteAllText($tmpFile, $valor, [System.Text.UTF8Encoding]::new($false))
            Invoke-GCloud -ArgsGcloud @(
                'secrets', 'versions', 'add', $SecretName,
                '--project', $Project,
                '--data-file', $tmpFile,
                '--quiet'
            ) | Out-Null
        } finally {
            if (Test-Path $tmpFile) {
                Remove-Item -LiteralPath $tmpFile -Force
            }
        }
    } else {
        Write-Host "Segredo $SecretName já possui versão ativa (preservado)."
    }
}

Write-Host "=== Setup GCP - Constituição e o Supremo ==="
Write-Host "Projeto: $ProjectId | Região: $Region | Bucket: gs://$BucketName"

if (-not (Get-Command gcloud -ErrorAction SilentlyContinue)) {
    throw 'CLI gcloud não encontrada no PATH. Instale o Google Cloud SDK antes de prosseguir.'
}

$contaAtiva = (& gcloud auth list --filter="status:ACTIVE" --format="value(account)") -join ''
if ([string]::IsNullOrWhiteSpace($contaAtiva)) {
    throw 'Nenhuma conta autenticada no gcloud. Execute: gcloud auth login'
}
Write-Host "Conta ativa: $contaAtiva"

$projExiste = Invoke-GCloud -PermitirErro -ArgsGcloud @('projects', 'describe', $ProjectId, '--quiet')
if ($projExiste -ne 0) {
    if ($CriarProjeto) {
        Write-Host "Criando projeto GCP $ProjectId..."
        Invoke-GCloud -ArgsGcloud @('projects', 'create', $ProjectId, '--name', 'Constituicao e o Supremo', '--quiet') | Out-Null
    } else {
        throw "Projeto '$ProjectId' não encontrado. Crie antes ou reexecute com -CriarProjeto."
    }
}

if ($BillingAccountId) {
    Write-Host "Vinculando conta de faturamento ao projeto $ProjectId..."
    Invoke-GCloud -ArgsGcloud @(
        'billing', 'projects', 'link', $ProjectId,
        '--billing-account', $BillingAccountId,
        '--quiet'
    ) | Out-Null
}

$apis = @(
    'run.googleapis.com',
    'artifactregistry.googleapis.com',
    'cloudbuild.googleapis.com',
    'secretmanager.googleapis.com',
    'storage.googleapis.com',
    'cloudscheduler.googleapis.com',
    'firebase.googleapis.com',
    'firebasehosting.googleapis.com'
)
Write-Host "Habilitando APIs necessárias..."
Invoke-GCloud -ArgsGcloud (@('services', 'enable') + $apis + @('--project', $ProjectId, '--quiet')) | Out-Null

$saEmail = "$ServiceAccountName@$ProjectId.iam.gserviceaccount.com"
$saExiste = Invoke-GCloud -PermitirErro -ArgsGcloud @('iam', 'service-accounts', 'describe', $saEmail, '--project', $ProjectId, '--quiet')
if ($saExiste -ne 0) {
    Write-Host "Criando conta de serviço de menor privilégio ($saEmail)..."
    Invoke-GCloud -ArgsGcloud @(
        'iam', 'service-accounts', 'create', $ServiceAccountName,
        '--project', $ProjectId,
        '--display-name', 'Runtime Cloud Run - Constituicao e o Supremo',
        '--quiet'
    ) | Out-Null
} else {
    Write-Host "Conta de serviço $saEmail já existe."
}

$repoExiste = Invoke-GCloud -PermitirErro -ArgsGcloud @(
    'artifacts', 'repositories', 'describe', $RepoName,
    '--location', $Region,
    '--project', $ProjectId,
    '--quiet'
)
if ($repoExiste -ne 0) {
    Write-Host "Criando repositório Docker Artifact Registry ($RepoName em $Region)..."
    Invoke-GCloud -ArgsGcloud @(
        'artifacts', 'repositories', 'create', $RepoName,
        '--repository-format', 'docker',
        '--location', $Region,
        '--project', $ProjectId,
        '--description', 'Imagens de produção do Constituição e o Supremo',
        '--quiet'
    ) | Out-Null
} else {
    Write-Host "Repositório Artifact Registry $RepoName já existe."
}

$bucketUri = "gs://$BucketName"
$bucketExiste = Invoke-GCloud -PermitirErro -ArgsGcloud @('storage', 'buckets', 'describe', $bucketUri, '--project', $ProjectId, '--quiet')
if ($bucketExiste -ne 0) {
    Write-Host "Criando bucket versionado privado $bucketUri em $Region..."
    Invoke-GCloud -ArgsGcloud @(
        'storage', 'buckets', 'create', $bucketUri,
        '--project', $ProjectId,
        '--location', $Region,
        '--uniform-bucket-level-access',
        '--public-access-prevention',
        '--quiet'
    ) | Out-Null
} else {
    Write-Host "Bucket $bucketUri já existe."
}

Write-Host "Garantindo versionamento de objetos no bucket $bucketUri..."
Invoke-GCloud -ArgsGcloud @('storage', 'buckets', 'update', $bucketUri, '--versioning', '--quiet') | Out-Null

Write-Host "Aplicando permissão restrita ao bucket para $saEmail..."
Invoke-GCloud -ArgsGcloud @(
    'storage', 'buckets', 'add-iam-policy-binding', $bucketUri,
    '--member', "serviceAccount:$saEmail",
    '--role', 'roles/storage.objectAdmin',
    '--quiet'
) | Out-Null

foreach ($segredo in @('CONSTITUICAO_SECRET_KEY', 'CONSTITUICAO_REVISAO_TOKEN')) {
    Ensure-Secret -SecretName $segredo -Project $ProjectId -Rotacionar:$RotacionarSegredos
    Invoke-GCloud -ArgsGcloud @(
        'secrets', 'add-iam-policy-binding', $segredo,
        '--project', $ProjectId,
        '--member', "serviceAccount:$saEmail",
        '--role', 'roles/secretmanager.secretAccessor',
        '--quiet'
    ) | Out-Null
}

if ($HabilitarSaaS) {
    Write-Host "Habilitando APIs e permissões SaaS Pro (Firebase Auth + Firestore + Vertex AI)..."
    $apisSaas = @(
        'firestore.googleapis.com',
        'identitytoolkit.googleapis.com',
        'aiplatform.googleapis.com'
    )
    Invoke-GCloud -ArgsGcloud (@('services', 'enable') + $apisSaas + @('--project', $ProjectId, '--quiet')) | Out-Null

    foreach ($roleSaas in @('roles/datastore.user', 'roles/firebaseauth.admin', 'roles/aiplatform.user')) {
        Invoke-GCloud -ArgsGcloud @(
            'projects', 'add-iam-policy-binding', $ProjectId,
            '--member', "serviceAccount:$saEmail",
            '--role', $roleSaas,
            '--quiet'
        ) | Out-Null
    }

    foreach ($segStripe in @('STRIPE_SECRET_KEY', 'STRIPE_WEBHOOK_SECRET')) {
        $existeStripe = Invoke-GCloud -PermitirErro -ArgsGcloud @('secrets', 'describe', $segStripe, '--project', $ProjectId, '--quiet')
        if ($existeStripe -ne 0) {
            Write-Host "Criando contêiner de segredo $segStripe no Secret Manager (adicione o valor via console/gcloud)..."
            Invoke-GCloud -ArgsGcloud @(
                'secrets', 'create', $segStripe,
                '--project', $ProjectId,
                '--replication-policy', 'automatic',
                '--quiet'
            ) | Out-Null
        }
        Invoke-GCloud -ArgsGcloud @(
            'secrets', 'add-iam-policy-binding', $segStripe,
            '--project', $ProjectId,
            '--member', "serviceAccount:$saEmail",
            '--role', 'roles/secretmanager.secretAccessor',
            '--quiet'
        ) | Out-Null
    }
}

Write-Host ""
Write-Host "Setup concluído com sucesso."
Write-Host "Próximos passos:"
Write-Host "  1. Ative os créditos mensais Google AI Pro em https://developers.google.com/program/my-benefits e crie alerta de orçamento (US`$ 5 e US`$ 9)."
Write-Host "  2. Vincule o projeto ao Firebase (npx --yes firebase-tools projects:addfirebase $ProjectId)."
Write-Host "  3. Publique o serviço com: .\scripts\publicar_gcp.ps1 -ProjectId $ProjectId"
Write-Host "  4. Para consultar o token de /revisao quando precisar autenticar:"
Write-Host "     gcloud secrets versions access latest --secret=CONSTITUICAO_REVISAO_TOKEN --project=$ProjectId"
