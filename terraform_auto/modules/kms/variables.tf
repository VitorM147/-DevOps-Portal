variable "environment" {
  description = "Nome do ambiente (dev, hml, prod)"
  type        = string
}

variable "key_alias" {
  description = "Sufixo do alias da chave (ex: s3, rds, app)"
  type        = string
}

variable "description" {
  description = "Descrição da finalidade da chave KMS"
  type        = string
  default     = "Chave KMS gerenciada por Terraform"
}

variable "deletion_window_in_days" {
  description = "Janela de deletação da chave em dias (7 a 30)"
  type        = number
  default     = 30
}

variable "key_administrators" {
  description = "Lista de ARNs com permissão de administrar a chave"
  type        = list(string)
  default     = []
}

variable "key_users" {
  description = "Lista de ARNs com permissão de usar a chave"
  type        = list(string)
  default     = []
}

variable "tags" {
  description = "Tags adicionais para todos os recursos"
  type        = map(string)
  default     = {}
}
