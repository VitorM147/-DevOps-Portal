# Portal DevOps DPSP

Portal web self-service baseado em microservices que automatiza operações DevOps para o Grupo DPSP.

## Arquitetura

O sistema é composto por microservices independentes:

### Backend Services (Python/FastAPI)
- **gitlab_service** - Operações na API do GitLab (subgroups, repositories, access)
- **ecr_service** - Operações ECR na AWS (repositories, lifecycle policies)
- **argocd_service** - Geração de manifests ArgoCD
- **orchestrator** - Coordenação de operações entre serviços
- **approval_service** - Gerenciamento de aprovações via Microsoft Teams
- **notification_service** - Envio de notificações aos usuários
- **audit_service** - Registro de eventos de auditoria
- **access_service** - Gerenciamento de permissões de acesso
- **pipeline_service** - Diagnóstico de pipelines CI/CD

### Frontend (React/Next.js)
- **frontend** - Interface web com autenticação Azure AD

### Shared Components
- **shared** - Modelos de dados, configurações e utilitários compartilhados

### Infrastructure
- **infrastructure** - Templates CloudFormation/CDK para deployment AWS

## Configuração de Desenvolvimento

### Backend Services

Cada microservice tem sua própria estrutura:
```
service_name/
├── __init__.py
├── requirements.txt
├── pytest.ini
└── tests/
    └── __init__.py
```

Para configurar um serviço:
```bash
cd service_name
pip install -r requirements.txt
pytest
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

## Testes

Cada serviço inclui configuração de pytest com marcadores:
- `unit`: Testes unitários
- `integration`: Testes de integração  
- `slow`: Testes demorados

Execute testes em um serviço:
```bash
cd service_name
pytest -m unit
```

## Requirements

Implementa os requisitos 11.1, 11.2 e 11.3:
- 11.1: Sistema carrega configuração do S3
- 11.2: Tokens e webhooks armazenados no AWS Secrets Manager  
- 11.3: Validação de membership antes de permitir requests