output "vpc_id" {
  description = "ID da VPC HML"
  value       = module.vpc.vpc_id
}

output "private_subnet_ids" {
  description = "IDs das subnets privadas HML"
  value       = module.vpc.private_subnet_ids
}

output "kms_key_arn" {
  description = "ARN da chave KMS HML"
  value       = module.kms.key_arn
}
