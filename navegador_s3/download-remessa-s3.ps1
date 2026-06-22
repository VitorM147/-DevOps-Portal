#Requires -Version 5.1
<#
.SYNOPSIS
    Baixa todos os objetos do S3 em:
    s3://offers-pricing-update/clusterizacao/remessa/
    e gera um arquivo compactado (.zip) com todo o conteudo.

.DESCRIPTION
    Conta AWS: DPSP - SAP PRD (773059904802)
    SSO URL:   https://d-94672e7438.awsapps.com/start

.NOTES
    Uso: .\download-remessa-s3.ps1
    Ou:  .\download-remessa-s3.ps1 -Profile dpsp-sap-dev
#>

param(
    [string]$Profile = ""
)

$ErrorActionPreference = "Stop"

# Forcar UTF-8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::InputEncoding  = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"

# ============================================================
# Configuracao
# ============================================================
$SSO_SESSION_NAME = "aws_dpsp"
$SSO_START_URL    = "https://d-94672e7438.awsapps.com/start"

$BUCKET     = "offers-pricing-update"
$PREFIX     = "clusterização/remessa/"
$S3_URI     = "s3://$BUCKET/$PREFIX"

$TIMESTAMP   = Get-Date -Format "yyyyMMdd_HHmmss"
$TEMP_DIR    = "remessa_download_$TIMESTAMP"
$OUTPUT_FILE = "remessa_$TIMESTAMP.zip"

# ============================================================
# Validacoes
# ============================================================
try {
    $null = Get-Command aws -ErrorAction Stop
} catch {
    Write-Host "ERRO: AWS CLI nao encontrado. Instale em https://aws.amazon.com/cli/" -ForegroundColor Red
    exit 1
}

# ============================================================
# Selecao de perfil
# ============================================================
if (-not $Profile) {
    Write-Host "============================================" -ForegroundColor Cyan
    Write-Host " Selecione o perfil AWS para acessar o S3"    -ForegroundColor Cyan
    Write-Host "============================================" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "O bucket 'offers-pricing-update' esta na conta 773059904802 (DPSP - SAP PRD)."
    Write-Host "Se voce nao tem acesso direto a essa conta, tente um perfil que"
    Write-Host "possa ter acesso cross-account ao bucket."
    Write-Host ""
    Write-Host "Perfis disponiveis no seu ~/.aws/config:" -ForegroundColor Yellow
    Write-Host ""

    $awsConfigFile = Join-Path $env:USERPROFILE ".aws\config"
    $profiles = @()
    if (Test-Path $awsConfigFile) {
        $lines = Get-Content $awsConfigFile
        $index = 1
        foreach ($line in $lines) {
            if ($line -match "^\[profile (.+)\]$") {
                $profileName = $Matches[1]
                $profiles += $profileName
                Write-Host "  $index. $profileName" -ForegroundColor White
                $index++
            }
        }
    }

    Write-Host ""
    $choice = Read-Host "Digite o numero ou nome do perfil"

    # Aceita numero ou nome
    if ($choice -match "^\d+$") {
        $choiceIndex = [int]$choice - 1
        if ($choiceIndex -ge 0 -and $choiceIndex -lt $profiles.Count) {
            $Profile = $profiles[$choiceIndex]
        } else {
            Write-Host "ERRO: Numero invalido." -ForegroundColor Red
            exit 1
        }
    } else {
        $Profile = $choice
    }
}

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host " Download de objetos do S3"                   -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Perfil:  $Profile"
Write-Host "Bucket:  $BUCKET"
Write-Host "Prefix:  $PREFIX"
Write-Host "S3 URI:  $S3_URI"
Write-Host ""

$env:AWS_PROFILE = $Profile

# ============================================================
# Login SSO (se necessario)
# ============================================================
Write-Host "Verificando autenticacao SSO..."

$ssoOk = $false
try {
    $rawOutput = aws sts get-caller-identity --output json 2>&1
    $identity = $rawOutput | ConvertFrom-Json
    if ($identity.Account) {
        $ssoOk = $true
    }
} catch {
    $ssoOk = $false
}

if (-not $ssoOk) {
    Write-Host "Sessao SSO expirada ou inexistente. Abrindo login..." -ForegroundColor Yellow
    Write-Host ""
    aws sso login --sso-session $SSO_SESSION_NAME
    Write-Host ""

    Write-Host "Verificando autenticacao apos login..."
    try {
        $rawOutput = aws sts get-caller-identity --output json 2>&1
        $identity = $rawOutput | ConvertFrom-Json
        if ($identity.Account) {
            $ssoOk = $true
        }
    } catch {
        $ssoOk = $false
    }

    if (-not $ssoOk) {
        Write-Host "ERRO: Falha na autenticacao. Detalhe: $rawOutput" -ForegroundColor Red
        exit 1
    }
}

Write-Host "Autenticado na conta: $($identity.Account)" -ForegroundColor Green
Write-Host ""

# ============================================================
# Teste de acesso ao bucket
# ============================================================
Write-Host "Testando acesso ao bucket..."
try {
    $testResult = aws s3 ls "s3://$BUCKET/" --page-size 1 2>&1
    if ($testResult -match "AccessDenied" -or $testResult -match "NoSuchBucket") {
        Write-Host "ERRO: Sem acesso ao bucket '$BUCKET' com o perfil '$Profile'." -ForegroundColor Red
        Write-Host "Detalhe: $testResult" -ForegroundColor Yellow
        Write-Host ""
        Write-Host "Tente com outro perfil que tenha acesso a essa conta/bucket." -ForegroundColor Yellow
        exit 1
    }
    Write-Host "Acesso ao bucket confirmado." -ForegroundColor Green
} catch {
    Write-Host "ERRO: Sem acesso ao bucket '$BUCKET'." -ForegroundColor Red
    Write-Host "Detalhe: $_" -ForegroundColor Yellow
    exit 1
}

# ============================================================
# Contagem de objetos
# ============================================================
Write-Host ""
Write-Host "[1/3] Contando objetos no path..."

try {
    $countResult = aws s3api list-objects-v2 `
        --bucket $BUCKET `
        --prefix $PREFIX `
        --query "length(Contents[])" `
        --output text 2>$null

    $OBJECT_COUNT = [int]$countResult
} catch {
    $OBJECT_COUNT = 0
}

if ($OBJECT_COUNT -eq 0) {
    Write-Host "ERRO: Nenhum objeto encontrado em $S3_URI" -ForegroundColor Red
    Write-Host "Verifique se o path esta correto."
    exit 1
}

Write-Host "Total de objetos encontrados: $OBJECT_COUNT" -ForegroundColor Green

# ============================================================
# Download de todos os objetos
# ============================================================
Write-Host ""
Write-Host "[2/3] Baixando todos os objetos para .\$TEMP_DIR\ ..."
Write-Host "      (isso pode levar alguns minutos dependendo do volume)"

New-Item -ItemType Directory -Path $TEMP_DIR -Force | Out-Null

aws s3 sync $S3_URI ".\$TEMP_DIR\" --only-show-errors

$downloadedFiles = (Get-ChildItem -Path $TEMP_DIR -Recurse -File).Count
Write-Host "Arquivos baixados: $downloadedFiles" -ForegroundColor Green

# ============================================================
# Compactacao
# ============================================================
Write-Host ""
Write-Host "[3/3] Compactando em $OUTPUT_FILE ..."

Compress-Archive -Path "$TEMP_DIR\*" -DestinationPath $OUTPUT_FILE -Force

$outputSize = (Get-Item $OUTPUT_FILE).Length
$outputSizeMB = [math]::Round($outputSize / 1MB, 2)
Write-Host "Arquivo gerado: $OUTPUT_FILE ($outputSizeMB MB)" -ForegroundColor Green

# ============================================================
# Limpeza do diretorio temporario
# ============================================================
Write-Host ""
$cleanup = Read-Host "Deseja remover o diretorio temporario $TEMP_DIR? (s/n)"
if ($cleanup -in @("s", "S")) {
    Remove-Item -Recurse -Force $TEMP_DIR
    Write-Host "Diretorio temporario removido."
} else {
    Write-Host "Diretorio temporario mantido em .\$TEMP_DIR\"
}

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host " Concluido!"                                   -ForegroundColor Cyan
Write-Host " Perfil:             $Profile"
Write-Host " Arquivo compactado: $OUTPUT_FILE"
Write-Host "============================================" -ForegroundColor Cyan
