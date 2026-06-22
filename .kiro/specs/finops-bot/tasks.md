# Plano de Implementação: FinOps Bot

## Visão Geral

Implementação incremental do FinOps Bot em Python 3.12 como função AWS Lambda. O plano segue a ordem natural do pipeline de execução: estrutura base → coleta → persistência → detecção → alertas → relatório → infraestrutura Terraform. Cada tarefa entrega código funcional que se integra ao anterior, evitando código órfão.

## Tarefas

- [x] 1. Estrutura do projeto e configurações base
  - Criar estrutura de diretórios `finops_bot/` com `__init__.py` em cada pacote
  - Criar `finops_bot/requirements.txt` com dependências pinadas: `boto3==1.35.*`, `hypothesis>=6.112.0`, `pytest>=8.0.0`, `pytest-cov>=5.0.0`, `moto[dynamodb,s3,secretsmanager,ce]>=5.0.0`
  - Criar `finops_bot/pytest.ini` com configurações de cobertura mínima (85% global)
  - Criar `finops_bot/tests/__init__.py`, `finops_bot/tests/unit/__init__.py`, `finops_bot/tests/integration/__init__.py`, `finops_bot/tests/smoke/__init__.py`
  - Criar `finops_bot/tests/conftest.py` com fixtures compartilhadas: `cost_record_strategy` e `threshold_config_strategy` (estratégias Hypothesis do design)
  - _Requisitos: 6.1_

- [x] 2. Data models e tipos centrais
  - Criar `finops_bot/models.py` com os dataclasses: `CostRecord`, `AnomalyRecord`, `WeeklyReport`, `AccountSummary`, `ServiceSummary`, `OptimizationRecommendation`, `ThresholdConfig`, `ExceptionRule`, `AlertResult`
  - Garantir que `CostRecord.cost_usd` e campos monetários usem `Decimal` (não `float`)
  - Implementar `__post_init__` de validação básica de formato em `CostRecord` (date `YYYY-MM-DD`, account_id 12 dígitos)
  - _Requisitos: 1.6, 2.8, 5.1, 5.3_

- [x] 3. ConfigLoader — carregamento e validação de thresholds
  - Criar `finops_bot/config_loader.py` com a função `load_config(s3_client, bucket, key) -> ThresholdConfig`
  - Implementar parsing do JSON e mapeamento para `ThresholdConfig` e lista de `ExceptionRule`
  - Implementar fallback para valores padrão (`warning=20.0`, `critical=50.0`, `emergency=100.0`) quando o arquivo estiver ausente (`NoSuchKey`) ou com schema inválido
  - Emitir log de warning estruturado (JSON) quando o fallback for ativado
  - _Requisitos: 7.1, 7.2, 7.3, 7.4, 7.5_

  - [ ]* 3.1 Escrever property test — Property 20: fallback para config inválida
    - **Property 20: load_config com Entrada Inválida Retorna Sempre os Valores Padrão**
    - **Validates: Requirements 7.2, 7.5**
    - Criar `finops_bot/tests/unit/test_config_loader.py`
    - Gerar com Hypothesis: bytes aleatórios, JSON sem campos obrigatórios, string vazia, erro `NoSuchKey` mockado
    - `@settings(max_examples=100)`

  - [ ]* 3.2 Escrever property test — Property 21: preservação de config válida
    - **Property 21: load_config com Entrada Válida Preserva Todos os Valores Configurados**
    - **Validates: Requirements 7.1, 7.3**
    - Gerar com Hypothesis JSON válido com combinações arbitrárias de `per_account`, `per_service`, `exceptions`
    - Verificar que todos os campos são mapeados sem perda
    - `@settings(max_examples=100)`

- [x] 4. AnomalyDetector — cálculo de médias móveis e detecção
  - Criar `finops_bot/anomaly_detector.py` com as funções: `calculate_moving_average`, `get_effective_threshold`, `detect_anomalies`
  - `calculate_moving_average`: retornar `Decimal('0')` quando histórico < `window_days` registros
  - `get_effective_threshold`: implementar hierarquia `per_account_service > per_account > per_service > global_warning_pct`
  - `detect_anomalies`: verificar exceções → verificar histórico mínimo (7 dias) → calcular MA7 e MA30 → comparar com threshold efetivo → classificar severidade → retornar lista de `AnomalyRecord`
  - Log de supressão por exceção e de histórico insuficiente em formato JSON estruturado
  - _Requisitos: 2.1, 2.2, 2.3, 2.4, 2.6, 2.7, 2.8_

  - [x]* 4.1 Escrever property test — Property 6: média móvel aritmeticamente correta
    - **Property 6: Cálculo de Média Móvel É Aritmeticamente Correto**
    - **Validates: Requirements 2.1, 2.7**
    - Criar `finops_bot/tests/unit/test_anomaly_detector.py`
    - Verificar média aritmética exata para janela 7 e 30; verificar `Decimal('0')` quando registros < window
    - `@settings(max_examples=100)`

  - [x] 4.2 Escrever property test — Property 7: detecção determinística e matematicamente correta
    - **Property 7: Detecção de Anomalia É Determinística e Matematicamente Correta**
    - **Validates: Requirements 2.2**
    - Gerar triplas `(custo_atual, moving_avg_7d, threshold_pct)` com `moving_avg_7d > 0`
    - Verificar bicondicional: anomalia detectada ↔ `(atual - ma7) / ma7 * 100 > threshold`
    - `@settings(max_examples=100)`

  - [x]* 4.3 Escrever property test — Property 8: hierarquia de precedência de threshold
    - **Property 8: Resolução de Threshold Segue a Hierarquia de Precedência**
    - **Validates: Requirements 2.3**
    - Gerar `ThresholdConfig` com combinações de valores em todos os níveis hierárquicos
    - Verificar que o valor mais específico sempre prevalece
    - `@settings(max_examples=100)`

  - [x]* 4.4 Escrever property test — Property 9: classificação de severidade por intervalos
    - **Property 9: Classificação de Severidade Respeita os Intervalos Definidos**
    - **Validates: Requirements 2.4**
    - Gerar variações percentuais em todos os intervalos (`[warning, 50)`, `[50, 100)`, `[100, ∞)`)
    - Verificar retorno correto de `WARNING`, `CRITICAL`, `EMERGENCY`
    - `@settings(max_examples=100)`

  - [x]* 4.5 Escrever property test — Property 10: supressão por exceção
    - **Property 10: Anomalia de Conta+Serviço em Lista de Exceções É Sempre Suprimida**
    - **Validates: Requirements 2.6**
    - Para qualquer combinação `(account_id, service_name)` na lista de exceções, verificar que `detect_anomalies` não retorna `AnomalyRecord` para esse par
    - `@settings(max_examples=100)`

  - [x]* 4.6 Escrever property test — Property 11: campos obrigatórios no AnomalyRecord
    - **Property 11: AnomalyRecord Retornado Contém Todos os Campos Obrigatórios**
    - **Validates: Requirements 2.8**
    - Para qualquer `CostRecord` com >= 7 dias de histórico que excede threshold, verificar presença e tipos de todos os campos obrigatórios no `AnomalyRecord`
    - `@settings(max_examples=100)`

- [x] 5. Checkpoint — Testes de lógica pura passando
  - Garantir que todos os testes unitários de `config_loader.py` e `anomaly_detector.py` passem.
  - Verificar cobertura ≥ 95% nesses módulos com `pytest --cov`.
  - Perguntar ao usuário se há dúvidas antes de prosseguir.

- [x] 6. AlertDispatcher — formatação Block Kit e envio ao Slack
  - Criar `finops_bot/alert_dispatcher.py` com as funções: `build_alert_block`, `build_cost_explorer_url`, `send_alerts`
  - `build_alert_block`: construir payload com `attachments[].color` mapeado por severidade, emoji correto, todos os campos do requisito 3.3 e URL do Cost Explorer
  - `build_cost_explorer_url`: gerar URL com `account_id` e `service_name` (URL-encoded) como parâmetros de filtro com range de 30 dias
  - `send_alerts`: não disparar requisição HTTP quando lista de anomalias for vazia; implementar até 2 retries com intervalo de 5s em falha HTTP != 200; retornar `AlertResult` com contadores
  - _Requisitos: 3.1, 3.2, 3.3, 3.4, 3.6, 3.7, 3.8_

  - [x]* 6.1 Escrever property test — Property 12: payload Block Kit correto por severidade
    - **Property 12: build_alert_block Produz Payload Block Kit Completo e Correto por Severidade**
    - **Validates: Requirements 3.2, 3.3**
    - Criar `finops_bot/tests/unit/test_alert_dispatcher.py`
    - Gerar `AnomalyRecord` arbitrários para cada severidade; verificar `color`, emoji e presença de todos os campos obrigatórios no payload
    - `@settings(max_examples=100)`

  - [x]* 6.2 Escrever property test — Property 13: URL do Cost Explorer contém filtros
    - **Property 13: URL do Cost Explorer Contém account_id e service_name como Filtros**
    - **Validates: Requirements 3.4**
    - Para qualquer `(account_id, service_name)`, verificar que a URL retornada contém ambos os valores (ou sua codificação URL)
    - `@settings(max_examples=100)`

  - [x]* 6.3 Escrever property test — Property 14: retry do Slack respeita máximo de tentativas
    - **Property 14: Retry do Slack Respeita o Número Máximo de Tentativas**
    - **Validates: Requirements 3.7**
    - Mockar HTTP com N respostas != 200 consecutivas; verificar exatamente `min(N, 3)` chamadas e ausência de exceção não tratada
    - `@settings(max_examples=100)`

  - [x]* 6.4 Escrever example test — Property 15: lista vazia não dispara envio
    - **Property 15: Lista Vazia de Anomalias Não Dispara Envio ao Slack**
    - **Validates: Requirements 3.8**
    - Verificar que nenhuma requisição HTTP é feita quando `anomalies=[]`

- [x] 7. HistoryStore — persistência no DynamoDB e S3
  - Criar `finops_bot/history_store.py` com as funções: `put_cost_record`, `query_cost_history`, `put_weekly_report`
  - `put_cost_record`: implementar upsert com PK `account_id#service_name`, SK `date`; calcular TTL como `int(unix(collected_at) + 365 * 86400)`; incluir todos os campos do requisito 5.3
  - `query_cost_history`: implementar Query por PK com filtro de range em SK (datas)
  - `put_weekly_report`: gravar JSON no S3 com key `reports/weekly/{YYYY}/{MM}/{DD}/report.json`; retornar a key gravada
  - _Requisitos: 5.1, 5.3, 5.4, 5.5, 4.7_

  - [x]* 7.1 Escrever property test — Property 2: CostRecord com campos obrigatórios
    - **Property 2: CostRecord Persistido Contém Todos os Campos Obrigatórios com Tipos Corretos**
    - **Validates: Requirements 1.6, 5.1, 5.3**
    - Criar `finops_bot/tests/unit/test_history_store.py`
    - Usar `moto` para DynamoDB local; gerar `CostRecord` arbitrários com `cost_record_strategy`; verificar presença e tipos de todos os campos após `put_cost_record`
    - `@settings(max_examples=100)`

  - [x]* 7.2 Escrever property test — Property 3: TTL exatamente collected_at + 365 dias
    - **Property 3: TTL do DynamoDB É Exatamente collected_at + 365 Dias**
    - **Validates: Requirements 5.4**
    - Para qualquer `collected_at` ISO 8601, verificar `ttl == int(unix(collected_at) + 365 * 86400)`
    - `@settings(max_examples=100)`

  - [x]* 7.3 Escrever property test — Property 19: S3 key do relatório semanal
    - **Property 19: S3 Key do Relatório Semanal Segue o Padrão de Prefixo Correto**
    - **Validates: Requirements 4.7**
    - Para qualquer data de relatório, verificar que o `PutObject` é chamado com key `reports/weekly/{YYYY}/{MM}/{DD}/report.json`
    - `@settings(max_examples=100)`

- [x] 8. Collector — autenticação STS e coleta via Cost Explorer
  - Criar `finops_bot/collector.py` com as funções: `get_cost_explorer_client`, `collect_daily_costs`, `collect_historical_costs`
  - `get_cost_explorer_client`: executar `sts:AssumeRole` e retornar cliente boto3 com credenciais temporárias para `us-east-1`
  - `collect_daily_costs`: chamar `GetCostAndUsage` com `GroupBy` de `LINKED_ACCOUNT` e `SERVICE`; implementar exponential backoff com jitter para `ThrottlingException` (máx. 3 tentativas, intervalos `2^attempt + random(0,1)s`); retornar lista de `CostRecord`
  - `collect_historical_costs`: coleta de 90 dias para inicialização do baseline
  - Falha em uma conta não interrompe o loop — capturar exceção, logar e continuar
  - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8_

  - [x]* 8.1 Escrever property test — Property 1: janela de histórico cobre mínimo 90 dias
    - **Property 1: Janela de Histórico Inicial Cobre Mínimo 90 Dias**
    - **Validates: Requirements 1.5**
    - Criar `finops_bot/tests/unit/test_collector.py`
    - Para qualquer data de execução D, verificar que `D - start_date >= 90 dias` no range calculado
    - `@settings(max_examples=100)`

  - [x]* 8.2 Escrever property test — Property 4: exponential backoff respeita máximo de tentativas
    - **Property 4: Exponential Backoff Respeita o Número Máximo de Tentativas**
    - **Validates: Requirements 1.7, 1.8**
    - Mockar Cost Explorer com N respostas `ThrottlingException` (N ≤ 3); verificar número exato de tentativas e intervalos mínimos de `2^attempt` segundos
    - `@settings(max_examples=100)`

  - [x]* 8.3 Escrever property test — Property 5: falha em uma conta não interrompe demais
    - **Property 5: Falha em Uma Conta Não Interrompe Processamento das Demais**
    - **Validates: Requirements 1.8**
    - Para lista arbitrária de `account_ids` com subconjunto aleatório falhando, verificar que as contas restantes têm `CostRecord`s gerados com sucesso
    - `@settings(max_examples=100)`

- [x] 9. ReportGenerator — consolidação semanal e recomendações
  - Criar `finops_bot/report_generator.py` com a função `generate_weekly_report`
  - Consolidar custos da semana anterior (segunda a domingo) a partir de lista de `CostRecord`
  - Calcular `top_accounts`: top 10 por `total_cost_usd` ordenado decrescentemente
  - Calcular `top_growing_services`: top 5 por `growth_pct = (current - previous) / previous * 100` ordenado decrescentemente
  - Calcular `variation_pct` total: `(total_atual - total_anterior) / total_anterior * 100`
  - Incluir lista de `optimization_recommendations` para recursos com utilização < 80%
  - _Requisitos: 4.2, 4.3, 4.4, 4.5, 4.6_

  - [ ]* 9.1 Escrever property test — Property 16: top accounts ordenado e limitado a 10
    - **Property 16: Top Accounts no Relatório Está Ordenado Decrescentemente e Limitado a 10**
    - **Validates: Requirements 4.3**
    - Criar `finops_bot/tests/unit/test_report_generator.py`
    - Para qualquer conjunto de dados semanal, verificar ordenação decrescente e `len(top_accounts) <= 10`
    - `@settings(max_examples=100)`

  - [ ]* 9.2 Escrever property test — Property 17: top growing services ordenado e limitado a 5
    - **Property 17: Top Growing Services Está Ordenado por Crescimento Percentual e Limitado a 5**
    - **Validates: Requirements 4.4**
    - Verificar ordenação decrescente por `growth_pct`, `len <= 5` e correção matemática de `growth_pct`
    - `@settings(max_examples=100)`

  - [ ]* 9.3 Escrever property test — Property 18: variação percentual semanal total correta
    - **Property 18: Variação Percentual Semanal Total É Matematicamente Correta**
    - **Validates: Requirements 4.5**
    - Para quaisquer `total_cost_usd` e `previous_week_cost_usd > 0`, verificar `variation_pct` matematicamente exato
    - `@settings(max_examples=100)`

- [x] 10. MetricsPublisher — métricas customizadas no CloudWatch
  - Criar `finops_bot/metrics.py` com a função `publish_execution_metrics`
  - Publicar via `PutMetricData` no namespace `FinOpsBot`: `AnomaliesDetected` (Count), `AlertsSent` (Count), `CollectionErrors` (Count/AccountId), `ExecutionDuration` (Milliseconds)
  - Implementar log estruturado JSON padrão para todos os componentes (formato definido no design)
  - _Requisitos: 6.4, 6.5_

  - [ ]* 10.1 Escrever testes unitários para MetricsPublisher
    - Criar `finops_bot/tests/unit/test_metrics.py`
    - Mockar `cloudwatch.put_metric_data`; verificar namespace, nomes de métricas e dimensões corretos
    - Verificar que cada métrica é publicada com tipo correto (`Count`, `Milliseconds`)

- [ ] 11. Handler — entrypoint Lambda e orquestração do pipeline
  - Criar `finops_bot/handler.py` com a função `lambda_handler(event, context)`
  - Determinar `execution_type` a partir de `event["execution_type"]` (`"DAILY"` ou `"WEEKLY"`)
  - Pipeline DAILY: `load_config` → `get_secret` → `assume_role` → `collect_daily_costs` → `put_cost_record` (por conta) → `query_cost_history` → `detect_anomalies` → `send_alerts` (se anomalias) → `publish_execution_metrics`
  - Pipeline WEEKLY: `query_cost_history` (semana) → `generate_weekly_report` → `put_weekly_report` (S3) → `send_alerts` (resumo Slack)
  - Captura de exceção de topo com log de stack trace completo; retorno `{"status": "ok"|"partial_failure", "anomalies": int, "errors": int}`
  - Verificar timeout iminente (> 12 min) e encerrar graciosamente com log de warning
  - _Requisitos: 1.1, 1.2, 3.1, 4.1, 6.1, 6.2, 6.3, 6.6_

  - [ ]* 11.1 Escrever testes de integração — fluxo DAILY completo
    - Criar `finops_bot/tests/integration/test_handler_daily.py`
    - Usar `moto` para DynamoDB, S3, Secrets Manager e mock HTTP para Slack
    - Verificar retorno `{"status": "ok"}` e que anomalias detectadas disparam envio ao Slack
    - _Requisitos: 1.3, 1.4, 2.2, 3.1_

  - [ ]* 11.2 Escrever testes de integração — fluxo WEEKLY completo
    - Criar `finops_bot/tests/integration/test_handler_weekly.py`
    - Verificar que relatório é gravado no S3 com key correta e resumo é enviado ao Slack
    - _Requisitos: 4.2, 4.7, 4.8_

  - [ ]* 11.3 Escrever testes de integração — HistoryStore round-trip DynamoDB
    - Criar `finops_bot/tests/integration/test_history_store_integration.py`
    - Verificar `put_cost_record` seguido de `query_cost_history`: dados recuperados devem ser idênticos aos gravados, incluindo `cost_usd` como `Decimal`
    - _Requisitos: 5.5_

- [ ] 12. Checkpoint — Suite completa de testes passando
  - Executar `pytest finops_bot/tests/ --cov=finops_bot --cov-report=term-missing`
  - Verificar cobertura ≥ 95% em módulos de lógica pura e ≥ 80% em módulos de I/O
  - Garantir cobertura global ≥ 85%
  - Perguntar ao usuário se há dúvidas antes de prosseguir para a infraestrutura.

- [ ] 13. Infraestrutura Terraform — módulos AWS
  - Criar diretório `terraform/` com estrutura de módulos
  - Criar `terraform/modules/lambda/main.tf`: Lambda `finops-bot`, runtime `python3.12`, timeout 900s, memória 512 MB, variáveis de ambiente sem segredos (S3 bucket/key para config, DynamoDB table name)
  - Criar `terraform/modules/dynamodb/main.tf`: tabela `finops-cost-history` com PK `pk` (String), SK `sk` (String), billing mode `PAY_PER_REQUEST`, TTL no atributo `ttl`
  - Criar `terraform/modules/s3/main.tf`: bucket `finops-reports` com versionamento habilitado e lifecycle rule de 12 meses
  - Criar `terraform/modules/eventbridge/main.tf`: dois schedulers — diário `cron(0 11 * * ? *)` e semanal `cron(0 12 ? * MON *)`
  - Criar `terraform/modules/iam/main.tf`: IAM Role com permissões mínimas listadas no requisito 6.2 e trust policy para Lambda
  - _Requisitos: 6.1, 6.2, 6.3, 6.7, 5.2_

- [ ] 14. Infraestrutura Terraform — CloudWatch e Secrets Manager
  - Criar `terraform/modules/cloudwatch/main.tf`: Log Group `/aws/lambda/finops-bot` com retenção de 30 dias; alarmes para `CollectionErrors > 0` e `NotificationFailures > 0`
  - Criar `terraform/modules/secretsmanager/main.tf`: recurso de referência ao secret `finops-bot/slack-webhook-url` (sem valor hardcoded — apenas o recurso de data source ou resource vazio para que a URL seja populada manualmente)
  - Criar `terraform/main.tf` raiz instanciando todos os módulos com variáveis de ambiente e região
  - Criar `terraform/variables.tf` e `terraform/outputs.tf`
  - _Requisitos: 6.3, 6.4, 6.5_

- [ ] 15. Testes smoke de infraestrutura
  - Criar `finops_bot/tests/smoke/test_infrastructure_config.py`
  - Verificar cron expressions dos schedulers: `cron(0 11 * * ? *)` para diário e `cron(0 12 ? * MON *)` para semanal
  - Verificar configurações da Lambda: `runtime=python3.12`, `timeout=900`, `memory=512`
  - Verificar configuração do S3: versionamento habilitado, lifecycle de 12 meses
  - Verificar Log Group: retenção de 30 dias
  - _Requisitos: 1.1, 4.1, 5.2, 6.1, 6.4_

- [ ] 16. Arquivo de configuração inicial e documentação de operação
  - Criar `finops_bot/config/thresholds.json` com valores padrão conforme schema do design: `global.warning_pct=20.0`, `global.critical_pct=50.0`, `global.emergency_pct=100.0`, `exceptions=[]`
  - Criar `finops_bot/scripts/seed_history.py`: script de inicialização que invoca `collect_historical_costs` (90 dias) e popula o DynamoDB — a ser executado uma única vez no bootstrap do sistema
  - _Requisitos: 1.5, 7.1, 7.5_

- [ ] 17. Checkpoint final — Todos os testes passando e sistema integrado
  - Executar a suite completa de testes: `pytest finops_bot/tests/ --cov=finops_bot -v`
  - Confirmar cobertura global ≥ 85%
  - Verificar que o `terraform validate` passa sem erros
  - Perguntar ao usuário se há ajustes finais antes de considerar a implementação concluída.

## Notas

- Tarefas marcadas com `*` são opcionais e podem ser puladas para entrega de MVP mais rápido
- Cada tarefa referencia requisitos específicos para rastreabilidade
- Os checkpoints (tarefas 5, 12, 17) garantem validação incremental antes de avançar para a próxima fase
- As property tests validam invariantes universais com Hypothesis (`@settings(max_examples=100)`)
- Os testes de integração usam `moto` para simular os serviços AWS sem custos reais
- O `cost_record_strategy` e `threshold_config_strategy` definidos em `conftest.py` são compartilhados entre todos os arquivos de teste
- O campo `cost_usd` deve sempre ser `Decimal` — nunca `float` — para evitar erros de arredondamento em cálculos financeiros
