# Arquitetura — Landing Zone AWS

## Visão Geral

A Landing Zone é a fundação da conta AWS. Ela estabelece os controles de segurança, rede e observabilidade antes de qualquer carga de trabalho ser implantada.

## Diagrama de Rede

```
Internet
    │
    ▼
[Internet Gateway]
    │
    ├── Subnet Pública A  (10.x.1.0/24)   ← Load Balancers, Bastion
    └── Subnet Pública B  (10.x.2.0/24)
              │
         [NAT Gateway]  ← Apenas em HML e PROD
              │
    ├── Subnet Privada A  (10.x.10.0/24)  ← EC2, Containers, RDS
    └── Subnet Privada B  (10.x.11.0/24)
```

## Endereçamento por Ambiente

| Ambiente | VPC CIDR      | Observação                     |
|----------|---------------|--------------------------------|
| dev      | 10.0.0.0/16   | Sem NAT Gateway (economia)     |
| hml      | 10.1.0.0/16   | Espelho de prod, 2 AZs         |
| prod     | 10.2.0.0/16   | Alta disponibilidade, 3 AZs    |

## Decisões de Segurança

### IMDSv2 obrigatório (EC2)
Toda instância EC2 exige tokens para acessar metadados. Isso mitiga ataques SSRF que tentam roubar credenciais via `169.254.169.254`.

### S3: Acesso público bloqueado + HTTPS obrigatório
Nenhum bucket aceita requisições HTTP ou políticas que exponham dados publicamente.

### KMS com key rotation automático
Chaves KMS são rotacionadas anualmente de forma automática. A janela de deleção mínima em prod é de 30 dias.

### VPC Flow Logs
Todo tráfego de rede é logado para fins de auditoria e troubleshooting. Retenção de 365 dias em prod.

### Least Privilege (IAM)
Roles são criadas com políticas mínimas necessárias. Nenhuma role recebe `*` em `Action` sem justificativa documentada.

## Módulos e Responsabilidades

| Módulo          | O que provisionamento                                     |
|-----------------|-----------------------------------------------------------|
| `kms`           | Chaves de criptografia com alias e key policy             |
| `vpc`           | Rede completa: subnets, IGW, NAT, route tables, flow logs |
| `s3`            | Buckets seguros com lifecycle e bucket policy             |
| `iam-role`      | Roles e instance profiles com menor privilégio            |
| `security-group`| SGs declarativos com regras explícitas                    |
| `cloudwatch`    | Log groups, alarmes e dashboard                           |
| `ec2`           | Instâncias com EBS criptografado e IMDSv2                 |

## Fluxo de Deploy

```
1. terraform init    ← baixa providers e módulos
2. terraform plan    ← gera plano de execução (sem alterar nada)
3. terraform apply   ← aplica as mudanças
```

Nunca aplique diretamente sem revisar o `plan`. Em prod, o apply usa o arquivo `.tfplan` gerado na etapa anterior.

## Estado Remoto

O `terraform.tfstate` deve ficar em S3 com lock via DynamoDB. Nunca commite o arquivo de estado no repositório.

```hcl
backend "s3" {
  bucket         = "minha-empresa-terraform-state"
  key            = "<env>/terraform.tfstate"
  region         = "us-east-1"
  dynamodb_table = "terraform-lock"
  encrypt        = true
}
```
