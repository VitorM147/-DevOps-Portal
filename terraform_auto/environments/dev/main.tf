################################################################################
# Ambiente: DEV
# Descrição: Instância mínima para desenvolvimento — NAT Gateway desabilitado
#            para reduzir custo.
################################################################################

terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Descomente e ajuste para usar backend remoto (S3 + DynamoDB)
  # backend "s3" {
  #   bucket         = "minha-empresa-terraform-state"
  #   key            = "dev/terraform.tfstate"
  #   region         = "us-east-1"
  #   dynamodb_table = "terraform-lock"
  #   encrypt        = true
  # }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "landing-zone"
      Environment = "dev"
      ManagedBy   = "Terraform"
    }
  }
}

# ── KMS ───────────────────────────────────────────────────────────────────────
module "kms" {
  source      = "../../modules/kms"
  environment = "dev"
  key_alias   = "landing-zone"
  description = "Chave KMS do ambiente DEV"
}

# ── VPC ───────────────────────────────────────────────────────────────────────
module "vpc" {
  source      = "../../modules/vpc"
  environment = "dev"

  cidr_block         = "10.0.0.0/16"
  public_subnets     = ["10.0.1.0/24", "10.0.2.0/24"]
  private_subnets    = ["10.0.10.0/24", "10.0.11.0/24"]
  availability_zones = ["${var.aws_region}a", "${var.aws_region}b"]

  enable_nat_gateway      = false # desabilitado em dev para economia
  enable_flow_logs        = true
  flow_log_retention_days = 30
}

# ── Security Group ────────────────────────────────────────────────────────────
module "sg_app" {
  source      = "../../modules/security-group"
  environment = "dev"
  name        = "app"
  description = "Security Group para aplicações DEV"
  vpc_id      = module.vpc.vpc_id

  ingress_rules = [
    {
      description = "HTTPS interno"
      from_port   = 443
      to_port     = 443
      protocol    = "tcp"
      cidr_ipv4   = "10.0.0.0/16"
    }
  ]
}

# ── S3 ────────────────────────────────────────────────────────────────────────
module "s3_artifacts" {
  source      = "../../modules/s3"
  environment = "dev"
  bucket_name = "minha-empresa-dev-artifacts"
  kms_key_arn = module.kms.key_arn

  enable_versioning = true
  enable_lifecycle  = true
  expiration_days   = 90
}

# ── CloudWatch ────────────────────────────────────────────────────────────────
module "cloudwatch" {
  source      = "../../modules/cloudwatch"
  environment = "dev"
  kms_key_arn = module.kms.key_arn

  log_groups = [
    { name = "/app/dev/application", retention_days = 30 },
    { name = "/app/dev/access",      retention_days = 30 }
  ]

  create_dashboard = true
}
