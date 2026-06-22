output "vpc_id" {
  description = "ID da VPC DEV"
  value       = module.vpc.vpc_id
}

output "private_subnet_ids" {
  description = "IDs das subnets privadas DEV"
  value       = module.vpc.private_subnet_ids
}

output "kms_key_arn" {
  description = "ARN da chave KMS DEV"
  value       = module.kms.key_arn
}

output "s3_artifacts_arn" {
  description = "ARN do bucket de artefatos DEV"
  value       = module.s3_artifacts.bucket_arn
}
