output "log_group_arns" {
  description = "Mapa nome → ARN dos log groups criados"
  value       = { for k, v in aws_cloudwatch_log_group.this : k => v.arn }
}

output "alarm_arns" {
  description = "Mapa nome → ARN dos alarmes criados"
  value       = { for k, v in aws_cloudwatch_metric_alarm.this : k => v.arn }
}

output "dashboard_arn" {
  description = "ARN do dashboard CloudWatch (se criado)"
  value       = var.create_dashboard ? aws_cloudwatch_dashboard.this[0].dashboard_arn : null
}
