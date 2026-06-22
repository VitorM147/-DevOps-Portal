# Requirements Document

## Introduction

O **Portal DevOps DPSP** é uma plataforma web self-service baseada em microservices que automatiza operações DevOps para o Grupo DPSP. A plataforma permite que as equipes solicitem provisionamento de infraestrutura, criação de repositórios e gerenciamento de acesso através de um portal web, com fluxos de aprovação tratados via Microsoft Teams.

O sistema atende às necessidades complexas de um ambiente AWS multi-conta (39+ contas), instância GitLab centralizada e equipes diversas (Digital B2C, Digital Canais, PreVendas, Backoffice, TiSaude) fornecendo uma camada de automação unificada mantendo controles rigorosos de aprovação e trilhas de auditoria abrangentes.

## Glossary

- **Portal**: Interface web React que permite aos usuários solicitar operações DevOps
- **Request**: Solicitação de operação DevOps criada por um usuário através do Portal
- **Orchestrator**: Serviço que coordena operações compostas entre múltiplos microservices
- **GitLab_Service**: Microserviço responsável por operações na API do GitLab
- **ECR_Service**: Microserviço responsável por operações de ECR na AWS
- **ArgoCD_Service**: Microserviço responsável por geração de manifests ArgoCD
- **Approval_Service**: Microserviço que gerencia aprovações via Microsoft Teams
- **Notification_Service**: Microserviço que envia notificações aos usuários
- **Audit_Service**: Microserviço que registra eventos de auditoria
- **Access_Service**: Microserviço que gerencia permissões de acesso
- **Pipeline_Service**: Microserviço que diagnóstica pipelines CI/CD
- **Teams_Channel**: Canal Microsoft Teams configurado para receber solicitações de aprovação
- **Adaptive_Card**: Interface de aprovação exibida no Microsoft Teams
- **Requester**: Usuário que submete uma solicitação através do Portal
- **Approver**: Usuário autorizado a aprovar solicitações no Microsoft Teams
- **Subgroup**: Namespace GitLab que organiza repositórios por domínio/equipe
- **Repository**: Repositório GitLab criado dentro de um Subgroup
- **ECR_Repository**: Repositório de container na AWS Elastic Container Registry
- **ArgoCD_Manifest**: Arquivo YAML que define deployment no Kubernetes via ArgoCD
- **Request_Table**: Tabela DynamoDB que armazena solicitações do sistema
- **Audit_Table**: Tabela DynamoDB que armazena eventos de auditoria
- **Configuration_File**: Arquivo JSON no S3 que contém configurações do sistema

## Requirements

### Requirement 1: Portal Web de Solicitações

**User Story:** Como desenvolvedor DPSP, eu quero acessar um portal web para solicitar recursos DevOps, para que eu possa automatizar provisionamento sem intervenção manual.

#### Acceptance Criteria

1. THE Portal SHALL authenticate users via Azure AD/Microsoft Entra ID with SSO
2. WHEN a user accesses the Portal, THE Portal SHALL display available request types (criar-projeto, criar-repo, liberar-acesso, revogar-acesso)
3. THE Portal SHALL validate form inputs according to nomenclature rules before submission
4. WHEN a user submits a request form, THE Portal SHALL generate a unique protocol number
5. THE Portal SHALL display request history with status tracking for the authenticated user
6. THE Portal SHALL provide real-time status updates for pending requests
7. THE Portal SHALL display system health status showing availability of backend services

### Requirement 2: Criação de Projetos GitLab

**User Story:** Como desenvolvedor, eu quero criar um novo projeto com subgroup e repositório GitLab, para que eu possa começar desenvolvimento com estrutura padronizada.

#### Acceptance Criteria

1. WHEN a create-project request is approved, THE GitLab_Service SHALL create a subgroup in grupo-dpsp namespace
2. THE GitLab_Service SHALL add the requester as maintainer to the created subgroup
3. THE GitLab_Service SHALL create a repository within the subgroup with compliance framework enabled
4. THE GitLab_Service SHALL configure branch protection rules for main branch
5. THE GitLab_Service SHALL add CI/CD variables (AWS_REGION, GITOPS_REPO) to the repository
6. THE GitLab_Service SHALL initialize repository with .gitlab-ci.yml template based on project type
7. IF subgroup already exists, THEN THE GitLab_Service SHALL return a descriptive error with existing URL
8. IF repository already exists, THEN THE GitLab_Service SHALL return a descriptive error with existing URL

### Requirement 3: Repositórios ECR

**User Story:** Como desenvolvedor, eu quero que repositórios ECR sejam criados automaticamente, para que eu possa armazenar imagens Docker sem configuração manual.

#### Acceptance Criteria

1. WHEN a create-project or create-repository request is approved, THE ECR_Service SHALL create an ECR repository in Shared Account (990365368476)
2. THE ECR_Service SHALL apply lifecycle policy to keep last 5 develop images and 10 release images
3. THE ECR_Service SHALL configure access policies allowing pull from target AWS accounts
4. THE ECR_Service SHALL tag repository with app_name, owner, and product metadata
5. THE ECR_Service SHALL return repository URI for use in CI/CD pipelines
6. IF ECR repository already exists, THEN THE ECR_Service SHALL return existing repository information

### Requirement 4: Manifests ArgoCD

**User Story:** Como DevOps, eu quero que manifests ArgoCD sejam gerados automaticamente, para que aplicações possam ser deployadas via GitOps.

#### Acceptance Criteria

1. WHEN a create-project request is approved, THE ArgoCD_Service SHALL generate Kubernetes deployment manifests
2. THE ArgoCD_Service SHALL create Kustomize structure with base and overlay configurations
3. THE ArgoCD_Service SHALL include Datadog integration labels (tags.datadoghq.com/env, service, version)
4. THE ArgoCD_Service SHALL configure health check probes (liveness and readiness)
5. THE ArgoCD_Service SHALL set resource limits (CPU: 500m, Memory: 512Mi) and requests (CPU: 100m, Memory: 256Mi)
6. THE ArgoCD_Service SHALL create merge request in argocd-global-manifests repository
7. THE ArgoCD_Service SHALL use ECR repository URI from ECR_Service in container image specification

### Requirement 5: Fluxo de Aprovação via Teams

**User Story:** Como gestor, eu quero revisar e aprovar solicitações via Microsoft Teams, para que eu possa manter controle sobre mudanças de infraestrutura.

#### Acceptance Criteria

1. WHEN a request is submitted, THE Approval_Service SHALL send Adaptive Card to configured Teams_Channel
2. THE Adaptive Card SHALL display request details including requester, operation type, and actions to be executed
3. THE Adaptive Card SHALL provide Approve and Reject buttons with webhook callbacks
4. WHEN an approver clicks Approve, THE Approval_Service SHALL update request status to approved
5. WHEN an approver clicks Reject, THE Approval_Service SHALL update request status to rejected
6. THE Approval_Service SHALL record approver identity and timestamp in Request_Table
7. IF approval is not received within 24 hours, THEN THE Approval_Service SHALL expire the request

### Requirement 6: Orquestração de Operações

**User Story:** Como sistema, eu quero coordenar operações entre microservices, para que requests complexos sejam executados de forma consistente.

#### Acceptance Criteria

1. WHEN a request is approved, THE Orchestrator SHALL execute operations in defined sequence
2. THE Orchestrator SHALL handle partial failures by stopping execution and reporting error state
3. WHEN an operation fails, THE Orchestrator SHALL record failure details in execution_results
4. THE Orchestrator SHALL publish progress events to SQS for async communication
5. WHEN all operations complete successfully, THE Orchestrator SHALL update request status to completed
6. THE Orchestrator SHALL implement timeout controls for each operation (GitLab: 120s, ECR: 60s, ArgoCD: 180s)
7. THE Orchestrator SHALL support rollback operations for failed requests

### Requirement 7: Gerenciamento de Acesso

**User Story:** Como desenvolvedor, eu quero solicitar acesso a repositórios GitLab, para que eu possa colaborar em projetos específicos.

#### Acceptance Criteria

1. WHEN an access request is approved, THE Access_Service SHALL add user to GitLab group/project with specified role
2. THE Access_Service SHALL set access expiration date based on request parameters
3. WHEN access expires, THE Access_Service SHALL automatically revoke user permissions
4. THE Access_Service SHALL support access level validation (Reporter, Developer, Maintainer)
5. WHEN revoking access, THE Access_Service SHALL remove user from GitLab group/project
6. THE Access_Service SHALL verify user exists in GitLab before granting access
7. IF user already has access, THEN THE Access_Service SHALL update existing access level and expiration

### Requirement 8: Diagnóstico de Pipelines

**User Story:** Como desenvolvedor, eu quero diagnosticar problemas em pipelines CI/CD, para que eu possa resolver falhas rapidamente.

#### Acceptance Criteria

1. WHEN pipeline diagnosis is requested, THE Pipeline_Service SHALL analyze GitLab CI/CD pipeline status
2. THE Pipeline_Service SHALL check CI/CD variables configuration
3. THE Pipeline_Service SHALL verify ECR repository accessibility
4. THE Pipeline_Service SHALL validate ArgoCD manifest syntax
5. THE Pipeline_Service SHALL return structured diagnosis report with actionable recommendations
6. THE Pipeline_Service SHALL identify common issues (missing variables, permission errors, manifest errors)

### Requirement 9: Auditoria e Compliance

**User Story:** Como auditor, eu quero rastrear todas as operações DevOps, para que eu possa manter compliance e investigar incidentes.

#### Acceptance Criteria

1. THE Audit_Service SHALL record all operations in Audit_Table with timestamp and requester identity
2. THE Audit_Service SHALL log request parameters and execution results
3. THE Audit_Service SHALL include approver identity for approved requests
4. THE Audit_Service SHALL set TTL of 365 days for audit records
5. THE Audit_Service SHALL support filtering audit events by date range, service, and operation type
6. THE Audit_Service SHALL export audit logs in JSON format for external analysis
7. THE Audit_Service SHALL mask sensitive data (tokens, passwords) in audit logs

### Requirement 10: Sistema de Notificações

**User Story:** Como usuário, eu quero receber notificações sobre o status das minhas solicitações, para que eu saiba quando operações são concluídas.

#### Acceptance Criteria

1. WHEN request execution completes, THE Notification_Service SHALL send notification to requester via Teams
2. WHEN request fails, THE Notification_Service SHALL send notification with error details
3. THE Notification_Service SHALL include protocol number and operation summary in notifications
4. WHEN request is rejected, THE Notification_Service SHALL notify requester with rejection reason
5. THE Notification_Service SHALL support notification templates for different request types
6. THE Notification_Service SHALL retry failed notification deliveries up to 3 times

### Requirement 11: Configuração e Segurança

**User Story:** Como administrador, eu quero gerenciar configurações do sistema de forma centralizada, para que eu possa ajustar comportamentos sem redeploy.

#### Acceptance Criteria

1. THE system SHALL load configuration from S3 Configuration_File at startup
2. THE system SHALL store sensitive tokens and webhooks in AWS Secrets Manager
3. THE system SHALL validate team membership before allowing request submission
4. THE system SHALL enforce rate limiting of 1000 requests per minute per user
5. THE system SHALL use minimal IAM privileges for each microservice
6. WHEN configuration is updated, THE system SHALL reload configuration within 5 minutes
7. THE system SHALL encrypt data in transit using TLS 1.2 or higher

### Requirement 12: Parser de Formulários de Solicitação

**User Story:** Como sistema, eu quero parsear e validar formulários de solicitação, para que dados sejam processados corretamente.

#### Acceptance Criteria

1. WHEN a request form is submitted, THE Request_Parser SHALL parse form data into structured Request object
2. WHEN form data is invalid, THE Request_Parser SHALL return descriptive validation errors
3. THE Request_Formatter SHALL format Request objects back into form data for editing
4. FOR ALL valid Request objects, parsing then formatting then parsing SHALL produce equivalent object (round-trip property)
5. THE Request_Parser SHALL validate nomenclature rules (kebab-case names, allowed characters)
6. THE Request_Parser SHALL sanitize input data to prevent injection attacks

### Requirement 13: Parser de Templates ArgoCD

**User Story:** Como sistema, eu quero parsear e gerar templates ArgoCD, para que manifests sejam criados com estrutura padronizada.

#### Acceptance Criteria

1. WHEN ArgoCD manifest generation is requested, THE Template_Parser SHALL parse template YAML files
2. WHEN template has syntax errors, THE Template_Parser SHALL return descriptive parsing errors
3. THE Template_Formatter SHALL format manifest objects back into valid YAML
4. FOR ALL valid manifest objects, parsing then formatting then parsing SHALL produce equivalent object (round-trip property)
5. THE Template_Parser SHALL validate Kubernetes API schema compliance
6. THE Template_Parser SHALL substitute template variables ({{ENV}}, {{VERSION}}, {{IMAGE_TAG}})

### Requirement 14: Tratamento de Erros e Resiliência

**User Story:** Como sistema, eu quero tratar falhas de forma graceful, para que usuários recebam informações úteis sobre problemas.

#### Acceptance Criteria

1. WHEN external service is unavailable, THE system SHALL return HTTP 502 with retry-after header
2. WHEN request timeout occurs, THE system SHALL return HTTP 504 with operation context
3. WHEN validation fails, THE system SHALL return HTTP 400 with specific field errors
4. WHEN resource conflicts occur, THE system SHALL return HTTP 409 with existing resource information
5. THE system SHALL implement circuit breaker for GitLab API after 5 consecutive failures
6. THE system SHALL use exponential backoff for AWS API throttling (1s, 2s, 4s intervals)
7. WHEN SQS message processing fails 3 times, THE system SHALL move message to Dead Letter Queue

### Requirement 15: Performance e Escalabilidade

**User Story:** Como usuário, eu quero que o sistema responda rapidamente, para que eu possa trabalhar de forma eficiente.

#### Acceptance Criteria

1. THE Portal SHALL load initial page within 2 seconds on 3G connection
2. WHEN submitting request, THE API SHALL respond within 5 seconds for validation
3. THE system SHALL support 100 concurrent users without performance degradation
4. THE Lambda functions SHALL have cold start time under 3 seconds
5. THE DynamoDB tables SHALL auto-scale read/write capacity based on demand
6. THE system SHALL cache configuration data for 5 minutes to reduce S3 calls
7. WHEN system load exceeds capacity, THE API Gateway SHALL apply rate limiting with HTTP 429