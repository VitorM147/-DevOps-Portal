output "instance_id" {
  description = "ID da instância EC2"
  value       = aws_instance.this.id
}

output "instance_arn" {
  description = "ARN da instância EC2"
  value       = aws_instance.this.arn
}

output "private_ip" {
  description = "IP privado da instância"
  value       = aws_instance.this.private_ip
}

output "availability_zone" {
  description = "AZ onde a instância foi provisionada"
  value       = aws_instance.this.availability_zone
}
