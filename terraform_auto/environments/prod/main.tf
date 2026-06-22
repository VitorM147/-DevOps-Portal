################################################################################
# Ambiente: PROD
# Descrição: Produção — alta disponibilidade, proteções máximas, retenção
#            longa de logs e termination protection habilitado.
################################################################################

terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Backend OBRIGATÓRIO em prod — nunca use local state
  # backend "s3" {
  #   bucket         = "minha-empresa-terraform-state"
  #   key            = "prod/terraform.tfstate"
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
      Environment = "prod"
      ManagedBy   = "Terraform"
    }
  }
}

module "kms" {
  source      = "../../modules/kms"
  environment = "prod"
  key_alias   = "landing-zone"
  description = "Chave KMS do ambiente PROD"

  deletion_window_in_days = 30 # máximo — proteção extra em prod
}

module "vpc" {
  source      = "../../modules/vpc"
  environment = "prod"

  cidr_block         = "10.2.0.0/16"
  public_subnets     = ["10.2.1.0/24", "10.2.2.0/24", "10.2.3.0/24"]
  private_subnets    = ["10.2.10.0/24", "10.2.11.0/24", "10.2.12.0/24"]
  availability_zones = ["${var.aws_region}a", "${var.aws_region}b", "${var.aws_region}c"]

  enable_nat_gateway      = true
  enable_flow_logs        = true
  flow_log_retention_days = 365 # retenção de 1 ano em prod
}

module "sg_app" {
  source      = "../../modules/security-group"
  environment = "prod"
  name        = "app"
  description = "Security Group para aplicações PROD"
  vpc_id      = module.vpc.vpc_id

  ingress_rules = [
    {
      description = "HTTPS interno"
      from_port   = 443
      to_port     = 443
      protocol    = "tcp"
      cidr_ipv4   = "10.2.0.0/16"
    }
  ]
}

module "s3_artifacts" {
  source      = "../../modules/s3"
  environment = "prod"
  bucket_name = "minha-empresa-prod-artifacts"
  kms_key_arn = module.kms.key_arn

  enable_versioning = true
  enable_lifecycle  = true
  force_destroy     = false # NUNCA permitir em prod
  expiration_days   = 2555  # 7 anos
}

module "cloudwatch" {
  source      = "../../modules/cloudwatch"
  environment = "prod"
  kms_key_arn = module.kms.key_arn

  default_retention_days = 365

  log_groups = [
    { name = "/app/prod/application", retention_days = 365 },
    { name = "/app/prod/access",      retention_days = 365 },
    { name = "/app/prod/audit",       retention_days = 2555 }
  ]

  alarms = [
    {
      alarm_name          = "high-cpu"
      comparison_operator = "GreaterThanThreshold"
      evaluation_periods  = 3
      metric_name         = "CPUUtilization"
      namespace           = "AWS/EC2"
      period              = 300
      statistic           = "Average"
      threshold           = 80
      description         = "CPU acima de 80% por 15 minutos"
    }
  ]

  create_dashboard = true
}
