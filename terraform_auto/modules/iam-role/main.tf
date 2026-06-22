################################################################################
# Módulo: IAM Role
# Descrição: Role IAM com trust policy configurável e políticas gerenciadas
#            ou inline. Segue princípio do menor privilégio.
################################################################################

locals {
  common_tags = merge(var.tags, {
    Environment = var.environment
    ManagedBy   = "Terraform"
    Module      = "iam-role"
  })
}

resource "aws_iam_role" "this" {
  name                 = "${var.environment}-${var.role_name}"
  description          = var.description
  max_session_duration = var.max_session_duration
  path                 = var.path

  assume_role_policy = var.assume_role_policy

  tags = merge(local.common_tags, { Name = "${var.environment}-${var.role_name}" })
}

# ── Políticas AWS gerenciadas (ex: ReadOnlyAccess) ────────────────────────────
resource "aws_iam_role_policy_attachment" "managed" {
  for_each = toset(var.managed_policy_arns)

  role       = aws_iam_role.this.name
  policy_arn = each.value
}

# ── Política inline customizada ────────────────────────────────────────────────
resource "aws_iam_role_policy" "inline" {
  count = var.inline_policy != null ? 1 : 0

  name   = "${var.environment}-${var.role_name}-inline"
  role   = aws_iam_role.this.id
  policy = var.inline_policy
}

# ── Instance Profile (para EC2) ───────────────────────────────────────────────
resource "aws_iam_instance_profile" "this" {
  count = var.create_instance_profile ? 1 : 0
  name  = "${var.environment}-${var.role_name}-profile"
  role  = aws_iam_role.this.name
  tags  = local.common_tags
}
