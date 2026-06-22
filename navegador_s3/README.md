# Navegador S3 - DPSP

Ferramenta interativa para navegar, explorar e baixar arquivos de buckets S3 da AWS.

Criado por **Vitor Moreira dos Santos**

---

## O que faz

- Lista todos os perfis AWS configurados na máquina
- Permite selecionar a região AWS
- Faz login SSO automaticamente (abre o navegador se necessário)
- Lista todos os buckets S3 disponíveis para o perfil selecionado
- Navega pelas pastas dos buckets de forma interativa
- Baixa uma pasta inteira e compacta em arquivo (`.zip` ou `.tar.gz`)
- Permite baixar arquivos individuais

---

## Pré-requisitos

- **AWS CLI** instalado → https://aws.amazon.com/cli/
- **Perfis SSO** configurados em `~/.aws/config`
- Acesso ao AWS IAM Identity Center (SSO): `https://d-94672e7438.awsapps.com/start`

---

## Arquivos

| Arquivo | Sistema | Como usar |
|---|---|---|
| `download-s3.ps1` | Windows (PowerShell) | `.\download-s3.ps1` |
| `download-s3.sh` | Linux / Mac / Git Bash | `bash download-s3.sh` |

---

## Como usar

### Windows (PowerShell)

```powershell
.\download-s3.ps1
```

### Linux / Mac

```bash
bash download-s3.sh
```

---

## Fluxo de uso

```
1. Selecione a região AWS
      ↓
2. Selecione o perfil AWS (lista do ~/.aws/config)
      ↓
3. Login SSO automático (abre navegador se necessário)
      ↓
4. Lista de buckets disponíveis
      ↓
5. Navegue pelas pastas
      ↓
6. Digite D para baixar a pasta inteira (gera .zip ou .tar.gz)
   ou escolha um arquivo individual para baixar
```

---

## Opções de navegação

| Tecla | Ação |
|---|---|
| Número | Entrar na pasta ou selecionar arquivo |
| `D` | Baixar pasta inteira compactada |
| `V` | Voltar um nível |
| `B` | Voltar para lista de buckets |
| `0` | Sair |

---

## Exemplo de uso

```
Região: sa-east-1 (São Paulo)
Perfil: dpsp-sap-prd
Bucket: offers-pricing-update
  → clusterização/
    → remessa/
      → D (baixa tudo e gera .zip)
```

---

## Observações

- O arquivo compactado é salvo na pasta onde o script foi executado
- Para mais de 1000 objetos, o download usa paginação automática do AWS CLI
- Perfis em verde na seleção indicam que a região bate com a selecionada
