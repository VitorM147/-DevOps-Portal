"""
ECR Service — Microserviço para operações de AWS Elastic Container Registry.

Implements:
  - ECR repository creation in Shared Account (990365368476)
  - Lifecycle policy configuration (5 develop, 10 release images)
  - Cross-account access policies
  - Repository tagging (app_name, owner, product)
"""
