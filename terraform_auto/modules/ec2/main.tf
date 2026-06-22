################################################################################
# Módulo: EC2
# Descrição: Instância EC2 com EBS criptografado, IMDSv2 obrigatório e
#            SSM habilitado (sem necessidade de SSH aberto).
################################################################################

locals {
  common_tags = merge(var.tags, {
    Environment = var.environment
    ManagedBy   = "Terraform"
    Module      = "ec2"
  })
}

data "aws_ami" "amazon_linux" {
  count       = var.ami_id == null ? 1 : 0
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-*-x86_64"]
  }
}

resource "aws_instance" "this" {
  ami                    = var.ami_id != null ? var.ami_id : data.aws_ami.amazon_linux[0].id
  instance_type          = var.instance_type
  subnet_id              = var.subnet_id
  vpc_security_group_ids = var.security_group_ids
  iam_instance_profile   = var.instance_profile_name
  key_name               = var.key_name

  # IMDSv2 obrigatório — mitigação contra SSRF
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  # EBS raiz criptografado
  root_block_device {
    volume_type           = var.root_volume_type
    volume_size           = var.root_volume_size
    encrypted             = true
    kms_key_id            = var.kms_key_arn
    delete_on_termination = true
  }

  # Proteção contra término acidental em prod
  disable_api_termination = var.enable_termination_protection

  user_data = var.user_data

  tags = merge(local.common_tags, { Name = "${var.environment}-${var.name}" })

  volume_tags = merge(local.common_tags, { Name = "${var.environment}-${var.name}-root" })
}

# ── EBS Data volumes adicionais ───────────────────────────────────────────────
resource "aws_ebs_volume" "data" {
  for_each = { for vol in var.data_volumes : vol.name => vol }

  availability_zone = aws_instance.this.availability_zone
  size              = each.value.size
  type              = lookup(each.value, "type", "gp3")
  encrypted         = true
  kms_key_id        = var.kms_key_arn

  tags = merge(local.common_tags, { Name = "${var.environment}-${var.name}-${each.key}" })
}

resource "aws_volume_attachment" "data" {
  for_each = { for vol in var.data_volumes : vol.name => vol }

  device_name = each.value.device_name
  volume_id   = aws_ebs_volume.data[each.key].id
  instance_id = aws_instance.this.id
}
