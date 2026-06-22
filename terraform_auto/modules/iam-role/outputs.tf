output "role_arn" {
  description = "ARN da IAM Role"
  value       = aws_iam_role.this.arn
}

output "role_name" {
  description = "Nome da IAM Role"
  value       = aws_iam_role.this.name
}

output "role_id" {
  description = "ID único da IAM Role"
  value       = aws_iam_role.this.unique_id
}

output "instance_profile_arn" {
  description = "ARN do Instance Profile (se criado)"
  value       = var.create_instance_profile ? aws_iam_instance_profile.this[0].arn : null
}

output "instance_profile_name" {
  description = "Nome do Instance Profile (se criado)"
  value       = var.create_instance_profile ? aws_iam_instance_profile.this[0].name : null
}
