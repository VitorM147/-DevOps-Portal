"""
ArgoCD manifest generator — produces Kustomize-based Kubernetes manifests.

Implements Requirements 4.1–4.5:
  - Kustomize structure (base + overlays)
  - Datadog integration labels
  - Health check probes
  - Resource limits and requests
"""

from typing import Optional


def generate_manifests(
    app_name: str,
    ecr_repo_uri: str,
    namespace: str = "default",
    environments: Optional[list[str]] = None,
) -> dict[str, str]:
    """
    Generate a complete set of Kustomize manifests for a deployment.

    Returns a dict mapping file paths to YAML content:
      base/kustomization.yaml
      base/deployment.yaml
      base/service.yaml
      overlays/{env}/kustomization.yaml (for each environment)

    Parameters:
        app_name: Application name (kebab-case)
        ecr_repo_uri: Full ECR repository URI
        namespace: Kubernetes namespace
        environments: List of environments (default: DEV, QA, PRD)
    """
    if environments is None:
        environments = ["dev", "qa", "prd"]

    manifests: dict[str, str] = {}

    # Base kustomization
    manifests["base/kustomization.yaml"] = _base_kustomization(app_name)
    manifests["base/deployment.yaml"] = _deployment(app_name, ecr_repo_uri, namespace)
    manifests["base/service.yaml"] = _service(app_name, namespace)

    # Overlays per environment
    for env in environments:
        manifests[f"overlays/{env}/kustomization.yaml"] = _overlay_kustomization(
            app_name, env
        )

    return manifests


def _base_kustomization(app_name: str) -> str:
    return f"""apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

metadata:
  name: {app_name}

resources:
  - deployment.yaml
  - service.yaml

commonLabels:
  app.kubernetes.io/name: {app_name}
  app.kubernetes.io/managed-by: argocd
"""


def _deployment(app_name: str, ecr_repo_uri: str, namespace: str) -> str:
    """
    Generate Deployment manifest with:
      - Datadog labels (Requirement 4.3)
      - Health checks (Requirement 4.4)
      - Resource limits/requests (Requirement 4.5)
    """
    return f"""apiVersion: apps/v1
kind: Deployment
metadata:
  name: {app_name}
  namespace: {namespace}
  labels:
    app.kubernetes.io/name: {app_name}
    tags.datadoghq.com/env: "{{{{ENV}}}}"
    tags.datadoghq.com/service: {app_name}
    tags.datadoghq.com/version: "{{{{VERSION}}}}"
spec:
  replicas: 2
  selector:
    matchLabels:
      app.kubernetes.io/name: {app_name}
  template:
    metadata:
      labels:
        app.kubernetes.io/name: {app_name}
        tags.datadoghq.com/env: "{{{{ENV}}}}"
        tags.datadoghq.com/service: {app_name}
        tags.datadoghq.com/version: "{{{{VERSION}}}}"
    spec:
      containers:
        - name: {app_name}
          image: {ecr_repo_uri}:{{{{IMAGE_TAG}}}}
          ports:
            - containerPort: 8080
              protocol: TCP
          resources:
            requests:
              cpu: 100m
              memory: 256Mi
            limits:
              cpu: 500m
              memory: 512Mi
          livenessProbe:
            httpGet:
              path: /health
              port: 8080
            initialDelaySeconds: 30
            periodSeconds: 10
            timeoutSeconds: 5
            failureThreshold: 3
          readinessProbe:
            httpGet:
              path: /health
              port: 8080
            initialDelaySeconds: 10
            periodSeconds: 5
            timeoutSeconds: 3
            failureThreshold: 3
          env:
            - name: DD_ENV
              valueFrom:
                fieldRef:
                  fieldPath: metadata.labels['tags.datadoghq.com/env']
            - name: DD_SERVICE
              valueFrom:
                fieldRef:
                  fieldPath: metadata.labels['tags.datadoghq.com/service']
            - name: DD_VERSION
              valueFrom:
                fieldRef:
                  fieldPath: metadata.labels['tags.datadoghq.com/version']
"""


def _service(app_name: str, namespace: str) -> str:
    return f"""apiVersion: v1
kind: Service
metadata:
  name: {app_name}
  namespace: {namespace}
  labels:
    app.kubernetes.io/name: {app_name}
spec:
  type: ClusterIP
  selector:
    app.kubernetes.io/name: {app_name}
  ports:
    - port: 80
      targetPort: 8080
      protocol: TCP
"""


def _overlay_kustomization(app_name: str, env: str) -> str:
    replicas = {"dev": 1, "qa": 2, "prd": 3}.get(env, 2)
    return f"""apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

namespace: {app_name}-{env}

resources:
  - ../../base

replicas:
  - name: {app_name}
    count: {replicas}

patches:
  - target:
      kind: Deployment
      name: {app_name}
    patch: |-
      - op: replace
        path: /metadata/labels/tags.datadoghq.com~1env
        value: {env}
      - op: replace
        path: /spec/template/metadata/labels/tags.datadoghq.com~1env
        value: {env}
"""
