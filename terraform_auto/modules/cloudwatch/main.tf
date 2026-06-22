################################################################################
# Módulo: CloudWatch
# Descrição: Log groups com retenção configurável e alarmes padrão para
#            monitoramento de infraestrutura.
################################################################################

locals {
  common_tags = merge(var.tags, {
    Environment = var.environment
    ManagedBy   = "Terraform"
    Module      = "cloudwatch"
  })
}

# ── Log Groups ────────────────────────────────────────────────────────────────
resource "aws_cloudwatch_log_group" "this" {
  for_each = { for lg in var.log_groups : lg.name => lg }

  name              = each.value.name
  retention_in_days = lookup(each.value, "retention_days", var.default_retention_days)
  kms_key_id        = var.kms_key_arn

  tags = merge(local.common_tags, { Name = each.value.name })
}

# ── Alarmes ───────────────────────────────────────────────────────────────────
resource "aws_cloudwatch_metric_alarm" "this" {
  for_each = { for alarm in var.alarms : alarm.alarm_name => alarm }

  alarm_name          = "${var.environment}-${each.value.alarm_name}"
  comparison_operator = each.value.comparison_operator
  evaluation_periods  = each.value.evaluation_periods
  metric_name         = each.value.metric_name
  namespace           = each.value.namespace
  period              = each.value.period
  statistic           = each.value.statistic
  threshold           = each.value.threshold
  alarm_description   = lookup(each.value, "description", "Alarme gerenciado por Terraform")
  alarm_actions       = lookup(each.value, "alarm_actions", [])
  ok_actions          = lookup(each.value, "ok_actions", [])
  treat_missing_data  = lookup(each.value, "treat_missing_data", "notBreaching")

  tags = merge(local.common_tags, { Name = "${var.environment}-${each.value.alarm_name}" })
}

# ── Dashboard básico ──────────────────────────────────────────────────────────
resource "aws_cloudwatch_dashboard" "this" {
  count          = var.create_dashboard ? 1 : 0
  dashboard_name = "${var.environment}-landing-zone"

  dashboard_body = jsonencode({
    widgets = [
      {
        type = "text"
        properties = {
          markdown = "# ${var.environment} — Landing Zone Dashboard\nAmbiente gerenciado por Terraform."
        }
      }
    ]
  })
}
