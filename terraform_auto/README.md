# terraform-aws-modules — Landing Zone

Estrutura de Terraform reutilizável para provisionamento de Landing Zone na AWS.

## Estrutura

```
terraform_auto/
├── modules/
│   ├── vpc/            — VPC, subnets, route tables, IGW, NAT
│   ├── s3/             — Buckets com versionamento, criptografia e policies
│   ├── iam-role/       — Roles e policies IAM
│   ├── kms/            — Chaves KMS para criptografia
│   ├── security-group/ — Security Groups reutilizáveis
│   ├── cloudwatch/     — Log groups e alarmes
│   └── ec2/            — Instâncias EC2 com padrões de segurança
├── environments/
│   ├── dev/
│   ├── hml/
│   └── prod/
├── docs/
├── scripts/
└── README.md
```

## Como usar

Cada ambiente em `environments/` chama os módulos com suas próprias variáveis:

```hcl
module "vpc" {
  source      = "../../modules/vpc"
  environment = "dev"
  cidr_block  = "10.0.0.0/16"
}
```

## Pré-requisitos

- Terraform >= 1.5
- AWS CLI configurado
- Permissões IAM adequadas

## Workflow por ambiente

```bash
cd environments/dev
terraform init
terraform plan
terraform apply
```

## Convenções

- Todos os recursos recebem a tag `Environment` e `ManagedBy = "Terraform"`
- Criptografia habilitada por padrão em S3 e EBS
- VPC Flow Logs ativados em todos os ambientes
