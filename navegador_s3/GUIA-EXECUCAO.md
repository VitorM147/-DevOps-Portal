# Guia de Execução - Navegador S3

## Objetivo

Navegar pelos buckets S3 da AWS, escolher pastas e baixar o conteúdo compactado em `.zip`.

Criado por Vitor Moreira dos Santos.

---

## O que precisa ter instalado

1. **AWS CLI** — verifique com `aws --version`. Se não tiver: https://aws.amazon.com/cli/
2. **PowerShell** — já vem no Windows

---

## Passo a Passo

### 1. Copie o arquivo `download-s3.ps1` para uma pasta no seu computador

Exemplo: `C:\Users\seu-usuario\scripts\`

### 2. Abra o PowerShell

Procure "PowerShell" no menu Iniciar.

### 3. Navegue até a pasta do script

```powershell
cd C:\Users\seu-usuario\scripts\
```

### 4. Se der erro de política de execução, rode isso uma vez

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

### 5. Execute o script

```powershell
.\download-s3.ps1
```

### 6. O que vai acontecer

1. O script lista seus **perfis AWS** — escolha o que tem acesso ao bucket desejado
2. Se a sessão SSO estiver expirada, abre o **navegador** para login
3. Lista todos os **buckets** disponíveis — escolha um pelo número
4. Navegue pelas **pastas** entrando nelas pelo número
5. Quando chegar na pasta desejada, digite **D** para baixar tudo compactado em `.zip`
6. Para voltar: **V** (um nível) ou **B** (lista de buckets)
7. Para sair: **0**

---

## Exemplo de uso para o caso da Remessa

```
Escolha o bucket: offers-pricing-update
  → Entre em: clusterização/
    → Entre em: remessa/
      → Digite: D (para baixar tudo)
```

O script vai baixar todos os arquivos e gerar um `.zip` na mesma pasta.

---

## Solução de Problemas

| Problema | Solução |
|---|---|
| `aws: command not found` | Instale o AWS CLI |
| Erro de política de execução | `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned` |
| Sessão SSO expirada | O script abre o login automaticamente |
| Sem acesso ao bucket | Verifique se o perfil escolhido tem permissão |
| Caracteres estranhos no path | Verifique se o PowerShell está em UTF-8 |
