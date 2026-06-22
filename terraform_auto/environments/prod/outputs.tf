output "vpc_id" {
  description = "ID da VPC PROD"
  value       = module.vpc.vpc_id
}

output "private_subnet_ids" {
  description = "IDs das subnets privadas PROD"
  value       = module.vpc.private_subnet_ids
}

output "kms_key_arn" {
  description = "ARN da chave KMS PROD"
  value       = module.kms.key_arn
  sensitive   = true
}
