variable "environment" {
  description = "Nome do ambiente (dev, hml, prod)"
  type        = string
}

variable "role_name" {
  description = "Nome da role (será prefixado com o ambiente)"
  type        = string
}

variable "description" {
  description = "Descrição da finalidade da role"
  type        = string
  default     = ""
}

variable "assume_role_policy" {
  description = "JSON da trust policy (quem pode assumir a role)"
  type        = string
}

variable "managed_policy_arns" {
  description = "Lista de ARNs de políticas AWS gerenciadas para anexar"
  type        = list(string)
  default     = []
}

variable "inline_policy" {
  description = "JSON de política inline customizada (null = não criar)"
  type        = string
  default     = null
}

variable "create_instance_profile" {
  description = "Criar Instance Profile associado (para uso em EC2)"
  type        = bool
  default     = false
}

variable "max_session_duration" {
  description = "Duração máxima da sessão em segundos (3600 a 43200)"
  type        = number
  default     = 3600
}

variable "path" {
  description = "Path IAM da role"
  type        = string
  default     = "/"
}

variable "tags" {
  description = "Tags adicionais para todos os recursos"
  type        = map(string)
  default     = {}
}
