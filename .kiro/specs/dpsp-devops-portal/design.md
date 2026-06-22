# Technical Design Document

## Overview

The **DPSP DevOps Portal** is a comprehensive microservices-based self-service platform that automates DevOps operations for Grupo DPSP. The platform enables teams to request infrastructure provisioning, repository creation, and access management through a web portal, with approval workflows handled via Microsoft Teams.

This design addresses the complex needs of a multi-account AWS environment (39+ accounts), centralized GitLab instance, and diverse teams (Digital B2C, Digital Canais, PreVendas, Backoffice, TiSaude) by providing a unified automation layer while maintaining strict approval controls and comprehensive audit trails.

The solution expands beyond simple GitLab automation to encompass a full DevOps lifecycle management platform, integrating GitLab, AWS services (ECR, Secrets Manager), Kubernetes/ArgoCD, and Microsoft Teams into a cohesive workflow.

## Architecture

### High-Level Architecture

```mermaid
graph TB
    User[User] --> Portal[React Portal<br/>S3 + CloudFront]
    Portal --> APIG[API Gateway<br/>JWT Auth]
    
    APIG --> GL[GitLab_Service<br/>Lambda]
    APIG --> ECR[ECR_Service<br/>Lambda]
    APIG --> ARG[ArgoCD_Service<br/>Lambda]
    APIG --> ACC[Access_Service<br/>Lambda]
    APIG --> PIP[Pipeline_Service<br/>Lambda]
    APIG --> AUD[Audit_Service<br/>Lambda]
    APIG --> ORCH[Orchestrator<br/>Lambda]
    APIG --> APPR[Approval_Service<br/>Lambda]
    APIG --> NOT[Notification_Service<br/>Lambda]
    
    ORCH --> SQS[SQS Queue<br/>Async Communication]
    APPR --> Teams[Microsoft Teams<br/>Adaptive Cards]
    NOT --> Teams
    
    GL --> DynGL[DynamoDB<br/>GitLab_Table]
    ECR --> DynECR[DynamoDB<br/>ECR_Table]
    ARG --> DynARG[DynamoDB<br/>ArgoCD_Table]
    ACC --> DynACC[DynamoDB<br/>Access_Table]
    PIP --> DynPIP[DynamoDB<br/>Pipeline_Table]
    AUD --> DynAUD[DynamoDB<br/>Audit_Table]
    ORCH --> DynORCH[DynamoDB<br/>Request_Table]
    APPR --> DynAPPR[DynamoDB<br/>Approval_Table]
    NOT --> DynNOT[DynamoDB<br/>Notification_Table]
    
    GL --> GitLab[GitLab API<br/>grupo-dpsp]
    ECR --> AWS[AWS SDK<br/>Shared Account]
    ARG --> ArgoCD[ArgoCD Manifests<br/>Repository]
    
    subgraph Config[Configuration Layer]
        S3Config[S3 Bucket<br/>config.json]
        Secrets[AWS Secrets Manager<br/>Tokens & Webhooks]
    end
    
    ALL --> Config
```

### Microservices Architecture Principles

1. **Service Independence**: Each microservice has its own database, deployment pipeline, and business logic
2. **Async Communication**: SQS queues for loose coupling between services
3. **Event Sourcing**: All operations generate audit events for traceability
4. **Fault Tolerance**: Dead letter queues and retry mechanisms for resilience
5. **Security**: Minimal IAM privileges and centralized secret management

### Request Lifecycle Flow

```mermaid
sequenceDiagram
    participant U as User
    participant P as Portal
    participant O as Orchestrator
    participant A as Approval_Service
    participant T as Teams
    participant GL as GitLab_Service
    participant ECR as ECR_Service
    participant AR as ArgoCD_Service
    participant N as Notification_Service
    
    U->>P: Submit Create Project Request
    P->>O: POST /requests
    O->>A: Send Approval Request
    A->>T: Send Adaptive Card
    T->>A: User Clicks Approve
    A->>O: Approval Confirmed (SQS)
    O->>GL: Create Subgroup & Repo
    O->>ECR: Create ECR Repository
    O->>AR: Generate ArgoCD Manifests
    O->>N: Send Completion Notification
    N->>T: Notify Requester
```

## Components and Interfaces

### Frontend Portal (React Application)

**Technology Stack:**
- React 18 with TypeScript
- Next.js 14 for SSR and routing
- Material-UI for component library
- Azure AD/Microsoft Entra ID for SSO authentication
- AWS Amplify for S3/CloudFront deployment

**Key Components:**

```typescript
interface DashboardComponent {
  pendingRequests: Request[];
  requestHistory: Request[];
  systemStatus: ServiceStatus[];
}

interface RequestFormComponent {
  formType: 'criar-projeto' | 'criar-repo' | 'liberar-acesso' | 'revogar-acesso';
  validation: FormValidationRules;
  preview: ActionPreview[];
}

interface Request {
  id: string;
  type: RequestType;
  status: 'pending_approval' | 'approved' | 'executing' | 'completed' | 'failed' | 'rejected';
  requester: UserInfo;
  parameters: Record<string, any>;
  createdAt: string;
  updatedAt: string;
  approver?: UserInfo;
  executionResults?: ExecutionResult[];
}
```

### API Gateway Configuration

**Authentication:** JWT token validation from Azure AD
**Rate Limiting:** 1000 requests per minute per user
**CORS:** Configured for portal domain only

**Route Configuration:**

```yaml
/requests:
  POST: Orchestrator.createRequest
  GET: Orchestrator.listRequests

/gitlab:
  POST /subgroups: GitLab_Service.createSubgroup
  POST /repositories: GitLab_Service.createRepository
  POST /members: GitLab_Service.addMember
  DELETE /members/{id}: GitLab_Service.removeMember

/ecr:
  POST /repositories: ECR_Service.createRepository

/argocd:
  POST /manifests: ArgoCD_Service.createManifests

/access:
  POST: Access_Service.grantAccess
  DELETE: Access_Service.revokeAccess
  PATCH /expiration: Access_Service.updateExpiration

/pipelines:
  GET /diagnose: Pipeline_Service.diagnosePipeline

/audit:
  GET /events: Audit_Service.getEvents
  POST /events: Audit_Service.recordEvent

/approvals:
  POST /webhook: Approval_Service.handleTeamsWebhook
```

### GitLab_Service

**Responsibilities:**
- Subgroup creation in `grupo-dpsp`
- Repository creation with compliance framework
- Branch protection and CI/CD pipeline setup
- User access management

**API Endpoints:**

```python
@app.post("/subgroups")
def create_subgroup(request: CreateSubgroupRequest) -> CreateSubgroupResponse:
    """
    Creates subgroup with CI/CD variables and adds requester as maintainer
    """

@app.post("/repositories")
def create_repository(request: CreateRepositoryRequest) -> CreateRepositoryResponse:
    """
    Creates repository with branch protection, compliance framework, and .gitlab-ci.yml
    """

@app.post("/members")
def add_member(request: AddMemberRequest) -> AddMemberResponse:
    """
    Adds user to GitLab group/project with specified access level
    """
```

**Data Model:**

```python
class CreateSubgroupRequest(BaseModel):
    name: str
    parent_id: int
    requester_id: str
    aws_account_id: str
    gitlab_role_arn: str

class CreateRepositoryRequest(BaseModel):
    name: str
    namespace_id: int
    description: str
    template_type: str  # 'backend', 'frontend', 'infrastructure'
    compliance_framework: bool = True
```

### ECR_Service

**Responsibilities:**
- ECR repository creation in Shared Account (990365368476)
- Lifecycle policy application
- Access policy configuration
- Resource tagging

**API Endpoints:**

```python
@app.post("/repositories")
def create_repository(request: CreateECRRepositoryRequest) -> CreateECRRepositoryResponse:
    """
    Creates ECR repository with lifecycle policy and access controls
    """

@app.post("/repositories/batch")
def create_repositories_batch(request: BatchCreateRequest) -> BatchCreateResponse:
    """
    Creates multiple ECR repositories in a single operation
    """
```

**Data Model:**

```python
class CreateECRRepositoryRequest(BaseModel):
    repository_name: str
    app_name: str
    owner: str
    product: str
    lifecycle_policy: Optional[Dict] = None

class ECRLifecyclePolicy(BaseModel):
    rules: List[ECRLifecycleRule]
    
class ECRLifecycleRule(BaseModel):
    rulePriority: int
    selection: Dict[str, Any]
    action: Dict[str, str]
```

### ArgoCD_Service

**Responsibilities:**
- ArgoCD manifest generation using real DPSP patterns
- Merge request creation in argocd-global-manifests
- Kustomize structure setup
- Datadog integration configuration

**API Endpoints:**

```python
@app.post("/manifests")
def create_manifests(request: CreateManifestsRequest) -> CreateManifestsResponse:
    """
    Creates ArgoCD manifest structure and opens MR
    """
```

**ArgoCD Manifest Templates:**

```yaml
# apps/{dominio}/{nome-app}/base/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: dpsp-{dominio}-{servico}
  namespace: dpsp-{dominio}
  labels:
    app: dpsp-{dominio}-{servico}
    version: v1
    tags.datadoghq.com/env: "{{ENV}}"
    tags.datadoghq.com/service: "dpsp-{dominio}-{servico}"
    tags.datadoghq.com/version: "{{VERSION}}"
spec:
  replicas: 2
  strategy:
    type: RollingUpdate
    rollingUpdate:
      maxSurge: 1
      maxUnavailable: 0
  selector:
    matchLabels:
      app: dpsp-{dominio}-{servico}
  template:
    metadata:
      labels:
        app: dpsp-{dominio}-{servico}
        version: v1
        tags.datadoghq.com/env: "{{ENV}}"
        tags.datadoghq.com/service: "dpsp-{dominio}-{servico}"
        tags.datadoghq.com/version: "{{VERSION}}"
    spec:
      containers:
      - name: dpsp-{dominio}-{servico}
        image: 990365368476.dkr.ecr.sa-east-1.amazonaws.com/dpsp-{dominio}-{servico}:{{IMAGE_TAG}}
        ports:
        - containerPort: 8080
          protocol: TCP
        env:
        - name: DD_ENV
          value: "{{ENV}}"
        - name: DD_SERVICE
          value: "dpsp-{dominio}-{servico}"
        - name: DD_VERSION
          value: "{{VERSION}}"
        resources:
          requests:
            memory: "256Mi"
            cpu: "100m"
          limits:
            memory: "512Mi"
            cpu: "500m"
        livenessProbe:
          httpGet:
            path: /health
            port: 8080
          initialDelaySeconds: 30
          periodSeconds: 10
        readinessProbe:
          httpGet:
            path: /ready
            port: 8080
          initialDelaySeconds: 5
          periodSeconds: 5
```

### Orchestrator

**Responsibilities:**
- Coordinate composite operations across services
- Manage request lifecycle and state transitions
- Handle partial failures and error reporting
- Publish progress events

**Operation Sequences:**

```python
class CreateProjectOperation:
    sequence = [
        ("GitLab_Service.createSubgroup", {"timeout": 120}),
        ("GitLab_Service.createRepository", {"timeout": 90}),
        ("ECR_Service.createRepository", {"timeout": 60}),
        ("ArgoCD_Service.createManifests", {"timeout": 180}),
    ]

class CreateRepositoryOperation:
    sequence = [
        ("GitLab_Service.createRepository", {"timeout": 90}),
        ("ECR_Service.createRepository", {"timeout": 60}),
    ]
```

**State Machine:**

```python
class RequestStateMachine:
    states = {
        'pending_approval': ['approved', 'rejected', 'expired'],
        'approved': ['executing'],
        'executing': ['completed', 'partial_failure', 'failed'],
        'completed': [],
        'failed': [],
        'partial_failure': [],
        'rejected': [],
        'expired': []
    }
```

### Approval_Service

**Responsibilities:**
- Generate and send Teams Adaptive Cards
- Handle approval/rejection webhooks
- Manage approval timeouts
- Update request status

**Teams Adaptive Card Template:**

```json
{
  "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
  "type": "AdaptiveCard",
  "version": "1.4",
  "body": [
    {
      "type": "TextBlock",
      "text": "Solicitação DevOps - #{protocol_number}",
      "weight": "Bolder",
      "size": "Medium"
    },
    {
      "type": "FactSet",
      "facts": [
        {"title": "Solicitante:", "value": "{requester_name}"},
        {"title": "Tipo:", "value": "{operation_type}"},
        {"title": "Data:", "value": "{timestamp}"}
      ]
    },
    {
      "type": "TextBlock",
      "text": "Ações a serem executadas:",
      "weight": "Bolder"
    },
    {
      "type": "TextBlock",
      "text": "{action_list}",
      "wrap": true
    }
  ],
  "actions": [
    {
      "type": "Action.Http",
      "title": "✅ Aprovar",
      "method": "POST",
      "url": "https://api.dpsp-portal.internal/approvals/webhook",
      "body": "{\"action\": \"approve\", \"request_id\": \"{request_id}\", \"approver_id\": \"{{approver.id}}\"}"
    },
    {
      "type": "Action.Http",
      "title": "❌ Rejeitar",
      "method": "POST",
      "url": "https://api.dpsp-portal.internal/approvals/webhook",
      "body": "{\"action\": \"reject\", \"request_id\": \"{request_id}\", \"approver_id\": \"{{approver.id}}\"}"
    }
  ]
}
```

## Data Models

### Request_Table (DynamoDB)

```python
class Request(BaseModel):
    request_id: str  # Partition Key (UUID v4)
    timestamp: str   # Sort Key (ISO 8601)
    type: RequestType
    status: RequestStatus
    requester_id: str
    requester_name: str
    parameters: Dict[str, Any]
    approver_id: Optional[str] = None
    approver_name: Optional[str] = None
    execution_results: List[ExecutionResult] = []
    created_at: str
    updated_at: str
    expires_at: str
    
class ExecutionResult(BaseModel):
    service: str
    operation: str
    status: str  # 'success', 'failed', 'skipped'
    message: Optional[str] = None
    data: Optional[Dict[str, Any]] = None
    timestamp: str
```

### Audit_Table (DynamoDB)

```python
class AuditEvent(BaseModel):
    event_id: str    # Partition Key (UUID v4)
    timestamp: str   # Sort Key (ISO 8601)
    request_id: Optional[str] = None
    service: str
    operation: str
    requester_id: str
    requester_name: str
    target: str
    parameters: Dict[str, Any]
    approver_id: Optional[str] = None
    result: str  # 'success' or 'failure'
    error_message: Optional[str] = None
    ttl: int  # TTL for 365 days
```

### Configuration Data Model

```json
{
  "subgroups": [
    {
      "name": "digital-b2c",
      "display_name": "Digital B2C",
      "aws_account_id": "123456789012",
      "gitlab_role_arn": "arn:aws:iam::123456789012:role/GitLabRole",
      "allowed_teams": ["digital-b2c", "platform-team"]
    }
  ],
  "platform_team": [
    "user1@dpsp.com.br",
    "user2@dpsp.com.br"
  ],
  "teams_channel": {
    "webhook_url": "https://outlook.office.com/webhook/...",
    "channel_id": "approval-channel"
  },
  "cicd_variables": {
    "AWS_REGION": "sa-east-1",
    "GITOPS_REPO": "grupo-dpsp/arquitetura-artefatos/argocd-global-manifests"
  },
  "ecr_lifecycle_policy": {
    "rules": [
      {
        "rulePriority": 1,
        "description": "Keep last 5 develop images",
        "selection": {
          "tagStatus": "tagged",
          "tagPrefixList": ["develop"],
          "countType": "imageCountMoreThan",
          "countNumber": 5
        },
        "action": {"type": "expire"}
      }
    ]
  }
}
```

## Error Handling

### Error Classification

1. **Validation Errors** (HTTP 400)
   - Invalid input parameters
   - Nomenclature violations
   - Missing required fields

2. **Authorization Errors** (HTTP 403)
   - Insufficient permissions
   - Team membership validation failures

3. **Resource Conflicts** (HTTP 409)
   - Existing subgroups/repositories
   - Duplicate resource creation

4. **External Service Errors** (HTTP 502/503)
   - GitLab API failures
   - AWS service errors
   - Teams webhook failures

5. **Timeout Errors** (HTTP 504)
   - Operation timeout exceeded
   - External service response delays

### Error Response Format

```json
{
  "error": {
    "code": "GITLAB_REPOSITORY_EXISTS",
    "message": "Repository dpsp-digital-backend already exists in namespace grupo-dpsp/digital-b2c",
    "details": {
      "existing_repository_url": "https://gitlab.dpsp.internal/grupo-dpsp/digital-b2c/dpsp-digital-backend",
      "suggested_action": "Choose a different repository name or use existing repository"
    },
    "request_id": "12345678-1234-1234-1234-123456789012",
    "timestamp": "2024-01-15T10:30:00Z"
  }
}
```

### Retry Mechanisms

**GitLab API Rate Limiting:**
- Exponential backoff: 1s, 2s, 4s
- Maximum 3 retries
- Circuit breaker for 429 errors

**AWS API Throttling:**
- AWS SDK built-in retry logic
- Custom backoff for ECR operations
- DynamoDB auto-scaling for capacity issues

**SQS Message Processing:**
- Dead Letter Queue after 3 failures
- Visibility timeout: 5 minutes
- Batch processing for high throughput

## Testing Strategy

### Unit Testing
- **Coverage Target**: 90% for business logic
- **Framework**: pytest for Python services, Jest for React frontend
- **Mocking**: External API calls (GitLab, AWS, Teams) mocked in unit tests
- **Test Categories**:
  - Input validation and sanitization
  - Business logic correctness
  - Error handling and edge cases
  - Configuration loading and caching

### Integration Testing
- **GitLab API Integration**: Test against GitLab sandbox instance
- **AWS Integration**: Test ECR operations in development account
- **Teams Integration**: Test webhook delivery and adaptive card rendering
- **Database Integration**: Test DynamoDB operations with local instance

### End-to-End Testing
- **Full Request Lifecycle**: Portal → Approval → Execution → Notification
- **Cross-Service Communication**: Verify SQS message flow and service coordination
- **Error Scenarios**: Partial failures, timeouts, external service unavailability

### Performance Testing
- **Load Testing**: 100 concurrent requests using Locust
- **API Gateway Limits**: Verify rate limiting and throttling
- **Lambda Cold Starts**: Measure and optimize initialization time
- **DynamoDB Performance**: Test read/write capacity scaling

### Security Testing
- **Authentication**: JWT token validation and expiration
- **Authorization**: RBAC and team membership verification
- **Input Sanitization**: SQL injection, XSS prevention
- **Secrets Management**: Verify no secrets in logs or responses

### Property-Based Testing Applicability Assessment

The DPSP DevOps Portal involves infrastructure automation, external service orchestration, and UI interactions. Most operations are deterministic workflows with external dependencies (GitLab API, AWS services, Teams webhooks) rather than pure functions with varied input spaces.

**Property-Based Testing is NOT appropriate** for this feature because:

1. **Infrastructure Operations**: GitLab subgroup creation, ECR repository setup, and ArgoCD manifest generation are one-time infrastructure provisioning operations
2. **External Service Integration**: Operations depend on external APIs with side effects
3. **Workflow Orchestration**: The system primarily coordinates between services rather than transforming data
4. **UI Components**: React components for form handling and display

**Alternative Testing Approaches:**
- **Integration Tests**: Verify service coordination and external API integration
- **Contract Tests**: Ensure API compatibility between microservices  
- **Snapshot Tests**: Validate ArgoCD manifest templates and Teams adaptive cards
- **Mock-Based Unit Tests**: Test business logic with mocked external dependencies

The testing strategy will focus on integration testing, comprehensive mocking, and end-to-end workflow validation rather than property-based testing.
