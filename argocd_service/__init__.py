"""
ArgoCD Service — Microserviço para geração de manifests Kubernetes.

Implements:
  - Kustomize structure generation (base + overlays)
  - Deployment with Datadog labels, health checks, resource limits
  - Merge request creation in argocd-global-manifests repository
"""
