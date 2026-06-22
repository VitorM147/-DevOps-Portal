variable "environment" {
  description = "Nome do ambiente (dev, hml, prod)"
  type        = string
}

variable "kms_key_arn" {
  description = "ARN da chave KMS para criptografar os log groups"
  type        = string
  default     = null
}

variable "default_retention_days" {
  description = "Retenção padrão dos log groups em dias"
  type        = number
  default     = 90
}

variable "log_groups" {
  description = "Lista de log groups a criar"
  type = list(object({
    name           = string
    retention_days = optional(number)
  }))
  default = []
}

variable "alarms" {
  description = "Lista de alarmes CloudWatch"
  type = list(object({
    alarm_name          = string
    comparison_operator = string
    evaluation_periods  = number
    metric_name         = string
    namespace           = string
    period              = number
    statistic           = string
    threshold           = number
    description         = optional(string)
    alarm_actions       = optional(list(string))
    ok_actions          = optional(list(string))
    treat_missing_data  = optional(string)
  }))
  default = []
}

variable "create_dashboard" {
  description = "Criar dashboard CloudWatch para o ambiente"
  type        = bool
  default     = false
}

variable "tags" {
  description = "Tags adicionais para todos os recursos"
  type        = map(string)
  default     = {}
}
