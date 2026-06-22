################################################################################
# Módulo: Security Group
# Descrição: Security Group com regras de ingress/egress declarativas.
#            Por padrão, bloqueia todo tráfego e exige abertura explícita.
################################################################################

locals {
  common_tags = merge(var.tags, {
    Environment = var.environment
    ManagedBy   = "Terraform"
    Module      = "security-group"
  })
}

resource "aws_security_group" "this" {
  name        = "${var.environment}-${var.name}"
  description = var.description
  vpc_id      = var.vpc_id

  tags = merge(local.common_tags, { Name = "${var.environment}-${var.name}" })

  lifecycle {
    create_before_destroy = true
  }
}

# ── Regras de entrada (ingress) ───────────────────────────────────────────────
resource "aws_vpc_security_group_ingress_rule" "this" {
  for_each = { for rule in var.ingress_rules : rule.description => rule }

  security_group_id = aws_security_group.this.id
  description       = each.value.description
  from_port         = each.value.from_port
  to_port           = each.value.to_port
  ip_protocol       = each.value.protocol

  # Prioridade: security_group_id > cidr (nunca os dois juntos)
  cidr_ipv4                    = lookup(each.value, "cidr_ipv4", null)
  referenced_security_group_id = lookup(each.value, "source_security_group_id", null)

  tags = merge(local.common_tags, { Name = "${var.environment}-${var.name}-ingress-${each.key}" })
}

# ── Regras de saída (egress) ──────────────────────────────────────────────────
resource "aws_vpc_security_group_egress_rule" "this" {
  for_each = { for rule in var.egress_rules : rule.description => rule }

  security_group_id = aws_security_group.this.id
  description       = each.value.description
  from_port         = each.value.from_port
  to_port           = each.value.to_port
  ip_protocol       = each.value.protocol

  cidr_ipv4                    = lookup(each.value, "cidr_ipv4", null)
  referenced_security_group_id = lookup(each.value, "source_security_group_id", null)

  tags = merge(local.common_tags, { Name = "${var.environment}-${var.name}-egress-${each.key}" })
}
