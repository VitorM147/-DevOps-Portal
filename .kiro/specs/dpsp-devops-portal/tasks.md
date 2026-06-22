# Implementation Plan: DPSP DevOps Portal

## Overview

Esta implementação criará uma plataforma web self-service baseada em microservices que automatiza operações DevOps para o Grupo DPSP. O sistema será desenvolvido usando Python para os microservices backend, TypeScript/React para o frontend, e infraestrutura AWS serverless.

A arquitetura seguirá padrões de microservices com comunicação assíncrona via SQS, armazenamento em DynamoDB, e integração com GitLab API, AWS ECR, ArgoCD e Microsoft Teams.

## Tasks

- [ ] 1. Setup da infraestrutura base e configuração
  - [-] 1.1 Criar estrutura de pastas para microservices Python
    - Criar diretórios para cada microservice (gitlab_service, ecr_service, argocd_service, orchestrator, etc.)
    - Configurar requirements.txt com dependências (boto3, pydantic, fastapi, requests)
    - Setup de pytest para testes unitários
    - _Requirements: 11.1, 11.2, 11.3_

  - [-] 1.2 Configurar API Gateway e autenticação JWT
    - Definir rotas e mapeamentos para todos os endpoints
    - Implementar validação de token JWT do Azure AD
    - Configurar rate limiting (1000 requests/min por usuário)
    - _Requirements: 1.1, 11.4_

  - [~] 1.3 Criar tabelas DynamoDB e modelos de dados
    - Implementar Request_Table com schema completo
    - Implementar Audit_Table com TTL de 365 dias
    - Criar modelos Pydantic para Request, AuditEvent, ExecutionResult
    - _Requirements: 6.4, 9.1, 9.4_

- [ ] 2. Implementar GitLab_Service
  - [~] 2.1 Criar cliente GitLab API e operações básicas
    - Implementar GitLabClient com autenticação via token
    - Criar métodos para subgroup creation, repository creation, member management
    - Adicionar tratamento de erros específicos do GitLab (409 conflicts, rate limiting)
    - _Requirements: 2.1, 2.2, 2.7, 2.8_

  - [~] 2.2 Implementar criação de subgroups com validação
    - Implementar create_subgroup endpoint com validação de nomenclatura
    - Adicionar requester como maintainer automaticamente
    - Configurar CI/CD variables (AWS_REGION, GITOPS_REPO)
    - _Requirements: 2.1, 2.2, 2.5_

  - [~] 2.3 Implementar criação de repositórios com templates
    - Implementar create_repository endpoint com compliance framework
    - Configurar branch protection rules para main branch
    - Adicionar templates .gitlab-ci.yml baseados no tipo de projeto
    - _Requirements: 2.3, 2.4, 2.6_

  - [ ]* 2.4 Escrever testes unitários para GitLab_Service
    - Testar criação de subgroups com mocking da API GitLab
    - Testar tratamento de erros (recursos existentes, falhas de API)
    - Testar validação de nomenclatura e parâmetros
    - _Requirements: 2.7, 2.8_

- [ ] 3. Implementar ECR_Service
  - [~] 3.1 Criar cliente AWS ECR e operações básicas
    - Implementar ECRClient usando boto3 com assume role
    - Criar métodos para repository creation e policy management
    - Implementar retry logic para throttling da AWS
    - _Requirements: 3.1, 3.6, 14.6_

  - [~] 3.2 Implementar criação de repositórios ECR
    - Implementar create_repository endpoint com lifecycle policies
    - Configurar políticas de acesso para contas AWS target
    - Adicionar tagging com metadata (app_name, owner, product)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

  - [ ]* 3.3 Escrever testes unitários para ECR_Service
    - Testar criação de repositórios com mocking do boto3
    - Testar aplicação de lifecycle policies
    - Testar tratamento de repositórios existentes
    - _Requirements: 3.6_

- [~] 4. Checkpoint - Testar serviços básicos
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 5. Implementar ArgoCD_Service
  - [~] 5.1 Criar gerador de templates ArgoCD
    - Implementar Template_Parser para parsing de YAML templates
    - Criar templates base para Deployment, Service, e Kustomization
    - Implementar substituição de variáveis ({{ENV}}, {{VERSION}}, {{IMAGE_TAG}})
    - _Requirements: 4.1, 4.2, 13.1, 13.6_

  - [~] 5.2 Implementar geração de manifests Kubernetes
    - Implementar create_manifests endpoint
    - Gerar estrutura Kustomize com base e overlays
    - Incluir labels Datadog (tags.datadoghq.com/env, service, version)
    - _Requirements: 4.1, 4.2, 4.3_

  - [~] 5.3 Configurar health checks e resource limits
    - Implementar health check probes (liveness e readiness)
    - Configurar resource limits (CPU: 500m, Memory: 512Mi)
    - Configurar resource requests (CPU: 100m, Memory: 256Mi)
    - _Requirements: 4.4, 4.5_

  - [~] 5.4 Implementar criação de merge requests
    - Implementar integração com argocd-global-manifests repository
    - Criar merge request automaticamente após geração de manifests
    - Usar ECR repository URI do ECR_Service
    - _Requirements: 4.6, 4.7_

  - [ ]* 5.5 Escrever testes para ArgoCD_Service
    - Testar parsing e formatação de templates YAML
    - Testar geração de manifests com diferentes parâmetros
    - Validar schema Kubernetes dos manifests gerados
    - _Requirements: 13.2, 13.4, 13.5_

- [ ] 6. Implementar Request_Parser e validação
  - [~] 6.1 Criar parser de formulários de solicitação
    - Implementar Request_Parser para parsing de form data
    - Adicionar validação de nomenclatura (kebab-case, caracteres permitidos)
    - Implementar sanitização contra injection attacks
    - _Requirements: 12.1, 12.5, 12.6_

  - [~] 6.2 Implementar Request_Formatter para round-trip
    - Implementar formatação de Request objects para form data
    - Garantir propriedade round-trip (parse → format → parse)
    - Adicionar validação de dados estruturados
    - _Requirements: 12.3, 12.4_

  - [ ]* 6.3 Escrever testes de round-trip para parsers
    - **Property 1: Round trip consistency para Request objects**
    - **Validates: Requirements 12.4**
    - Testar parse → format → parse produz objeto equivalente
    - _Requirements: 12.4_

  - [ ]* 6.4 Escrever testes de validação de formulários
    - Testar validação de nomenclatura e caracteres
    - Testar sanitização de input malicioso
    - Testar retorno de erros descritivos
    - _Requirements: 12.2, 12.5, 12.6_

- [ ] 7. Implementar Approval_Service e integração Teams
  - [~] 7.1 Criar gerador de Adaptive Cards
    - Implementar templates de Adaptive Cards para Microsoft Teams
    - Incluir botões Approve/Reject com webhook callbacks
    - Mostrar detalhes da solicitação (requester, tipo, ações)
    - _Requirements: 5.1, 5.2, 5.3_

  - [~] 7.2 Implementar envio e processamento de webhooks
    - Implementar envio de Adaptive Cards para Teams_Channel
    - Criar webhook handler para processar aprovações/rejeições
    - Registrar identidade do approver e timestamp
    - _Requirements: 5.4, 5.5, 5.6_

  - [~] 7.3 Implementar sistema de expiração
    - Implementar timeout de 24 horas para aprovações
    - Expirar requests não aprovados automaticamente
    - Enviar notificação de expiração
    - _Requirements: 5.7_

  - [ ]* 7.4 Escrever testes para Approval_Service
    - Testar geração de Adaptive Cards
    - Testar processamento de webhooks approve/reject
    - Testar sistema de expiração com mock de tempo
    - _Requirements: 5.1, 5.4, 5.7_

- [ ] 8. Implementar Orchestrator e coordenação de operações
  - [~] 8.1 Criar state machine para requests
    - Implementar RequestStateMachine com transições de estado
    - Definir sequências de operação para cada tipo de request
    - Implementar timeouts por operação (GitLab: 120s, ECR: 60s, ArgoCD: 180s)
    - _Requirements: 6.1, 6.6_

  - [~] 8.2 Implementar coordenação de operações
    - Implementar execução sequencial de operations
    - Adicionar tratamento de partial failures
    - Registrar execution_results para cada operação
    - _Requirements: 6.2, 6.3_

  - [~] 8.3 Implementar comunicação assíncrona via SQS
    - Configurar SQS queues para comunicação entre services
    - Implementar publicação de progress events
    - Configurar Dead Letter Queue para mensagens falhadas
    - _Requirements: 6.4, 14.7_

  - [~] 8.4 Implementar suporte a rollback
    - Criar operações de rollback para failed requests
    - Implementar cleanup de recursos parcialmente criados
    - _Requirements: 6.7_

  - [ ]* 8.5 Escrever testes para Orchestrator
    - Testar state machine transitions
    - Testar partial failure handling
    - Testar timeout e rollback operations
    - _Requirements: 6.2, 6.3, 6.6, 6.7_

- [~] 9. Checkpoint - Testar fluxo de aprovação end-to-end
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 10. Implementar Access_Service para gerenciamento de permissões
  - [~] 10.1 Implementar grant/revoke access
    - Implementar endpoints para adicionar/remover usuários GitLab
    - Validar níveis de acesso (Reporter, Developer, Maintainer)
    - Verificar existência de usuário antes de conceder acesso
    - _Requirements: 7.1, 7.4, 7.6_

  - [~] 10.2 Implementar sistema de expiração de acesso
    - Configurar data de expiração baseada em parâmetros
    - Implementar revogação automática quando acesso expira
    - Suportar atualização de nível de acesso e expiração
    - _Requirements: 7.2, 7.3, 7.7_

  - [ ]* 10.3 Escrever testes para Access_Service
    - Testar grant/revoke access com diferentes níveis
    - Testar sistema de expiração
    - Testar validação de usuários existentes
    - _Requirements: 7.1, 7.2, 7.6, 7.7_

- [ ] 11. Implementar Pipeline_Service para diagnóstico
  - [~] 11.1 Implementar diagnóstico de pipelines CI/CD
    - Analisar status de pipelines GitLab
    - Verificar configuração de CI/CD variables
    - Validar acessibilidade de repositórios ECR
    - _Requirements: 8.1, 8.2, 8.3_

  - [~] 11.2 Implementar validação de manifests ArgoCD
    - Validar sintaxe de manifests ArgoCD
    - Identificar problemas comuns (variables faltando, erros de permissão)
    - Retornar relatório estruturado com recomendações
    - _Requirements: 8.4, 8.5, 8.6_

  - [ ]* 11.3 Escrever testes para Pipeline_Service
    - Testar diagnóstico com diferentes cenários de falha
    - Testar validação de manifests YAML
    - Testar identificação de problemas comuns
    - _Requirements: 8.1, 8.4, 8.6_

- [ ] 12. Implementar Audit_Service e compliance
  - [~] 12.1 Implementar logging de eventos
    - Registrar todas as operações em Audit_Table
    - Incluir timestamp, requester identity, e approver identity
    - Mascarar dados sensíveis (tokens, passwords) nos logs
    - _Requirements: 9.1, 9.2, 9.3, 9.7_

  - [~] 12.2 Implementar consulta e filtros de auditoria
    - Suportar filtros por data, service, e operation type
    - Implementar exportação de logs em formato JSON
    - Aplicar TTL de 365 dias automaticamente
    - _Requirements: 9.4, 9.5, 9.6_

  - [ ]* 12.3 Escrever testes para Audit_Service
    - Testar logging com diferentes tipos de eventos
    - Testar filtros e consultas
    - Testar mascaramento de dados sensíveis
    - _Requirements: 9.1, 9.7_

- [ ] 13. Implementar Notification_Service
  - [~] 13.1 Implementar notificações via Teams
    - Enviar notificação de completion para requester
    - Enviar notificação de failure com detalhes do erro
    - Incluir número de protocolo e resumo da operação
    - _Requirements: 10.1, 10.2, 10.3_

  - [~] 13.2 Implementar templates e retry logic
    - Criar templates para diferentes tipos de request
    - Implementar retry até 3 tentativas para falhas de entrega
    - Notificar requester em caso de rejeição
    - _Requirements: 10.4, 10.5, 10.6_

  - [ ]* 13.3 Escrever testes para Notification_Service
    - Testar envio de notificações com diferentes templates
    - Testar retry logic e tratamento de falhas
    - Testar notificações de completion, failure e rejection
    - _Requirements: 10.1, 10.2, 10.6_

- [ ] 14. Implementar tratamento de erros e resiliência
  - [~] 14.1 Implementar circuit breaker para GitLab API
    - Configurar circuit breaker após 5 falhas consecutivas
    - Implementar fallback behavior durante circuit open
    - _Requirements: 14.5_

  - [~] 14.2 Implementar retry mechanisms e error handling
    - Exponential backoff para AWS API (1s, 2s, 4s)
    - Timeout handling com HTTP 504 e context
    - Retorno de erros estruturados com códigos específicos
    - _Requirements: 14.1, 14.2, 14.4, 14.6_

  - [~] 14.3 Implementar validação e conflict handling
    - HTTP 400 para validation errors com field-specific messages
    - HTTP 409 para resource conflicts com existing resource info
    - HTTP 502 para external service unavailability
    - _Requirements: 14.3, 14.4_

  - [ ]* 14.4 Escrever testes para error handling
    - Testar circuit breaker behavior
    - Testar retry logic e backoff
    - Testar diferentes tipos de error responses
    - _Requirements: 14.1, 14.2, 14.5_

- [ ] 15. Implementar frontend React Portal
  - [~] 15.1 Setup Next.js e estrutura base
    - Configurar Next.js 14 com TypeScript
    - Setup Material-UI para componente library
    - Configurar Azure AD/Microsoft Entra ID para SSO
    - _Requirements: 1.1_

  - [~] 15.2 Implementar componentes de formulário
    - Criar RequestFormComponent para diferentes tipos de request
    - Implementar validação client-side com nomenclature rules
    - Adicionar preview de ações antes de submission
    - _Requirements: 1.2, 1.3_

  - [~] 15.3 Implementar dashboard e tracking
    - Criar DashboardComponent com pending requests e history
    - Implementar real-time status updates
    - Mostrar system health status dos backend services
    - _Requirements: 1.4, 1.5, 1.6, 1.7_

  - [~] 15.4 Implementar geração de protocol numbers
    - Gerar unique protocol number para cada request
    - Mostrar protocol number após submission
    - _Requirements: 1.4_

  - [ ]* 15.5 Escrever testes para componentes React
    - Testar form validation e submission
    - Testar dashboard display e updates
    - Testar Azure AD authentication flow
    - _Requirements: 1.1, 1.2, 1.5_

- [ ] 16. Implementar sistema de configuração
  - [~] 16.1 Implementar carregamento de configuração S3
    - Carregar Configuration_File do S3 na inicialização
    - Implementar reload automático a cada 5 minutos
    - Cache de configuração para reduzir chamadas S3
    - _Requirements: 11.1, 11.6, 15.6_

  - [~] 16.2 Implementar gestão de secrets
    - Carregar tokens e webhooks do AWS Secrets Manager
    - Configurar minimal IAM privileges para cada microservice
    - _Requirements: 11.2, 11.5_

  - [~] 16.3 Implementar validação de team membership
    - Validar membership antes de permitir submission
    - Carregar configuração de teams e permissões
    - _Requirements: 11.3_

  - [ ]* 16.4 Escrever testes para sistema de configuração
    - Testar loading de configuração do S3
    - Testar validação de team membership
    - Testar gestão de secrets
    - _Requirements: 11.1, 11.3, 11.6_

- [ ] 17. Performance e otimização
  - [~] 17.1 Otimizar cold start de Lambda functions
    - Minimizar imports e inicializações desnecessárias
    - Implementar connection pooling para DynamoDB
    - Configurar memory allocation otimizada
    - _Requirements: 15.4_

  - [~] 17.2 Implementar caching e auto-scaling
    - Cache de configuração por 5 minutos
    - Configurar auto-scaling para DynamoDB tables
    - Otimizar bundle size do frontend
    - _Requirements: 15.5, 15.6_

  - [~] 17.3 Configurar rate limiting e monitoring
    - Configurar rate limiting no API Gateway
    - Implementar health checks para services
    - _Requirements: 15.7_

- [ ] 18. Deployment e configuração AWS
  - [~] 18.1 Criar infraestrutura com CloudFormation/CDK
    - Definir Lambda functions, API Gateway, DynamoDB tables
    - Configurar SQS queues e Dead Letter Queues
    - Setup S3 bucket para configuração e CloudFront para frontend
    - _Requirements: 11.1, 6.4, 14.7_

  - [~] 18.2 Configurar IAM roles e policies
    - Criar roles com minimal privileges para cada service
    - Configurar cross-account access para ECR operations
    - _Requirements: 11.5_

  - [~] 18.3 Deploy da aplicação React
    - Configurar AWS Amplify para S3/CloudFront deployment
    - Setup CI/CD pipeline para frontend updates
    - _Requirements: 1.1_

- [ ] 19. Final checkpoint - Testes de integração
  - [~] 19.1 Testar fluxo completo create-project
    - Portal → Approval → GitLab → ECR → ArgoCD → Notification
    - Validar todos os artefatos criados
    - _Requirements: 1.1 through 6.7_

  - [~] 19.2 Testar fluxos de erro e recovery
    - Partial failures, timeouts, external service errors
    - Circuit breaker behavior, retry mechanisms
    - _Requirements: 14.1 through 14.7_

  - [ ]* 19.3 Testes de performance e load testing
    - 100 usuários concurrent, response times
    - Lambda cold start performance
    - _Requirements: 15.1, 15.3, 15.4_

- [~] 20. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties where applicable
- Unit tests validate specific examples and edge cases
- The implementation uses Python for backend microservices and TypeScript for React frontend
- All services follow microservices architecture with independent databases and async communication