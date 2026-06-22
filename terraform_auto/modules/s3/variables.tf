variable "environment" {
  description = "Nome do ambiente (dev, hml, prod)"
  type        = string
}

variable "bucket_name" {
  description = "Nome do bucket S3 (deve ser globalmente único)"
  type        = string
}

variable "kms_key_arn" {
  description = "ARN da chave KMS para criptografia (null = AES256)"
  type        = string
  default     = null
}

variable "enable_versioning" {
  description = "Habilitar versionamento do bucket"
  type        = bool
  default     = true
}

variable "enable_lifecycle" {
  description = "Habilitar políticas de lifecycle"
  type        = bool
  default     = true
}

variable "transition_ia_days" {
  description = "Dias para mover objetos para STANDARD_IA"
  type        = number
  default     = 30
}

variable "transition_glacier_days" {
  description = "Dias para mover objetos para GLACIER"
  type        = number
  default     = 90
}

variable "expiration_days" {
  description = "Dias para expirar objetos"
  type        = number
  default     = 365
}

variable "logging_bucket" {
  description = "Nome do bucket de destino para access logs (null = desabilitado)"
  type        = string
  default     = null
}

variable "force_destroy" {
  description = "Permitir destruição do bucket mesmo com objetos (cuidado em prod)"
  type        = bool
  default     = false
}

variable "tags" {
  description = "Tags adicionais para todos os recursos"
  type        = map(string)
  default     = {}
}
