#Requires -Version 5.1
<#
.SYNOPSIS
    Navegador interativo de S3 - lista buckets, pastas e objetos.
    Permite navegar livremente e baixar/compactar qualquer pasta.

.DESCRIPTION
    SSO URL: https://d-94672e7438.awsapps.com/start

.AUTHOR
    Criado por Vitor Moreira dos Santos

.NOTES
    Uso: .\download-s3.ps1
    Ou:  .\download-s3.ps1 -Profile dpsp-sap-dev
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
# Selecao de regiao
# ============================================================
Write-Host "============================================" -ForegroundColor Cyan
Write-Host " Navegador Interativo de S3"                  -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Selecione a regiao AWS:" -ForegroundColor Yellow
Write-Host ""

$regions = @(
    @{ Name = "sa-east-1";      Desc = "Sao Paulo (Brasil)" },
    @{ Name = "us-east-1";      Desc = "N. Virginia (EUA)" },
    @{ Name = "us-east-2";      Desc = "Ohio (EUA)" },
    @{ Name = "us-west-1";      Desc = "N. California (EUA)" },
    @{ Name = "us-west-2";      Desc = "Oregon (EUA)" },
    @{ Name = "eu-west-1";      Desc = "Irlanda (Europa)" },
    @{ Name = "eu-central-1";   Desc = "Frankfurt (Europa)" },
    @{ Name = "ap-southeast-1"; Desc = "Singapura (Asia)" },
    @{ Name = "ap-northeast-1"; Desc = "Toquio (Asia)" }
)

for ($i = 0; $i -lt $regions.Count; $i++) {
    $r = $regions[$i]
    $marker = ""
    if ($r.Name -eq "sa-east-1") { $marker = " (recomendado)" }
    Write-Host "  $($i + 1). $($r.Name) - $($r.Desc)$marker" -ForegroundColor White
}
Write-Host ""
Write-Host "  0. Digitar outra regiao manualmente" -ForegroundColor DarkGray
Write-Host ""

$regionChoice = Read-Host "Escolha a regiao (numero) [padrao: 1]"

if ([string]::IsNullOrWhiteSpace($regionChoice) -or $regionChoice -eq "1") {
    $selectedRegion = "sa-east-1"
} elseif ($regionChoice -eq "0") {
    $selectedRegion = Read-Host "Digite o nome da regiao (ex: eu-west-2)"
} elseif ($regionChoice -match "^\d+$") {
    $ri = [int]$regionChoice - 1
    if ($ri -ge 0 -and $ri -lt $regions.Count) {
        $selectedRegion = $regions[$ri].Name
    } else {
        Write-Host "Numero invalido. Usando sa-east-1." -ForegroundColor Yellow
        $selectedRegion = "sa-east-1"
    }
} else {
    $selectedRegion = $regionChoice
}

$env:AWS_DEFAULT_REGION = $selectedRegion
Write-Host ""
Write-Host "Regiao selecionada: $selectedRegion" -ForegroundColor Green
Write-Host ""

# ============================================================
# Selecao de perfil
# ============================================================
if (-not $Profile) {
    Write-Host "Selecione o perfil AWS:" -ForegroundColor Yellow
    Write-Host ""

    $awsConfigFile = Join-Path $env:USERPROFILE ".aws\config"
    $profiles = @()
    $profileRegions = @{}

    # Ler perfis e suas regioes do config
    if (Test-Path $awsConfigFile) {
        $lines = Get-Content $awsConfigFile
        $currentProfile = ""
        foreach ($line in $lines) {
            if ($line -match "^\[profile (.+)\]$") {
                $currentProfile = $Matches[1]
                $profiles += $currentProfile
                $profileRegions[$currentProfile] = ""
            }
            elseif ($currentProfile -and $line -match "^\s*region\s*=\s*(.+)$") {
                $profileRegions[$currentProfile] = $Matches[1].Trim()
            }
        }
    }

    if ($profiles.Count -eq 0) {
        Write-Host "ERRO: Nenhum perfil encontrado em ~/.aws/config" -ForegroundColor Red
        exit 1
    }

    # Mostrar perfis, destacando os da regiao selecionada
    $index = 1
    $matchCount = 0
    foreach ($p in $profiles) {
        $region = $profileRegions[$p]
        if ($region -eq $selectedRegion) {
            Write-Host "  $index. $p [$region]" -ForegroundColor Green
            $matchCount++
        } else {
            Write-Host "  $index. $p [$region]" -ForegroundColor DarkGray
        }
        $index++
    }

    if ($matchCount -gt 0) {
        Write-Host ""
        Write-Host "  (perfis em verde sao da regiao $selectedRegion)" -ForegroundColor DarkGray
    }

    Write-Host ""
    $choice = Read-Host "Digite o numero ou nome do perfil"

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

$env:AWS_PROFILE = $Profile
Write-Host ""
Write-Host "Perfil selecionado: $Profile" -ForegroundColor Green

# ============================================================
# Login SSO
# ============================================================
Write-Host "Verificando autenticacao SSO..."

$ssoOk = $false
try {
    $rawOutput = aws sts get-caller-identity --output json 2>&1
    $identity = $rawOutput | ConvertFrom-Json
    if ($identity.Account) { $ssoOk = $true }
} catch { $ssoOk = $false }

if (-not $ssoOk) {
    Write-Host "Sessao SSO expirada. Abrindo login..." -ForegroundColor Yellow
    Write-Host ""
    aws sso login --sso-session $SSO_SESSION_NAME
    Write-Host ""

    try {
        $rawOutput = aws sts get-caller-identity --output json 2>&1
        $identity = $rawOutput | ConvertFrom-Json
        if ($identity.Account) { $ssoOk = $true }
    } catch { $ssoOk = $false }

    if (-not $ssoOk) {
        Write-Host "ERRO: Falha na autenticacao. Detalhe: $rawOutput" -ForegroundColor Red
        exit 1
    }
}

Write-Host "Autenticado na conta: $($identity.Account)" -ForegroundColor Green
Write-Host ""

# ============================================================
# Funcao: Listar buckets
# ============================================================
function Get-S3Buckets {
    Write-Host "Carregando buckets..." -ForegroundColor Gray
    $result = aws s3 ls 2>&1
    $buckets = @()
    foreach ($line in $result -split "`n") {
        $line = $line.Trim()
        if ($line -match "\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\s+(.+)$") {
            $buckets += $Matches[1].Trim()
        }
    }
    return $buckets
}

# ============================================================
# Funcao: Listar pastas/objetos dentro de um path S3
# ============================================================
function Get-S3Contents {
    param([string]$S3Path)

    Write-Host "Carregando conteudo..." -ForegroundColor Gray
    $result = aws s3 ls "$S3Path" 2>&1

    $folders = @()
    $files = @()

    foreach ($line in $result -split "`n") {
        $line = $line.Trim()
        if ($line -match "^PRE\s+(.+)$") {
            $folders += $Matches[1].Trim()
        }
        elseif ($line -match "^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\s+(\d+)\s+(.+)$") {
            $size = [long]$Matches[1]
            $name = $Matches[2].Trim()
            $files += [PSCustomObject]@{ Name = $name; Size = $size }
        }
    }

    return @{ Folders = $folders; Files = $files }
}

# ============================================================
# Funcao: Formatar tamanho
# ============================================================
function Format-Size {
    param([long]$Bytes)
    if ($Bytes -ge 1GB) { return "$([math]::Round($Bytes / 1GB, 2)) GB" }
    if ($Bytes -ge 1MB) { return "$([math]::Round($Bytes / 1MB, 2)) MB" }
    if ($Bytes -ge 1KB) { return "$([math]::Round($Bytes / 1KB, 2)) KB" }
    return "$Bytes B"
}

# ============================================================
# Funcao: Download e compactacao
# ============================================================
function Start-S3Download {
    param([string]$S3Path)

    $TIMESTAMP   = Get-Date -Format "yyyyMMdd_HHmmss"
    $safeName    = ($S3Path -replace "s3://", "" -replace "[/\\:*?`"<>|]", "_").TrimEnd("_")
    $TEMP_DIR    = "s3_download_${safeName}_${TIMESTAMP}"
    $OUTPUT_FILE = "s3_download_${safeName}_${TIMESTAMP}.zip"

    Write-Host ""
    Write-Host "============================================" -ForegroundColor Cyan
    Write-Host " Iniciando download"                          -ForegroundColor Cyan
    Write-Host "============================================" -ForegroundColor Cyan
    Write-Host "Origem:  $S3Path"
    Write-Host "Destino: .\$OUTPUT_FILE"
    Write-Host ""

    # Contagem
    Write-Host "[1/3] Contando objetos..."
    $bucketName = ($S3Path -replace "s3://", "").Split("/")[0]
    $prefix = ($S3Path -replace "s3://$bucketName/", "")

    try {
        $countResult = aws s3api list-objects-v2 `
            --bucket $bucketName `
            --prefix $prefix `
            --query "length(Contents[])" `
            --output text 2>$null
        $objCount = [int]$countResult
    } catch {
        $objCount = 0
    }

    if ($objCount -eq 0) {
        Write-Host "ERRO: Nenhum objeto encontrado." -ForegroundColor Red
        return
    }

    Write-Host "Total de objetos: $objCount" -ForegroundColor Green

    # Download
    Write-Host ""
    Write-Host "[2/3] Baixando arquivos..."
    Write-Host "      (pode levar alguns minutos)" -ForegroundColor Gray

    New-Item -ItemType Directory -Path $TEMP_DIR -Force | Out-Null
    aws s3 sync $S3Path ".\$TEMP_DIR\" --only-show-errors

    $downloadedFiles = (Get-ChildItem -Path $TEMP_DIR -Recurse -File).Count
    Write-Host "Arquivos baixados: $downloadedFiles" -ForegroundColor Green

    if ($downloadedFiles -eq 0) {
        Write-Host "Nenhum arquivo baixado. Removendo pasta temporaria." -ForegroundColor Yellow
        Remove-Item -Recurse -Force $TEMP_DIR -ErrorAction SilentlyContinue
        return
    }

    # Compactacao
    Write-Host ""
    Write-Host "[3/3] Compactando em $OUTPUT_FILE ..."
    Compress-Archive -Path "$TEMP_DIR\*" -DestinationPath $OUTPUT_FILE -Force

    $outputSize = (Get-Item $OUTPUT_FILE).Length
    Write-Host "Arquivo gerado: $OUTPUT_FILE ($(Format-Size $outputSize))" -ForegroundColor Green

    # Limpeza
    Write-Host ""
    $cleanup = Read-Host "Remover diretorio temporario $TEMP_DIR? (s/n)"
    if ($cleanup -in @("s", "S")) {
        Remove-Item -Recurse -Force $TEMP_DIR
        Write-Host "Removido." -ForegroundColor Green
    }

    Write-Host ""
    Write-Host "Download concluido: $OUTPUT_FILE" -ForegroundColor Cyan
    Write-Host ""
}

# ============================================================
# NAVEGACAO PRINCIPAL
# ============================================================
Write-Host "============================================" -ForegroundColor Cyan
Write-Host " Navegador S3"                                 -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# Listar buckets
$buckets = Get-S3Buckets

if ($buckets.Count -eq 0) {
    Write-Host "ERRO: Nenhum bucket encontrado ou sem permissao." -ForegroundColor Red
    exit 1
}

# Loop principal
$currentPath = ""
$navigationLevel = "buckets"  # buckets, browsing

while ($true) {
    if ($navigationLevel -eq "buckets") {
        Write-Host ""
        Write-Host "--- BUCKETS DISPONIVEIS ---" -ForegroundColor Yellow
        Write-Host ""
        for ($i = 0; $i -lt $buckets.Count; $i++) {
            Write-Host "  $($i + 1). $($buckets[$i])" -ForegroundColor White
        }
        Write-Host ""
        Write-Host "  0. Sair" -ForegroundColor DarkGray
        Write-Host ""
        $choice = Read-Host "Escolha o bucket (numero)"

        if ($choice -eq "0") {
            Write-Host ""
            Write-Host "Criado por Vitor Moreira dos Santos" -ForegroundColor DarkCyan
            Write-Host "Ate mais!" -ForegroundColor Cyan
            exit 0
        }

        if ($choice -match "^\d+$") {
            $idx = [int]$choice - 1
            if ($idx -ge 0 -and $idx -lt $buckets.Count) {
                $currentPath = "s3://$($buckets[$idx])/"
                $navigationLevel = "browsing"
            } else {
                Write-Host "Numero invalido." -ForegroundColor Red
            }
        } else {
            Write-Host "Digite um numero." -ForegroundColor Red
        }
    }
    elseif ($navigationLevel -eq "browsing") {
        Write-Host ""
        Write-Host "--- $currentPath ---" -ForegroundColor Yellow
        Write-Host ""

        $contents = Get-S3Contents -S3Path $currentPath
        $folders = $contents.Folders
        $files = $contents.Files

        $options = @()
        $optIndex = 1

        # Pastas
        foreach ($folder in $folders) {
            Write-Host "  $optIndex. [PASTA] $folder" -ForegroundColor Cyan
            $options += [PSCustomObject]@{ Type = "folder"; Name = $folder }
            $optIndex++
        }

        # Arquivos (mostra ate 50, se tiver mais avisa)
        $fileCount = $files.Count
        $showFiles = [math]::Min($fileCount, 50)
        for ($i = 0; $i -lt $showFiles; $i++) {
            $f = $files[$i]
            $sizeStr = Format-Size $f.Size
            Write-Host "  $optIndex. [ARQUIVO] $($f.Name) ($sizeStr)" -ForegroundColor White
            $options += [PSCustomObject]@{ Type = "file"; Name = $f.Name }
            $optIndex++
        }

        if ($fileCount -gt 50) {
            Write-Host "  ... e mais $($fileCount - 50) arquivos" -ForegroundColor DarkGray
        }

        if ($options.Count -eq 0) {
            Write-Host "  (vazio)" -ForegroundColor DarkGray
        }

        Write-Host ""
        Write-Host "  D. BAIXAR esta pasta inteira (download + zip)" -ForegroundColor Green
        Write-Host "  V. Voltar" -ForegroundColor DarkGray
        Write-Host "  B. Voltar para lista de buckets" -ForegroundColor DarkGray
        Write-Host "  0. Sair" -ForegroundColor DarkGray
        Write-Host ""
        $choice = Read-Host "Escolha (numero/D/V/B/0)"

        switch ($choice.ToUpper()) {
            "0" {
                Write-Host ""
                Write-Host "Criado por Vitor Moreira dos Santos" -ForegroundColor DarkCyan
                Write-Host "Ate mais!" -ForegroundColor Cyan
                exit 0
            }
            "D" {
                Start-S3Download -S3Path $currentPath
            }
            "V" {
                # Voltar um nivel
                $parts = $currentPath.TrimEnd("/") -split "/"
                if ($parts.Count -le 3) {
                    # Ja esta na raiz do bucket, volta para buckets
                    $navigationLevel = "buckets"
                } else {
                    $currentPath = ($parts[0..($parts.Count - 2)] -join "/") + "/"
                }
            }
            "B" {
                $navigationLevel = "buckets"
            }
            default {
                if ($choice -match "^\d+$") {
                    $idx = [int]$choice - 1
                    if ($idx -ge 0 -and $idx -lt $options.Count) {
                        $selected = $options[$idx]
                        if ($selected.Type -eq "folder") {
                            $currentPath = "$currentPath$($selected.Name)"
                        } else {
                            Write-Host ""
                            Write-Host "Arquivo: $currentPath$($selected.Name)" -ForegroundColor White
                            $dl = Read-Host "Baixar este arquivo? (s/n)"
                            if ($dl -in @("s", "S")) {
                                Write-Host "Baixando..."
                                aws s3 cp "$currentPath$($selected.Name)" ".\$($selected.Name)" --only-show-errors
                                Write-Host "Salvo em: .\$($selected.Name)" -ForegroundColor Green
                            }
                        }
                    } else {
                        Write-Host "Numero invalido." -ForegroundColor Red
                    }
                } else {
                    Write-Host "Opcao invalida." -ForegroundColor Red
                }
            }
        }
    }
}
