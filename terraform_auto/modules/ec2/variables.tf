variable "environment" {
  description = "Nome do ambiente (dev, hml, prod)"
  type        = string
}

variable "name" {
  description = "Nome da instância (será prefixado com o ambiente)"
  type        = string
}

variable "ami_id" {
  description = "ID da AMI (null = usa Amazon Linux 2023 mais recente)"
  type        = string
  default     = null
}

variable "instance_type" {
  description = "Tipo da instância EC2"
  type        = string
  default     = "t3.micro"
}

variable "subnet_id" {
  description = "ID da subnet onde a instância será lançada"
  type        = string
}

variable "security_group_ids" {
  description = "Lista de IDs de Security Groups"
  type        = list(string)
}

variable "instance_profile_name" {
  description = "Nome do Instance Profile IAM (para SSM e permissões)"
  type        = string
  default     = null
}

variable "key_name" {
  description = "Nome do Key Pair EC2 (preferir SSM — deixar null se possível)"
  type        = string
  default     = null
}

variable "kms_key_arn" {
  description = "ARN da chave KMS para criptografia do EBS"
  type        = string
  default     = null
}

variable "root_volume_type" {
  description = "Tipo do volume raiz (gp3 recomendado)"
  type        = string
  default     = "gp3"
}

variable "root_volume_size" {
  description = "Tamanho do volume raiz em GB"
  type        = number
  default     = 20
}

variable "enable_termination_protection" {
  description = "Proteger instância contra término acidental (recomendado em prod)"
  type        = bool
  default     = false
}

variable "user_data" {
  description = "Script de user_data para inicialização da instância"
  type        = string
  default     = null
}

variable "data_volumes" {
  description = "Volumes EBS adicionais de dados"
  type = list(object({
    name        = string
    size        = number
    device_name = string
    type        = optional(string)
  }))
  default = []
}

variable "tags" {
  description = "Tags adicionais para todos os recursos"
  type        = map(string)
  default     = {}
}
