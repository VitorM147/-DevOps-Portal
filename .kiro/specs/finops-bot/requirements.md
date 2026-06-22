# Requirements Document

## Introduction

O FinOps Bot é um sistema automatizado de monitoramento e detecção de anomalias de custo AWS para o Grupo DPSP. A organização opera 39+ contas AWS segmentadas por domínio de negócio (Digital B2C, Digital Canais, PreVendas, Backoffice, TiSaude, entre outros) com ambientes DEV, QA e PRD separados. O Bot coleta dados diariamente via AWS Cost Explorer a partir da conta Payer centralizada, detecta desvios estatísticos em relação a baselines históricos, envia alertas contextualizados no Slack por nível de severidade e gera relatórios semanais consolidados com recomendações de otimização.

## Glossário

- **Bot**: O sistema FinOps Bot como um todo.
- **Collector**: Componente responsável por coletar dados de custo via AWS Cost Explorer API.
- **Anomaly_Detector**: Componente responsável por identificar desvios estatísticos nos custos.
- **Alert_Dispatcher**: Componente responsável por formatar e enviar alertas ao Slack.
- **Report_Generator**: Componente responsável por consolidar e publicar o relatório semanal.
- **History_Store**: Armazenamento persistente de histórico de custos (DynamoDB + S3).
- **Payer_Account**: Conta AWS mestre da organização (ID: 066375624226 - DPSP-Payer Account) com acesso cross-account ao Cost Explorer.
- **Threshold**: Percentual de variação de custo configurado por conta ou serviço que determina o nível de alerta.
- **Baseline**: Média histórica de custo calculada sobre uma janela temporal configurável, usada como referência para detecção de anomalias.
- **Moving_Average**: Média móvel de custos calculada sobre os últimos N dias (7 ou 30), utilizada no algoritmo de detecção.
- **Slack_Webhook**: URL de integração com o Slack armazenada no AWS Secrets Manager, usada para envio de notificações.
- **Scheduler**: AWS EventBridge Scheduler que dispara a execução do Bot em horários predefinidos.
- **Lambda**: Função AWS Lambda Python 3.12 que implementa a lógica do Bot.

---

## Requisitos

### Requisito 1: Coleta Diária de Dados de Custo

**User Story:** Como analista FinOps, eu quero que o Bot colete automaticamente os dados de custo de todas as contas AWS diariamente, para que eu tenha visibilidade centralizada e atualizada dos gastos da organização.

#### Critérios de Aceitação

1. THE Scheduler SHALL disparar a execução do Collector diariamente às 08h00 (horário de Brasília).
2. WHEN a execução diária é iniciada, THE Collector SHALL autenticar na Payer_Account usando uma IAM Role com permissão `ce:GetCostAndUsage` via AssumeRole cross-account.
3. WHEN a autenticação é realizada com sucesso, THE Collector SHALL coletar os custos de todas as contas membros da organização para o dia anterior com granularidade diária.
4. WHEN coletando os dados, THE Collector SHALL agregar os custos por: conta AWS, serviço AWS, e tags de recurso (`environment`, `team`, `application`).
5. THE Collector SHALL recuperar no mínimo 90 dias de histórico de custos durante a inicialização do sistema para estabelecer o Baseline inicial.
6. WHEN a coleta é concluída com sucesso, THE Collector SHALL persistir os dados no History_Store com timestamp de coleta, ID da conta, nome do serviço, valor em USD e tags associadas.
7. IF a API do Cost Explorer retornar um erro de throttling (código HTTP 429), THEN THE Collector SHALL aplicar exponential backoff com até 3 tentativas antes de registrar falha.
8. IF a coleta de dados falhar após 3 tentativas, THEN THE Collector SHALL registrar o erro no CloudWatch Logs e emitir uma métrica de falha sem interromper o processamento das demais contas.

---

### Requisito 2: Detecção de Anomalias de Custo

**User Story:** Como analista FinOps, eu quero que o Bot identifique automaticamente variações anormais de custo por conta e serviço, para que eu possa agir proativamente antes que os gastos fujam do controle.

#### Critérios de Aceitação

1. WHEN os dados do dia são coletados, THE Anomaly_Detector SHALL calcular a Moving_Average de 7 dias e de 30 dias para cada combinação de conta e serviço.
2. WHEN o custo do dia atual excede a Moving_Average de 7 dias por uma porcentagem superior ao Threshold configurado para aquela conta ou serviço, THE Anomaly_Detector SHALL classificar o evento como anomalia.
3. THE Anomaly_Detector SHALL suportar Thresholds configuráveis por conta, por serviço e por combinação conta+serviço, com valor padrão global de 20% para nível Warning.
4. WHEN uma anomalia é detectada, THE Anomaly_Detector SHALL classificar a severidade conforme as regras: variação entre 20% e 49% como Warning, variação entre 50% e 99% como Critical, e variação igual ou superior a 100% como Emergency.
5. WHERE a configuração de sazonalidade está habilitada para uma conta, THE Anomaly_Detector SHALL aplicar um fator de ajuste sazonal ao Baseline para períodos conhecidos de alto volume (ex: Black Friday, último dia útil do mês).
6. WHERE um padrão de custo é marcado como exceção (ex: renovação de Reserved Instances), THE Anomaly_Detector SHALL suprimir o alerta para aquele evento e registrar a supressão no CloudWatch Logs.
7. IF o History_Store contiver menos de 7 dias de histórico para uma combinação conta+serviço, THEN THE Anomaly_Detector SHALL omitir a detecção para essa combinação e registrar aviso no CloudWatch Logs.
8. FOR ALL combinações conta+serviço detectadas como anomalia, THE Anomaly_Detector SHALL produzir um registro de anomalia contendo: ID da conta, nome da conta, nome do serviço, custo atual (USD), Moving_Average de referência (USD), variação percentual, nível de severidade e timestamp.

---

### Requisito 3: Envio de Alertas no Slack

**User Story:** Como engenheiro de plataforma, eu quero receber alertas no Slack com contexto suficiente para agir imediatamente, para que o time possa investigar e mitigar anomalias de custo sem precisar acessar o console AWS manualmente.

#### Critérios de Aceitação

1. WHEN uma ou mais anomalias são detectadas, THE Alert_Dispatcher SHALL enviar uma mensagem ao canal Slack configurado via Slack_Webhook recuperado do AWS Secrets Manager.
2. WHEN o Alert_Dispatcher formata a mensagem, THE Alert_Dispatcher SHALL usar o formato de blocos do Slack (Block Kit) com indicador visual de cor: amarelo para Warning, vermelho para Critical, e vermelho escuro para Emergency.
3. THE Alert_Dispatcher SHALL incluir em cada alerta: emoji de severidade (🟡 Warning, 🔴 Critical, 🚨 Emergency), nome e ID da conta afetada, nome do serviço AWS, custo atual em USD, variação percentual em relação à Moving_Average, valor da Moving_Average de referência e data do evento.
4. THE Alert_Dispatcher SHALL incluir em cada alerta uma URL direta ao AWS Cost Explorer pré-filtrada pela conta e serviço afetados, com intervalo de data dos últimos 30 dias.
5. WHERE o serviço afetado possui causa provável identificável (ex: EC2 com aumento de instâncias, S3 com aumento de transferência), THE Alert_Dispatcher SHALL incluir uma sugestão de possível causa na mensagem.
6. IF o Slack_Webhook não estiver disponível no Secrets Manager, THEN THE Alert_Dispatcher SHALL registrar erro crítico no CloudWatch Logs e emitir métrica de falha de notificação.
7. IF o envio ao Slack retornar código HTTP diferente de 200, THEN THE Alert_Dispatcher SHALL realizar até 2 novas tentativas com intervalo de 5 segundos antes de registrar falha no CloudWatch Logs.
8. WHEN não há anomalias detectadas em uma execução diária, THE Alert_Dispatcher SHALL omitir o envio de mensagem ao Slack para aquela execução.

---

### Requisito 4: Relatório Semanal Consolidado

**User Story:** Como gerente de TI, eu quero receber um relatório semanal com visão consolidada dos gastos e tendências, para que eu possa acompanhar a evolução dos custos e tomar decisões de otimização embasadas em dados.

#### Critérios de Aceitação

1. THE Scheduler SHALL disparar a execução do Report_Generator toda segunda-feira às 09h00 (horário de Brasília).
2. WHEN a execução semanal é iniciada, THE Report_Generator SHALL consolidar os dados de custo da semana anterior (segunda a domingo) a partir do History_Store.
3. THE Report_Generator SHALL incluir no relatório as 10 contas com maior gasto total na semana, ordenadas de forma decrescente por valor em USD.
4. THE Report_Generator SHALL incluir no relatório os 5 serviços AWS com maior crescimento percentual na semana atual em comparação à semana anterior.
5. THE Report_Generator SHALL incluir no relatório uma comparação de custo total entre a semana atual e a semana anterior com variação percentual e valor absoluto em USD.
6. WHERE o Collector identificou recursos elegíveis a Savings Plans ou Reserved Instances com taxa de utilização inferior a 80%, THE Report_Generator SHALL incluir uma seção de recomendações de otimização listando os recursos e economia estimada em USD.
7. WHEN o relatório é gerado, THE Report_Generator SHALL publicar o relatório completo em formato JSON no S3 Reports com prefixo `reports/weekly/YYYY/MM/DD/`.
8. WHEN o relatório é publicado no S3, THE Report_Generator SHALL enviar um resumo do relatório ao canal Slack configurado usando o mesmo formato de blocos do Alert_Dispatcher.
9. IF o History_Store não contiver dados suficientes para a semana anterior (menos de 5 dias com dados), THEN THE Report_Generator SHALL registrar aviso no CloudWatch Logs e enviar alerta ao Slack indicando dados insuficientes para o relatório.

---

### Requisito 5: Persistência e Histórico de Dados

**User Story:** Como analista FinOps, eu quero que os dados históricos de custo sejam armazenados de forma durável e acessível, para que análises retroativas e o cálculo de baselines sejam sempre possíveis.

#### Critérios de Aceitação

1. THE History_Store SHALL armazenar registros de custo diário no DynamoDB com chave composta por `account_id#service_name` (partition key) e `date` (sort key).
2. THE History_Store SHALL armazenar relatórios semanais completos em formato JSON no S3 com versionamento habilitado e retenção de 12 meses.
3. WHEN um registro de custo é gravado no DynamoDB, THE History_Store SHALL incluir os campos: `account_id`, `account_name`, `service_name`, `date`, `cost_usd`, `currency`, `tags` e `collected_at`.
4. THE History_Store SHALL manter registros no DynamoDB com TTL configurado para 365 dias após a data de coleta.
5. IF um registro para a mesma combinação `account_id+service_name+date` já existir no DynamoDB, THEN THE History_Store SHALL sobrescrever o registro existente com os novos valores e atualizar o campo `collected_at`.

---

### Requisito 6: Infraestrutura e Operação

**User Story:** Como engenheiro DevOps, eu quero que o Bot seja executado em infraestrutura gerenciada com segredos protegidos e logs centralizados, para que a operação seja segura, auditável e de baixa manutenção.

#### Critérios de Aceitação

1. THE Lambda SHALL ser executada no runtime Python 3.12 com timeout configurado para 15 minutos e memória mínima de 512 MB.
2. THE Lambda SHALL assumir uma IAM Role com permissões mínimas: `ce:GetCostAndUsage`, `ce:GetCostForecast`, `secretsmanager:GetSecretValue`, `dynamodb:PutItem`, `dynamodb:GetItem`, `dynamodb:Query`, `s3:PutObject` e `s3:GetObject`.
3. THE Lambda SHALL recuperar a URL do Slack_Webhook exclusivamente do AWS Secrets Manager, nunca de variáveis de ambiente ou código-fonte.
4. THE Lambda SHALL publicar todos os logs no CloudWatch Logs com retenção configurada para 30 dias.
5. THE Lambda SHALL emitir métricas customizadas no CloudWatch para: número de anomalias detectadas por execução, número de alertas enviados, erros de coleta e latência de execução.
6. IF o tempo de execução da Lambda exceder 12 minutos, THEN THE Lambda SHALL registrar aviso no CloudWatch Logs e concluir o processamento das contas já iniciadas antes de encerrar.
7. WHERE o ambiente é de produção (`environment=PRD`), THE Scheduler SHALL garantir que a execução diária ocorra após as 07h30 para assegurar que os dados do dia anterior estejam disponíveis no Cost Explorer.

---

### Requisito 7: Configuração de Thresholds e Exceções

**User Story:** Como analista FinOps, eu quero poder ajustar os thresholds de alerta e cadastrar exceções sem modificar código, para que o sistema possa ser afinado continuamente com base no feedback operacional.

#### Critérios de Aceitação

1. THE Bot SHALL ler a configuração de Thresholds a partir de um arquivo JSON armazenado no S3, com estrutura que permita definir valores globais, por conta e por serviço.
2. WHEN a configuração é carregada na inicialização da Lambda, THE Bot SHALL validar o schema do arquivo de configuração e registrar erro no CloudWatch Logs se a estrutura for inválida, usando os valores padrão como fallback.
3. THE Bot SHALL suportar uma lista de exceções configurável no mesmo arquivo JSON, onde cada exceção identifica uma combinação de `account_id`, `service_name` e `reason` que deve ter alertas suprimidos.
4. WHEN o arquivo de configuração é atualizado no S3, THE Bot SHALL carregar a nova configuração na próxima execução sem necessidade de redeploy da Lambda.
5. IF o arquivo de configuração não for encontrado no S3, THEN THE Bot SHALL utilizar os valores padrão (Threshold global de 20%, sem exceções) e registrar aviso no CloudWatch Logs.
