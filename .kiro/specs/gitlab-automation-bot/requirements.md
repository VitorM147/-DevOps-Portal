# Requirements Document

## Introdução

O **DPSP DevOps Portal** é uma plataforma self-service de automação de operações DevOps para o Grupo DPSP, construída como um conjunto de microsserviços independentes. A organização opera 39+ contas AWS, múltiplos times (Digital B2C, Digital Canais, PreVendas, Backoffice, TiSaude, entre outros) e uma instância GitLab central (`grupo-dpsp`) como plataforma de controle de código-fonte e CI/CD.

O dev acessa um **portal web** para preencher formulários visuais e submeter solicitações. Cada solicitação aguarda aprovação do time de Arquitetura de Tecnologia e DevOps via **notificação no Microsoft Teams** (Adaptive Card). Após aprovação, o microsserviço responsável executa a operação de forma autônoma via GitLab API e AWS SDK, audita todas as ações e notifica o solicitante com o resultado.

A arquitetura é baseada em microsserviços independentes — cada domínio funcional (GitLab, ECR, ArgoCD, Acesso, Auditoria) é um serviço separado com sua própria API, banco de dados e ciclo de deploy, comunicando-se via mensageria assíncrona (SQS) e API REST.

## Glossário

- **Portal**: Frontend web React que expõe formulários self-service para os usuários da DPSP.
- **API Gateway**: AWS API Gateway que roteia requisições do Portal para os microsserviços backend.
- **GitLab_Service**: Microsserviço responsável por criar subgrupos, repositórios, branches, compliance e pipelines via GitLab REST API v4.
- **ECR_Service**: Microsserviço responsável por criar e configurar repositórios ECR na conta Shared AWS (990365368476) via AWS SDK.
- **ArgoCD_Service**: Microsserviço responsável por abrir Merge Requests no repositório `argocd-global-manifests` com a estrutura Kubernetes.
- **Access_Service**: Microsserviço responsável por gerenciar permissões de usuários em repositórios e grupos GitLab.
- **Approval_Service**: Microsserviço responsável por enviar Adaptive Cards ao Microsoft Teams e gerenciar o ciclo de vida das aprovações.
- **Audit_Service**: Microsserviço responsável por registrar de forma imutável todas as operações executadas pela plataforma.
- **Notification_Service**: Microsserviço responsável por enviar notificações de status ao solicitante via Teams.
- **Orchestrator**: Microsserviço responsável por coordenar o fluxo completo de uma operação composta (ex: criar-projeto = GitLab + ECR + ArgoCD), consumindo eventos SQS e chamando os demais serviços em sequência.
- **Request**: Solicitação criada pelo usuário no Portal, com status `pending_approval`, `approved`, `executing`, `completed` ou `failed`.
- **Approval_Card**: Adaptive Card enviada ao canal Teams de Arquitetura + DevOps com botões Aprovar/Rejeitar.
- **Requester**: Usuário autenticado do Portal que submete uma solicitação.
- **Approver**: Membro do time de Arquitetura de Tecnologia ou DevOps que aprova ou rejeita via Teams.
- **GitLab_Token**: Token de serviço GitLab com escopo `api` armazenado no AWS Secrets Manager.
- **Teams_Webhook**: Webhook do canal Teams de aprovações armazenado no AWS Secrets Manager.
- **Audit_Table**: Tabela DynamoDB do Audit_Service com registro imutável de todas as operações.
- **Request_Table**: Tabela DynamoDB que armazena o estado de cada Request com seu ciclo de vida completo.
- **SQS_Queue**: Fila Amazon SQS usada para comunicação assíncrona entre o Orchestrator e os microsserviços de execução.
- **Shared_Account**: Conta AWS `990365368476` onde todos os repositórios ECR são criados.
- **Subgrupo**: Grupo GitLab filho de `grupo-dpsp` representando um produto (ex: `grupo-dpsp/farmacia-digital`).
- **Compliance_Framework**: Políticas GitLab aplicadas em repositórios: Code Review, Quality Gates e Política de Segurança de TI.
- **Branch_Protection**: Política padrão DPSP — branches `main`, `release` e `develop` criadas e `main` protegida contra push direto.
- **ECR_Lifecycle**: Política de retenção ECR com regras para tags `develop`, `release`, `checkout`, `main`/`master`, retendo as últimas 5 imagens por tag.
- **pipeline-cicd-base**: Repositório `grupo-dpsp/devops/pipeline-cicd-base` referenciado via `include` em todos os `.gitlab-ci.yml`.
- **ArgoCD_Manifests**: Repositório `grupo-dpsp/arquitetura-artefatos/argocd-global-manifests`.

---

## Requisitos

### Requisito 1: Portal Self-Service Web

**User Story:** Como membro da equipe de tecnologia da DPSP, eu quero acessar um portal web para submeter solicitações DevOps através de formulários visuais, para que eu possa criar projetos, repositórios e gerenciar acessos sem precisar abrir chamado ou conhecer comandos de CLI.

#### Critérios de Aceitação

1. THE Portal SHALL ser uma aplicação React servida via AWS CloudFront + S3, acessível via URL interna da DPSP com autenticação SSO corporativo (Azure AD / Microsoft Entra ID).
2. THE Portal SHALL exibir um dashboard com: solicitações em aberto do Requester, histórico das últimas 30 solicitações e status de cada uma (aguardando aprovação, aprovada, em execução, concluída, rejeitada).
3. THE Portal SHALL disponibilizar os seguintes formulários de solicitação: "Criar Projeto", "Criar Repositório", "Liberar Acesso", "Revogar Acesso", "Alterar Expiração" e "Diagnosticar Pipeline".
4. WHEN o Requester preenche e submete um formulário, THE Portal SHALL exibir um preview de todas as ações que serão executadas (ex: "Será criado o subgrupo X, repositórios Y e Z, ECR W, MR no ArgoCD V") antes da confirmação final.
5. WHEN o Requester confirma a solicitação, THE Portal SHALL enviar a requisição ao API Gateway e exibir confirmação com número de protocolo e estimativa de prazo de aprovação.
6. THE Portal SHALL validar os campos do formulário em tempo real no frontend antes do envio: nomenclatura obrigatória (`dpsp-{projeto}-{tipo}`), datas no formato correto, namespaces existentes.
7. THE Portal SHALL exibir a lista de subgrupos disponíveis em `grupo-dpsp` em dropdowns dinâmicos carregados via GitLab_Service.
8. THE Portal SHALL ser responsivo e acessível via navegador desktop (Chrome, Edge, Firefox — versões atuais).
9. IF a sessão do Requester expirar durante o preenchimento, THE Portal SHALL salvar o rascunho localmente e restaurar ao relogin.

---

### Requisito 2: Serviço de Aprovação (Approval_Service)

**User Story:** Como membro do time de Arquitetura de Tecnologia ou DevOps da DPSP, eu quero receber uma notificação no Microsoft Teams com todos os detalhes da solicitação e poder aprovar ou rejeitar com um clique, para que o processo de aprovação seja rápido e rastreável.

#### Critérios de Aceitação

1. WHEN uma Request é submetida pelo Portal, THE Approval_Service SHALL enviar um Approval_Card ao canal Teams de aprovações (Arquitetura + DevOps) via Teams Incoming Webhook, contendo: número de protocolo, tipo de operação, todos os parâmetros, identidade do Requester, timestamp e lista detalhada de ações que serão executadas.
2. THE Approval_Card SHALL conter dois botões interativos: "✅ Aprovar" e "❌ Rejeitar", implementados como Actions do Adaptive Card v1.4.
3. WHEN um Approver clica em "✅ Aprovar", THE Approval_Service SHALL atualizar o status da Request para `approved` na Request_Table, registrar a identidade do Approver e acionar o Orchestrator via SQS.
4. WHEN um Approver clica em "❌ Rejeitar", THE Approval_Service SHALL atualizar o status para `rejected`, registrar a identidade e motivo do Approver e acionar o Notification_Service para informar o Requester via Teams.
5. THE Approval_Service SHALL expirar Requests com status `pending_approval` após 24 horas sem resposta, atualizando o status para `expired` e notificando o Requester.
6. THE Approval_Service SHALL processar cada Approval_Card de forma idempotente, ignorando cliques duplicados no mesmo card após a primeira resposta.
7. THE Approval_Service SHALL atualizar o Approval_Card original no Teams após aprovação ou rejeição, substituindo os botões pelo resultado e identidade do Approver.
8. FOR ALL eventos de aprovação, THE Approval_Service SHALL publicar evento no Audit_Service via SQS contendo: request_id, decisão, identidade do Approver e timestamp.

---

### Requisito 3: Orquestrador de Operações Compostas (Orchestrator)

**User Story:** Como plataforma, eu quero que operações compostas (que envolvem múltiplos serviços) sejam coordenadas de forma confiável e resiliente, para que uma falha em uma etapa não deixe recursos em estado inconsistente.

#### Critérios de Aceitação

1. WHEN o Orchestrator recebe um evento `approved` via SQS, THE Orchestrator SHALL executar as etapas da operação na ordem definida, chamando cada microsserviço via HTTP (API interna).
2. THE Orchestrator SHALL suportar as seguintes operações compostas com suas sequências: `criar-projeto` (GitLab_Service → ECR_Service → ArgoCD_Service), `criar-repo` (GitLab_Service → ECR_Service) e todas as demais operações simples (Access_Service, Pipeline_Service).
3. WHEN uma etapa falha, THE Orchestrator SHALL registrar o erro, atualizar o status da Request para `partial_failure` na Request_Table, notificar o Requester com quais etapas foram concluídas e quais falharam, e NÃO tentar reverter etapas já concluídas automaticamente.
4. THE Orchestrator SHALL atualizar o status da Request para `executing` ao iniciar a execução e para `completed` após todas as etapas concluídas com sucesso.
5. THE Orchestrator SHALL publicar evento de progresso para o Notification_Service após cada etapa concluída, para que o Requester acompanhe em tempo real no Portal.
6. FOR ALL operações orquestradas, THE Orchestrator SHALL publicar evento no Audit_Service via SQS com: request_id, etapa, resultado e timestamp.
7. THE Orchestrator SHALL ter timeout configurado por tipo de operação: `criar-projeto` (10 min), `criar-repo` (5 min), operações simples (2 min).

---

### Requisito 4: Serviço GitLab (GitLab_Service)

**User Story:** Como plataforma, eu quero que todas as operações no GitLab sejam executadas por um serviço dedicado com autenticação centralizada e tratamento de erros padronizado, para que qualquer microsserviço possa orquestrar operações GitLab sem lidar com detalhes de autenticação e retry.

#### Critérios de Aceitação

1. THE GitLab_Service SHALL expor endpoints REST internos para: `POST /subgroups` (criar subgrupo), `POST /repositories` (criar repositório), `POST /repositories/{id}/branches` (criar branches), `POST /repositories/{id}/compliance` (aplicar Compliance_Framework), `POST /repositories/{id}/pipeline` (criar `.gitlab-ci.yml`), `POST /members` (adicionar membro) e `DELETE /members` (remover membro).
2. WHEN criando um subgrupo, THE GitLab_Service SHALL: criar em `grupo-dpsp/{nome}` com visibilidade `private`, configurar as variáveis de CI/CD (`AWS_ACCOUNT_ID`, `AWS_REGION=sa-east-1`, `GITLAB_ROLE_ARN`, `GITOPS_REPO`, `GLAB_CI_TOKEN`) e adicionar o Requester como `maintainer`.
3. WHEN criando um repositório, THE GitLab_Service SHALL: criar com visibilidade `private` e README, aplicar Branch_Protection (criar branches `main`, `release`, `develop` e proteger `main`), aplicar Compliance_Framework (Code Review, Quality Gates, Política de Segurança de TI com `Project name` e `Project path` corretos) e criar `.gitlab-ci.yml` na branch `develop` com `PROJ_NAME`, `IMAGE_NAME`, `NAMESPACE` e include do `pipeline-cicd-base`.
4. THE GitLab_Service SHALL validar nomenclatura antes de criar: subgrupos devem seguir `{nome}` (minúsculas, hífens), repositórios devem seguir `dpsp-{projeto}-{tipo}`.
5. THE GitLab_Service SHALL recuperar o GitLab_Token exclusivamente do AWS Secrets Manager e cachear em memória por no máximo 5 minutos.
6. IF a GitLab API retornar erro de rate limiting (HTTP 429), THEN THE GitLab_Service SHALL aplicar exponential backoff com até 3 tentativas antes de retornar erro ao Orchestrator.
7. IF o subgrupo ou repositório já existir, THEN THE GitLab_Service SHALL retornar HTTP 409 (Conflict) ao caller sem executar nenhuma modificação.
8. THE GitLab_Service SHALL publicar evento no Audit_Service via SQS após cada operação bem-sucedida ou com falha.

---

### Requisito 5: Serviço ECR (ECR_Service)

**User Story:** Como plataforma, eu quero que a criação de repositórios ECR na conta Shared seja executada por um serviço dedicado com as configurações padronizadas DPSP, para que todo novo repositório nasça com a policy de acesso e lifecycle corretos automaticamente.

#### Critérios de Aceitação

1. THE ECR_Service SHALL expor o endpoint `POST /repositories` para criação de repositórios ECR na conta Shared (990365368476) na região `sa-east-1`.
2. WHEN criando um repositório ECR, THE ECR_Service SHALL: criar o repositório com `scanOnPush=false`, aplicar a policy de acesso padrão (`o-iqet6ikvi5`) e aplicar o ECR_Lifecycle padrão com regras para `develop`, `release`, `checkout` e `main`/`master` retendo as últimas 5 imagens cada.
3. WHEN o repositório é criado, THE ECR_Service SHALL aplicar as tags obrigatórias: `app-name` (nome do repositório), `owner` (squad), `product` (nome do projeto) e `env` (`prod`).
4. THE ECR_Service SHALL assumir uma IAM Role na conta Shared via STS AssumeRole para criar os recursos, nunca usando credenciais estáticas.
5. IF o repositório ECR já existir, THEN THE ECR_Service SHALL retornar HTTP 409 ao caller sem modificar o repositório existente.
6. THE ECR_Service SHALL suportar criação de múltiplos repositórios em uma única chamada (batch), recebendo uma lista de nomes e processando cada um em sequência com relatório de sucesso/falha por item.
7. THE ECR_Service SHALL publicar evento no Audit_Service via SQS após cada operação.

---

### Requisito 6: Serviço ArgoCD (ArgoCD_Service)

**User Story:** Como plataforma, eu quero que a criação da estrutura de manifests Kubernetes no ArgoCD seja automatizada e aberta como MR para revisão, para que todo novo projeto já tenha seu pipeline GitOps configurado corretamente sem intervenção manual.

#### Critérios de Aceitação

1. THE ArgoCD_Service SHALL expor o endpoint `POST /manifests` para criar a estrutura de diretórios e abrir um Merge Request no repositório `argocd-global-manifests`.
2. WHEN criando manifests para um projeto, THE ArgoCD_Service SHALL: criar uma branch `feature/add-{nome-do-projeto}-manifests` a partir de `develop` (nunca de `main`), criar os arquivos `{projeto}/base/deployment.yaml`, `{projeto}/base/service.yaml`, `{projeto}/overlays/dev/kustomization.yaml`, `{projeto}/overlays/qa/kustomization.yaml` e `{projeto}/overlays/prd/kustomization.yaml` com templates padrão DPSP e abrir um MR de `feature/add-{projeto}-manifests` para `develop`.
3. THE ArgoCD_Service SHALL preencher os templates de manifests com os dados do projeto: namespace Kubernetes (`dpsp-{nome}`), nome do projeto, nome da imagem ECR e conta Shared.
4. THE ArgoCD_Service SHALL adicionar o Requester como reviewer do MR criado automaticamente.
5. WHEN o MR é criado com sucesso, THE ArgoCD_Service SHALL retornar a URL do MR ao Orchestrator para inclusão na notificação final ao Requester.
6. IF já existir uma branch ou diretório com o mesmo nome no repositório, THEN THE ArgoCD_Service SHALL retornar HTTP 409 ao caller.
7. THE ArgoCD_Service SHALL publicar evento no Audit_Service via SQS após cada operação.

---

### Requisito 7: Serviço de Acesso (Access_Service)

**User Story:** Como líder técnico da DPSP, eu quero gerenciar acessos ao GitLab via portal self-service com aprovação obrigatória, para que o processo ocorra de forma rastreável e controlada.

#### Critérios de Aceitação

1. THE Access_Service SHALL expor endpoints para: `POST /access` (liberar acesso), `DELETE /access` (revogar acesso) e `PATCH /access/expiration` (alterar expiração).
2. WHEN liberando acesso, THE Access_Service SHALL verificar se o usuário GitLab existe, conceder acesso via GitLab Members API com o nível e expiração informados e notificar o usuário beneficiado via Teams.
3. WHEN revogando acesso, THE Access_Service SHALL verificar dependências críticas ativas (pipelines em execução, tokens pessoais, chaves SSH), incluir as dependências encontradas na resposta para o Orchestrator informar o Approver, e somente após aprovação explícita executar a remoção.
4. THE Access_Service SHALL suportar os níveis de acesso `developer` e `maintainer` para operações iniciadas pelo Portal (guest, reporter e owner são restritos a operação direta por admins).
5. WHEN alterando expiração, THE Access_Service SHALL verificar que o Requester é membro do `platform-team` (validado via config no S3) e que a nova data é futura antes de executar.
6. IF o usuário não existir no GitLab, THEN THE Access_Service SHALL retornar HTTP 404 ao Orchestrator sem executar modificação.
7. THE Access_Service SHALL publicar evento no Audit_Service via SQS após cada operação.

---

### Requisito 8: Serviço de Diagnóstico de Pipeline (Pipeline_Service)

**User Story:** Como engenheiro de software da DPSP, eu quero diagnosticar falhas em pipelines diretamente pelo portal sem precisar navegar pelos logs do GitLab, para que eu identifique a causa raiz rapidamente.

#### Critérios de Aceitação

1. THE Pipeline_Service SHALL expor o endpoint `GET /pipelines/diagnose` que não requer aprovação (operação de leitura).
2. WHEN acionado, THE Pipeline_Service SHALL buscar o pipeline com status `failed` mais recente no repositório informado, ou o pipeline pelo ID específico quando fornecido.
3. THE Pipeline_Service SHALL recuperar os logs dos jobs com falha via GitLab Job Trace API, limitando às últimas 200 linhas por job.
4. THE Pipeline_Service SHALL classificar o tipo de falha em: `build-error`, `test-failure`, `deploy-error`, `auth-error` ou `timeout`, priorizando stack traces, mensagens `ERROR`/`FATAL`/`Exception` e exit codes diferentes de zero.
5. THE Pipeline_Service SHALL retornar ao Portal: ID e URL do pipeline, repositório, branch, jobs com falha, categoria da falha, trecho dos logs (máximo 50 linhas por job) e sugestões de resolução por categoria.
6. WHERE a categoria é `auth-error`, THE Pipeline_Service SHALL incluir instruções específicas para verificar `AWS_ACCOUNT_ID`, `GITLAB_ROLE_ARN` e `GLAB_CI_TOKEN` no grupo.
7. IF não houver pipelines com falha nos últimos 7 dias, THE Pipeline_Service SHALL retornar HTTP 404 com mensagem descritiva.

---

### Requisito 9: Serviço de Auditoria (Audit_Service)

**User Story:** Como administrador de segurança da DPSP, eu quero que todas as ações da plataforma sejam registradas de forma centralizada e imutável, para auditoria, investigação de incidentes e conformidade.

#### Critérios de Aceitação

1. THE Audit_Service SHALL expor o endpoint `POST /events` para receber eventos de auditoria dos demais microsserviços via SQS (consumo assíncrono) e via HTTP direto.
2. THE Audit_Service SHALL persistir cada evento na Audit_Table (DynamoDB) com os campos: `event_id` (UUID v4, partition key), `timestamp` (sort key, ISO 8601), `request_id`, `service` (origem), `operation`, `requester_id`, `requester_name`, `target`, `parameters` (JSON), `approver_id` (quando aplicável), `result` (`success` ou `failure`) e `error_message`.
3. THE Audit_Table SHALL ter TTL configurado para 365 dias.
4. THE Audit_Service SHALL expor o endpoint `GET /events` com filtros por `request_id`, `requester_id` e `target`, acessível apenas para membros do `platform-team`.
5. THE Portal SHALL exibir o histórico de auditoria consultado via Audit_Service na seção "Histórico" do dashboard, paginado em 20 registros por página.
6. THE Audit_Service SHALL garantir que eventos de auditoria sejam gravados mesmo quando a operação principal falha.

---

### Requisito 10: Serviço de Notificação (Notification_Service)

**User Story:** Como solicitante, eu quero receber notificações em tempo real no Microsoft Teams sobre o andamento da minha solicitação, para que eu saiba quando foi aprovada, quando está em execução e quando foi concluída.

#### Critérios de Aceitação

1. THE Notification_Service SHALL consumir eventos da fila SQS e enviar notificações ao Requester via Teams Incoming Webhook para os seguintes eventos: solicitação recebida e aguardando aprovação, solicitação aprovada e em execução, etapa concluída com sucesso, etapa com falha e solicitação finalizada (com checklist completo de itens criados e URLs).
2. WHEN a solicitação `criar-projeto` é concluída, THE Notification_Service SHALL enviar ao Requester um Adaptive Card com: URL do subgrupo GitLab, lista de repositórios com URLs de clone HTTPS e SSH, lista de repositórios ECR criados na conta Shared e URL do MR aberto no ArgoCD.
3. WHEN uma etapa falha, THE Notification_Service SHALL enviar ao Requester a descrição do erro, quais etapas foram concluídas antes da falha e orientações para contato com o time DevOps.
4. THE Notification_Service SHALL respeitar rate limits do Teams Webhook, implementando throttling de no máximo 4 mensagens por segundo por canal.
5. IF o webhook do Teams estiver indisponível, THE Notification_Service SHALL registrar o erro no CloudWatch e realizar até 3 tentativas com backoff exponencial antes de registrar falha.

---

### Requisito 11: Infraestrutura dos Microsserviços

**User Story:** Como engenheiro DevOps da DPSP, eu quero que cada microsserviço seja independente, com seu próprio ciclo de deploy e infraestrutura isolada, para que a plataforma seja resiliente e cada serviço possa evoluir sem impactar os demais.

#### Critérios de Aceitação

1. EACH microsserviço SHALL ser implantado como uma AWS Lambda independente em Python 3.12 com sua própria IAM Role de mínimo privilégio, CloudWatch Log Group e configuração de alarmes.
2. THE API Gateway SHALL rotear as requisições do Portal para os microsserviços com autenticação via JWT (token do SSO corporativo), validando o token antes de encaminhar ao Lambda.
3. EACH microsserviço SHALL recuperar seus segredos (tokens, webhooks) exclusivamente do AWS Secrets Manager, nunca de variáveis de ambiente em texto plano.
4. THE comunicação assíncrona entre microsserviços SHALL usar filas SQS com Dead Letter Queue configurada para mensagens que falharam após 3 tentativas.
5. EACH microsserviço SHALL emitir métricas customizadas no CloudWatch: total de requisições, erros, latência e (para Approval_Service) aprovações pendentes.
6. EACH microsserviço SHALL ter seu próprio repositório GitLab dentro de `grupo-dpsp/devops/dpsp-devops-portal/`, seguindo o padrão de nomenclatura DPSP.
7. THE Portal (frontend) SHALL ser hospedado em S3 com distribuição CloudFront, HTTPS obrigatório e cache configurado para assets estáticos.
8. EACH Lambda SHALL ter timeout e memória configurados por microsserviço: GitLab_Service (5 min / 256 MB), ECR_Service (3 min / 128 MB), ArgoCD_Service (3 min / 128 MB), Access_Service (2 min / 128 MB), Orchestrator (15 min / 256 MB), Approval_Service (1 min / 128 MB), Audit_Service (1 min / 128 MB), Notification_Service (1 min / 128 MB), Pipeline_Service (3 min / 256 MB).

---

### Requisito 12: Configuração Centralizada

**User Story:** Como administrador de plataforma da DPSP, eu quero gerenciar as configurações da plataforma (namespaces, membros autorizados, templates) sem modificar código, para que o sistema seja ajustável conforme os times evoluem.

#### Critérios de Aceitação

1. THE plataforma SHALL ler a configuração operacional de um arquivo JSON no S3 (`dpsp-devops-portal-config/config.json`) contendo: lista de subgrupos disponíveis em `grupo-dpsp`, lista de membros do `platform-team`, canal Teams de aprovações, variáveis de CI/CD padrão por subgrupo e política ECR_Lifecycle padrão.
2. EACH microsserviço SHALL cachear a configuração em memória por no máximo 5 minutos, recarregando do S3 na próxima invocação após expiração.
3. IF o arquivo de configuração não for encontrado no S3, THEN EACH microsserviço SHALL operar com valores padrão definidos em código e registrar aviso no CloudWatch Logs.
4. THE plataforma SHALL impedir que um Requester crie repositórios em subgrupos que não pertencem ao seu time, conforme mapeamento `team → namespaces` no arquivo de configuração.
