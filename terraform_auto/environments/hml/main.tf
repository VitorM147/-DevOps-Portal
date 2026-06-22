################################################################################
# Ambiente: HML (Homologação)
# Descrição: Espelho próximo de produção com NAT Gateway habilitado.
################################################################################

terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # backend "s3" {
  #   bucket         = "minha-empresa-terraform-state"
  #   key            = "hml/terraform.tfstate"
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
      Environment = "hml"
      ManagedBy   = "Terraform"
    }
  }
}

module "kms" {
  source      = "../../modules/kms"
  environment = "hml"
  key_alias   = "landing-zone"
  description = "Chave KMS do ambiente HML"
}

module "vpc" {
  source      = "../../modules/vpc"
  environment = "hml"

  cidr_block         = "10.1.0.0/16"
  public_subnets     = ["10.1.1.0/24", "10.1.2.0/24"]
  private_subnets    = ["10.1.10.0/24", "10.1.11.0/24"]
  availability_zones = ["${var.aws_region}a", "${var.aws_region}b"]

  enable_nat_gateway      = true
  enable_flow_logs        = true
  flow_log_retention_days = 60
}

module "sg_app" {
  source      = "../../modules/security-group"
  environment = "hml"
  name        = "app"
  description = "Security Group para aplicações HML"
  vpc_id      = module.vpc.vpc_id

  ingress_rules = [
    {
      description = "HTTPS interno"
      from_port   = 443
      to_port     = 443
      protocol    = "tcp"
      cidr_ipv4   = "10.1.0.0/16"
    }
  ]
}

module "s3_artifacts" {
  source      = "../../modules/s3"
  environment = "hml"
  bucket_name = "minha-empresa-hml-artifacts"
  kms_key_arn = module.kms.key_arn

  enable_versioning = true
  enable_lifecycle  = true
  expiration_days   = 180
}

module "cloudwatch" {
  source      = "../../modules/cloudwatch"
  environment = "hml"
  kms_key_arn = module.kms.key_arn

  log_groups = [
    { name = "/app/hml/application", retention_days = 60 },
    { name = "/app/hml/access",      retention_days = 60 }
  ]

  create_dashboard = true
}
