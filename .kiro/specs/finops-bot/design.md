# Design Técnico — FinOps Bot

## Overview

O FinOps Bot é um sistema serverless de monitoramento de custos AWS para o Grupo DPSP. Ele opera de forma totalmente automatizada: coleta dados diários de custo via AWS Cost Explorer a partir da conta Payer centralizada (066375624226), detecta anomalias por comparação com médias móveis históricas, envia alertas contextualizados no Slack e gera relatórios semanais consolidados.

O sistema é construído sobre uma única função AWS Lambda Python 3.12 invocada pelo EventBridge Scheduler. Cada invocação executa um pipeline sequencial de etapas: coleta → detecção → despacho de alertas → (opcional) geração de relatório semanal. A separação de responsabilidades é mantida por módulos Python internos, não por Lambdas distintas, mantendo a operação simples e os custos baixos.

### Objetivos de Design

- **Operação zero-touch**: nenhuma intervenção manual necessária para execução diária.
- **Configuração externalizada**: thresholds e exceções em JSON no S3, sem redeploy.
- **Observabilidade**: todos os erros, métricas e logs centralizados no CloudWatch.
- **Segurança**: credenciais exclusivamente no Secrets Manager; IAM com mínimo privilégio.
- **Resiliência**: falha em uma conta não bloqueia processamento das demais.

---

## Architecture

### Diagrama de Alto Nível

```mermaid
flowchart TD
    EB_DAILY["EventBridge Scheduler\ncron: 08h00 BRT (11h00 UTC)\ndiariamente"]
    EB_WEEKLY["EventBridge Scheduler\ncron: 09h00 BRT (12h00 UTC)\nsegunda-feira"]

    LAMBDA["Lambda finops-bot\nPython 3.12 | 512 MB | 15 min"]

    CE["AWS Cost Explorer API\nPayer Account 066375624226"]
    STS["AWS STS\nAssumeRole cross-account"]
    SM["Secrets Manager\nSlack Webhook URL"]
    DDB["DynamoDB\nfinops-cost-history"]
    S3["S3 Bucket\nfinops-reports"]
    CW["CloudWatch Logs + Metrics"]
    SLACK["Slack Webhook\nCanal #finops-alerts"]
    CONFIG["S3 Config\nfinops-config/thresholds.json"]

    EB_DAILY -->|"invoke (daily)"| LAMBDA
    EB_WEEKLY -->|"invoke (weekly)"| LAMBDA
    LAMBDA -->|"AssumeRole"| STS
    STS -->|"temp credentials"| CE
    LAMBDA -->|"GetSecretValue"| SM
    LAMBDA -->|"PutItem / Query"| DDB
    LAMBDA -->|"PutObject / GetObject"| S3
    LAMBDA -->|"PutLogEvents / PutMetricData"| CW
    LAMBDA -->|"HTTP POST"| SLACK
    LAMBDA -->|"GetObject"| CONFIG
```

### Fluxo de Execução Diária

```mermaid
sequenceDiagram
    participant EB as EventBridge Scheduler
    participant L as Lambda (finops-bot)
    participant CFG as S3 Config
    participant SM as Secrets Manager
    participant STS as STS / Cost Explorer
    participant DDB as DynamoDB
    participant AD as Anomaly Detector
    participant SLACK as Slack

    EB->>L: invoke (event_type=DAILY)
    L->>CFG: GetObject thresholds.json
    L->>SM: GetSecretValue slack_webhook_url
    L->>STS: AssumeRole FinOpsCollectorRole
    STS-->>L: temporary credentials
    loop Para cada conta membro
        L->>STS: GetCostAndUsage (dia anterior)
        STS-->>L: cost data
        L->>DDB: PutItem (cost record)
    end
    L->>DDB: Query (últimos 30 dias)
    L->>AD: detect_anomalies(cost_data, config)
    AD-->>L: anomaly_records[]
    alt anomalias detectadas
        L->>SLACK: POST Block Kit message
    end
    L->>CW: PutMetricData (métricas de execução)
```

### Fluxo de Execução Semanal

```mermaid
sequenceDiagram
    participant EB as EventBridge Scheduler
    participant L as Lambda (finops-bot)
    participant DDB as DynamoDB
    participant S3 as S3 Reports
    participant SLACK as Slack

    EB->>L: invoke (event_type=WEEKLY)
    L->>DDB: Query (semana anterior)
    L->>L: consolidate_report(data)
    L->>S3: PutObject reports/weekly/YYYY/MM/DD/report.json
    L->>SLACK: POST report summary (Block Kit)
```

---

## Components and Interfaces

### 1. Entrypoint (handler.py)

Ponto de entrada da Lambda. Determina o tipo de execução (DAILY/WEEKLY) com base no payload do EventBridge e orquestra os demais módulos.

```python
def lambda_handler(event: dict, context: LambdaContext) -> dict:
    """
    Parâmetros do event (injetados pelo EventBridge Scheduler):
      - execution_type: "DAILY" | "WEEKLY"
    Retorno: {"status": "ok"|"partial_failure", "anomalies": int, "errors": int}
    """
```

### 2. ConfigLoader (config_loader.py)

Responsável por carregar e validar o arquivo de configuração do S3.

```python
@dataclass
class ThresholdConfig:
    global_warning_pct: float        # padrão: 20.0
    global_critical_pct: float       # padrão: 50.0
    global_emergency_pct: float      # padrão: 100.0
    per_account: dict[str, float]    # account_id -> warning threshold
    per_service: dict[str, float]    # service_name -> warning threshold
    per_account_service: dict[str, float]  # "account_id#service" -> threshold
    exceptions: list[ExceptionRule]

@dataclass
class ExceptionRule:
    account_id: str
    service_name: str
    reason: str

def load_config(s3_client, bucket: str, key: str) -> ThresholdConfig:
    """
    Carrega thresholds.json do S3.
    Em caso de arquivo ausente ou schema inválido, retorna ThresholdConfig com valores padrão.
    Registra warning no CloudWatch se fallback for ativado.
    """
```

### 3. Collector (collector.py)

Autentica na Payer Account via STS e coleta dados do Cost Explorer.

```python
def get_cost_explorer_client(sts_client, role_arn: str, region: str = "us-east-1"):
    """
    Executa AssumeRole e retorna boto3 client autenticado para Cost Explorer.
    Cost Explorer é um serviço global disponível apenas em us-east-1.
    """

def collect_daily_costs(
    ce_client,
    start_date: str,   # formato YYYY-MM-DD
    end_date: str,     # formato YYYY-MM-DD (exclusive)
    account_ids: list[str]
) -> list[CostRecord]:
    """
    Chama GetCostAndUsage com GroupBy de LINKED_ACCOUNT e SERVICE.
    Aplica exponential backoff em caso de ThrottlingException (máx. 3 tentativas).
    Backoff: 2^attempt * 1s + jitter (0–1s).
    """

def collect_historical_costs(ce_client, days: int = 90) -> list[CostRecord]:
    """Usado apenas na inicialização para popular o History_Store."""

@dataclass
class CostRecord:
    account_id: str
    account_name: str
    service_name: str
    date: str          # YYYY-MM-DD
    cost_usd: Decimal
    currency: str      # sempre "USD"
    tags: dict[str, str]
    collected_at: str  # ISO 8601 UTC
```

### 4. HistoryStore (history_store.py)

Camada de acesso ao DynamoDB e S3 para persistência de dados.

```python
def put_cost_record(dynamodb_client, table_name: str, record: CostRecord) -> None:
    """
    PutItem com upsert. Inclui TTL = collected_at + 365 dias (Unix timestamp).
    Partition key: account_id#service_name
    Sort key: date (YYYY-MM-DD)
    """

def query_cost_history(
    dynamodb_client,
    table_name: str,
    account_id: str,
    service_name: str,
    start_date: str,
    end_date: str
) -> list[CostRecord]:
    """Query por PK + SK range para recuperar histórico de custos."""

def put_weekly_report(s3_client, bucket: str, report: WeeklyReport) -> str:
    """
    Grava relatório JSON no S3 com prefixo reports/weekly/YYYY/MM/DD/.
    Retorna S3 object key do relatório gravado.
    """
```

### 5. AnomalyDetector (anomaly_detector.py)

Calcula médias móveis e classifica anomalias por severidade.

```python
def calculate_moving_average(history: list[CostRecord], window_days: int) -> Decimal:
    """
    Calcula a média aritmética dos custos dos últimos `window_days` dias.
    Retorna Decimal('0') se histórico insuficiente (< window_days registros).
    """

def detect_anomalies(
    current_costs: list[CostRecord],
    history: dict[str, list[CostRecord]],  # chave: "account_id#service_name"
    config: ThresholdConfig
) -> list[AnomalyRecord]:
    """
    Para cada CostRecord atual:
    1. Verifica se há exceção configurada -> suprime e registra log
    2. Verifica se há >= 7 dias de histórico -> omite se insuficiente
    3. Calcula MA7 e MA30
    4. Calcula variação percentual: (current - MA7) / MA7 * 100
    5. Compara variação com threshold efetivo (account+service > account > service > global)
    6. Classifica severidade e produz AnomalyRecord
    """

def get_effective_threshold(config: ThresholdConfig, account_id: str, service_name: str) -> float:
    """
    Retorna o threshold mais específico disponível:
    1. per_account_service["account_id#service_name"]
    2. per_account[account_id]
    3. per_service[service_name]
    4. config.global_warning_pct (padrão)
    """

@dataclass
class AnomalyRecord:
    account_id: str
    account_name: str
    service_name: str
    current_cost_usd: Decimal
    moving_avg_7d_usd: Decimal
    moving_avg_30d_usd: Decimal
    variation_pct: float
    severity: Literal["WARNING", "CRITICAL", "EMERGENCY"]
    timestamp: str  # ISO 8601 UTC
    reference_date: str  # YYYY-MM-DD do dado anômalo
```

### 6. AlertDispatcher (alert_dispatcher.py)

Formata e envia mensagens ao Slack via webhook.

```python
def build_alert_block(anomaly: AnomalyRecord) -> dict:
    """
    Constrói payload Block Kit para uma anomalia.
    Usa attachments com color field para coloração lateral:
      - WARNING:   "#FFC300" (amarelo)
      - CRITICAL:  "#E74C3C" (vermelho)
      - EMERGENCY: "#7B241C" (vermelho escuro)
    Inclui botão com link pré-filtrado para Cost Explorer.
    """

def build_cost_explorer_url(account_id: str, service_name: str) -> str:
    """
    Gera URL direta ao AWS Cost Explorer com filtros de conta, serviço e
    intervalo dos últimos 30 dias no formato de deep-link do console.
    """

def send_alerts(webhook_url: str, anomalies: list[AnomalyRecord]) -> AlertResult:
    """
    Agrupa anomalias por severidade e envia mensagem(s) ao Slack.
    Retry: até 2 novas tentativas com intervalo de 5s em caso de HTTP != 200.
    """

@dataclass
class AlertResult:
    sent: int
    failed: int
    errors: list[str]
```

### 7. ReportGenerator (report_generator.py)

Consolida dados da semana e gera relatório estruturado.

```python
def generate_weekly_report(
    history: list[CostRecord],
    current_week_start: str,
    current_week_end: str
) -> WeeklyReport:
    """
    Consolida dados de custo da semana anterior.
    Calcula top 10 contas, top 5 serviços com maior crescimento,
    comparação semana atual vs. anterior.
    """

@dataclass
class WeeklyReport:
    report_date: str               # data de geração
    week_start: str                # YYYY-MM-DD
    week_end: str                  # YYYY-MM-DD
    total_cost_usd: Decimal
    previous_week_cost_usd: Decimal
    variation_pct: float
    top_accounts: list[AccountSummary]  # top 10
    top_growing_services: list[ServiceSummary]  # top 5 crescimento %
    optimization_recommendations: list[OptimizationRecommendation]
    generated_at: str              # ISO 8601 UTC
```

### 8. MetricsPublisher (metrics.py)

Publica métricas customizadas no CloudWatch.

```python
METRIC_NAMESPACE = "FinOpsBot"

def publish_execution_metrics(
    cw_client,
    anomalies_detected: int,
    alerts_sent: int,
    collection_errors: int,
    execution_duration_ms: int
) -> None:
    """
    Publica métricas usando PutMetricData:
    - AnomaliesDetected (Count)
    - AlertsSent (Count)
    - CollectionErrors (Count)
    - ExecutionDuration (Milliseconds)
    """
```

---

## Data Models

### DynamoDB — Tabela `finops-cost-history`

| Atributo       | Tipo   | Descrição                                          |
|----------------|--------|----------------------------------------------------|
| `pk`           | String | Partition Key: `{account_id}#{service_name}`        |
| `sk`           | String | Sort Key: `{date}` (formato `YYYY-MM-DD`)          |
| `account_id`   | String | ID da conta AWS (12 dígitos)                       |
| `account_name` | String | Nome legível da conta (ex: `dpsp-digital-b2c-prd`) |
| `service_name` | String | Nome do serviço AWS (ex: `Amazon EC2`)             |
| `date`         | String | Data de referência do custo (`YYYY-MM-DD`)         |
| `cost_usd`     | Number | Custo em USD (precisão Decimal 4 casas)            |
| `currency`     | String | Sempre `"USD"`                                     |
| `tags`         | Map    | Tags de recurso: `environment`, `team`, `application` |
| `collected_at` | String | Timestamp ISO 8601 UTC da coleta                   |
| `ttl`          | Number | Unix timestamp de expiração (collected_at + 365d)  |

**Índices**: Nenhum índice secundário necessário. O padrão de acesso principal é Query por `pk` com filtro de range em `sk` (data).

**Capacidade**: On-demand (pay-per-request) — adequado para cargas de escrita em batch diário e leituras esporádicas de análise.

### S3 — Estrutura de Objetos

```
finops-reports/
├── config/
│   └── thresholds.json               # Configuração de thresholds e exceções
└── reports/
    └── weekly/
        └── YYYY/
            └── MM/
                └── DD/
                    └── report.json   # Relatório semanal completo
```

### Schema: thresholds.json

```json
{
  "version": "1.0",
  "global": {
    "warning_pct": 20.0,
    "critical_pct": 50.0,
    "emergency_pct": 100.0
  },
  "per_account": {
    "123456789012": { "warning_pct": 30.0 }
  },
  "per_service": {
    "Amazon EC2": { "warning_pct": 25.0 }
  },
  "per_account_service": {
    "123456789012#Amazon RDS": { "warning_pct": 15.0 }
  },
  "exceptions": [
    {
      "account_id": "123456789012",
      "service_name": "Amazon EC2",
      "reason": "Renovação de Reserved Instances trimestral"
    }
  ]
}
```

### Schema: report.json (Relatório Semanal)

```json
{
  "report_date": "2025-01-13",
  "week_start": "2025-01-06",
  "week_end": "2025-01-12",
  "total_cost_usd": "45230.50",
  "previous_week_cost_usd": "42100.20",
  "variation_pct": 7.43,
  "top_accounts": [
    {
      "account_id": "111111111111",
      "account_name": "dpsp-digital-b2c-prd",
      "total_cost_usd": "12500.00",
      "rank": 1
    }
  ],
  "top_growing_services": [
    {
      "service_name": "Amazon EC2",
      "current_week_cost_usd": "8900.00",
      "previous_week_cost_usd": "5200.00",
      "growth_pct": 71.15,
      "rank": 1
    }
  ],
  "optimization_recommendations": [
    {
      "account_id": "111111111111",
      "resource_type": "EC2",
      "recommendation": "Converter 5 instâncias on-demand para Reserved Instances (1 ano)",
      "estimated_savings_usd": "1200.00"
    }
  ],
  "generated_at": "2025-01-13T12:00:00Z"
}
```

### Schema: AnomalyRecord (em memória e no payload Slack)

```python
@dataclass
class AnomalyRecord:
    account_id: str           # "111111111111"
    account_name: str         # "dpsp-digital-b2c-prd"
    service_name: str         # "Amazon EC2"
    current_cost_usd: Decimal # 1500.00
    moving_avg_7d_usd: Decimal # 800.00
    moving_avg_30d_usd: Decimal # 750.00
    variation_pct: float      # 87.5
    severity: str             # "CRITICAL"
    timestamp: str            # "2025-01-13T11:00:00Z"
    reference_date: str       # "2025-01-12"
```

### Diagrama de Entidade-Relacionamento (lógico)

```mermaid
erDiagram
    COST_RECORD {
        string pk "account_id#service_name (PK)"
        string sk "date YYYY-MM-DD (SK)"
        string account_id
        string account_name
        string service_name
        number cost_usd
        string currency
        map    tags
        string collected_at
        number ttl
    }

    ANOMALY_RECORD {
        string account_id
        string account_name
        string service_name
        number current_cost_usd
        number moving_avg_7d_usd
        number variation_pct
        string severity
        string timestamp
    }

    WEEKLY_REPORT {
        string report_date
        string week_start
        string week_end
        number total_cost_usd
        number variation_pct
        list   top_accounts
        list   top_growing_services
        list   optimization_recommendations
    }

    THRESHOLD_CONFIG {
        number global_warning_pct
        number global_critical_pct
        number global_emergency_pct
        map    per_account
        map    per_service
        map    per_account_service
        list   exceptions
    }

    COST_RECORD ||--o{ ANOMALY_RECORD : "origina"
    COST_RECORD ||--o{ WEEKLY_REPORT : "consolida"
    THRESHOLD_CONFIG ||--o{ ANOMALY_RECORD : "classifica"
```

---

## Correctness Properties

*Uma propriedade é uma característica ou comportamento que deve ser verdadeiro em todas as execuções válidas de um sistema — essencialmente, uma declaração formal sobre o que o sistema deve fazer. Propriedades servem como ponte entre especificações legíveis por humanos e garantias de corretude verificáveis por máquina.*

As propriedades abaixo foram derivadas dos critérios de aceitação dos Requisitos 1–7. Para cada critério, foi avaliado se representa uma propriedade universal (testável com property-based testing), um exemplo específico ou verificação de infraestrutura. Critérios de configuração de IaC e infraestrutura foram classificados como SMOKE/INTEGRATION e não geraram propriedades de PBT.

---

### Property 1: Janela de Histórico Inicial Cobre Mínimo 90 Dias

*Para qualquer* data de execução D, o range de datas calculado para a query de inicialização do histórico deve ter duração maior ou igual a 90 dias, ou seja, `D - start_date >= 90 dias`.

**Validates: Requirements 1.5**

---

### Property 2: CostRecord Persistido Contém Todos os Campos Obrigatórios com Tipos Corretos

*Para qualquer* `CostRecord` gerado pelo Collector, o item gravado no DynamoDB deve conter os campos `pk` (string no formato `account_id#service_name`), `sk` (string `YYYY-MM-DD`), `account_id`, `account_name`, `service_name`, `date`, `cost_usd` (numérico não-negativo), `currency`, `tags`, `collected_at` (ISO 8601 UTC) e `ttl` (inteiro Unix timestamp), todos com valores não-nulos.

**Validates: Requirements 1.6, 5.1, 5.3**

---

### Property 3: TTL do DynamoDB É Exatamente collected_at + 365 Dias

*Para qualquer* timestamp `collected_at`, o campo `ttl` do item DynamoDB deve ser igual a `int(unix(collected_at) + 365 * 86400)`.

**Validates: Requirements 5.4**

---

### Property 4: Exponential Backoff Respeita o Número Máximo de Tentativas (Collector)

*Para qualquer* sequência de N respostas de throttling consecutivas do Cost Explorer (onde N ≤ 3), o Collector deve realizar exatamente N tentativas; para N = 3 falhas consecutivas, deve registrar erro e não lançar exceção não tratada. O intervalo entre tentativas i e i+1 deve ser maior ou igual a `2^i` segundos (antes do jitter).

**Validates: Requirements 1.7, 1.8**

---

### Property 5: Falha em Uma Conta Não Interrompe Processamento das Demais

*Para qualquer* lista de `account_ids` onde um subconjunto arbitrário falha na coleta, as contas restantes devem ser processadas e ter seus `CostRecord`s persistidos com sucesso.

**Validates: Requirements 1.8**

---

### Property 6: Cálculo de Média Móvel É Aritmeticamente Correto

*Para qualquer* lista de `CostRecord`s e janela `W` (7 ou 30), `calculate_moving_average` deve retornar exatamente a média aritmética dos valores `cost_usd` dos últimos `W` registros ordenados por data. Se o número de registros for menor que `W`, a função deve retornar `Decimal('0')`.

**Validates: Requirements 2.1, 2.7**

---

### Property 7: Detecção de Anomalia É Determinística e Matematicamente Correta

*Para qualquer* tripla `(custo_atual, moving_avg_7d, threshold_pct)` onde `moving_avg_7d > 0`, o Detector deve classificar como anomalia se e somente se `(custo_atual - moving_avg_7d) / moving_avg_7d * 100 > threshold_pct`.

**Validates: Requirements 2.2**

---

### Property 8: Resolução de Threshold Segue a Hierarquia de Precedência

*Para qualquer* `ThresholdConfig` e par `(account_id, service_name)`, `get_effective_threshold` deve retornar o valor mais específico disponível seguindo a ordem: `per_account_service["{account_id}#{service_name}"]` > `per_account[account_id]` > `per_service[service_name]` > `global_warning_pct`.

**Validates: Requirements 2.3**

---

### Property 9: Classificação de Severidade Respeita os Intervalos Definidos

*Para qualquer* variação percentual `v >= threshold_warning`, a função de classificação de severidade deve retornar:
- `WARNING` quando `threshold_warning <= v < 50`
- `CRITICAL` quando `50 <= v < 100`
- `EMERGENCY` quando `v >= 100`

**Validates: Requirements 2.4**

---

### Property 10: Anomalia de Conta+Serviço em Lista de Exceções É Sempre Suprimida

*Para qualquer* lista de `CostRecord`s e `ThresholdConfig` onde uma combinação `(account_id, service_name)` está presente na lista de exceções, `detect_anomalies` não deve incluir nenhum `AnomalyRecord` para essa combinação na lista de retorno, independentemente da magnitude do desvio.

**Validates: Requirements 2.6**

---

### Property 11: AnomalyRecord Retornado Contém Todos os Campos Obrigatórios

*Para qualquer* conjunto de `CostRecord`s com histórico suficiente (>= 7 dias) onde o custo atual excede o threshold, cada `AnomalyRecord` retornado por `detect_anomalies` deve conter os campos: `account_id`, `account_name`, `service_name`, `current_cost_usd` (> 0), `moving_avg_7d_usd` (> 0), `moving_avg_30d_usd`, `variation_pct`, `severity` (um de WARNING/CRITICAL/EMERGENCY), `timestamp` (ISO 8601 UTC) e `reference_date` (YYYY-MM-DD) — todos não-nulos.

**Validates: Requirements 2.8**

---

### Property 12: build_alert_block Produz Payload Block Kit Completo e Correto por Severidade

*Para qualquer* `AnomalyRecord` com severidade `S`, `build_alert_block` deve retornar um payload dict que: (a) contém o campo `color` mapeado corretamente (`WARNING → "#FFC300"`, `CRITICAL → "#E74C3C"`, `EMERGENCY → "#7B241C"`); (b) inclui o emoji correto para a severidade; (c) contém no texto do bloco: `account_id`, `account_name`, `service_name`, representação de `current_cost_usd`, `variation_pct`, `moving_avg_7d_usd` e `reference_date`.

**Validates: Requirements 3.2, 3.3**

---

### Property 13: URL do Cost Explorer Contém account_id e service_name como Filtros

*Para qualquer* `(account_id, service_name)`, `build_cost_explorer_url` deve retornar uma string de URL que contém `account_id` e uma representação do `service_name` (URL-encoded se necessário) como parâmetros de filtro.

**Validates: Requirements 3.4**

---

### Property 14: Retry do Slack Respeita o Número Máximo de Tentativas

*Para qualquer* sequência de N respostas HTTP != 200 do Slack (onde N ≤ 3), `send_alerts` deve realizar exatamente `min(N, 3)` tentativas; após 3 falhas, deve registrar falha no CloudWatch sem relançar exceção não tratada.

**Validates: Requirements 3.7**

---

### Property 15: Lista Vazia de Anomalias Não Dispara Envio ao Slack

*Para qualquer* chamada a `send_alerts` com lista vazia de `AnomalyRecord`s, nenhuma requisição HTTP deve ser realizada ao webhook do Slack.

**Validates: Requirements 3.8**

---

### Property 16: Top Accounts no Relatório Está Ordenado Decrescentemente e Limitado a 10

*Para qualquer* conjunto de dados de custo semanal, `top_accounts` no `WeeklyReport` deve estar ordenado por `total_cost_usd` em ordem decrescente e ter no máximo 10 elementos.

**Validates: Requirements 4.3**

---

### Property 17: Top Growing Services Está Ordenado por Crescimento Percentual e Limitado a 5

*Para qualquer* par de semanas de dados de custo por serviço, `top_growing_services` deve estar ordenado por `growth_pct` decrescentemente e ter no máximo 5 elementos. O `growth_pct` de cada entrada deve ser matematicamente correto: `(current - previous) / previous * 100`.

**Validates: Requirements 4.4**

---

### Property 18: Variação Percentual Semanal Total É Matematicamente Correta

*Para quaisquer* valores `total_cost_usd` (semana atual) e `previous_week_cost_usd` (semana anterior) onde `previous_week_cost_usd > 0`, o campo `variation_pct` no relatório deve ser igual a `(total_cost_usd - previous_week_cost_usd) / previous_week_cost_usd * 100`.

**Validates: Requirements 4.5**

---

### Property 19: S3 Key do Relatório Semanal Segue o Padrão de Prefixo Correto

*Para qualquer* data de relatório `D`, `put_weekly_report` deve invocar `PutObject` com key no formato `reports/weekly/{YYYY}/{MM}/{DD}/report.json`, onde `YYYY`, `MM` e `DD` correspondem aos componentes da data `D`.

**Validates: Requirements 4.7**

---

### Property 20: load_config com Entrada Inválida Retorna Sempre os Valores Padrão

*Para qualquer* entrada inválida — seja string que não é JSON válido, JSON com schema incorreto, ou ausência do arquivo no S3 — `load_config` deve retornar um `ThresholdConfig` com `global_warning_pct = 20.0`, `global_critical_pct = 50.0` e `global_emergency_pct = 100.0`, sem lançar exceção.

**Validates: Requirements 7.2, 7.5**

---

### Property 21: load_config com Entrada Válida Preserva Todos os Valores Configurados

*Para qualquer* JSON válido de thresholds contendo valores globais, por conta e por serviço, `load_config` deve retornar `ThresholdConfig` com todos os valores mapeados corretamente, incluindo a lista de `ExceptionRule`s com `account_id`, `service_name` e `reason` preservados.

**Validates: Requirements 7.1, 7.3**

---

## Error Handling

### Estratégia Geral

O sistema adota o princípio de **fail-fast por conta, resiliente por execução**: uma falha em processar uma conta específica não interrompe o pipeline para as demais. Todos os erros são capturados, logados no CloudWatch com contexto completo (account_id, error_type, stack trace) e refletidos em métricas.

### Tabela de Cenários de Erro

| Cenário | Componente | Comportamento | Registro |
|---------|-----------|---------------|----------|
| Cost Explorer ThrottlingException | Collector | Exponential backoff, máx. 3 tentativas (2s, 4s, 8s + jitter) | CloudWatch Log + Métrica CollectionErrors |
| Falha total na coleta de uma conta | Collector | Continua para próxima conta | CloudWatch Log + Métrica CollectionErrors |
| DynamoDB ProvisionedThroughputExceededException | HistoryStore | Retry com backoff (boto3 padrão) | CloudWatch Log |
| Secrets Manager: segredo não encontrado | AlertDispatcher | Log crítico + métrica NotificationFailures; execução continua sem Slack | CloudWatch Log + Métrica |
| Slack webhook HTTP != 200 | AlertDispatcher | 2 retries com intervalo de 5s; após 3 falhas, registra erro | CloudWatch Log |
| S3 config não encontrado (NoSuchKey) | ConfigLoader | Usa valores padrão, registra warning | CloudWatch Log warning |
| S3 config com schema inválido | ConfigLoader | Usa valores padrão, registra erro de validação | CloudWatch Log error |
| Histórico insuficiente (< 7 dias) | AnomalyDetector | Omite detecção para a combinação, registra warning | CloudWatch Log warning |
| Dados insuficientes para relatório semanal (< 5 dias) | ReportGenerator | Envia alerta Slack de dados insuficientes, registra warning | CloudWatch Log + Slack alert |
| Lambda timeout (> 12 min) | Handler | Registra warning, conclui contas em andamento, encerra graciosamente | CloudWatch Log |
| Erro inesperado não tratado | Handler | Captura exceção no nível superior, registra stack trace completo | CloudWatch Log + Métrica |

### Estrutura de Log Padronizada

Todos os logs seguem formato JSON estruturado para facilitar o parsing no CloudWatch Logs Insights:

```json
{
  "timestamp": "2025-01-13T11:00:00Z",
  "level": "ERROR",
  "component": "Collector",
  "account_id": "111111111111",
  "service": "Amazon EC2",
  "error_type": "ThrottlingException",
  "attempt": 2,
  "message": "Cost Explorer throttling. Retrying in 4s.",
  "execution_id": "abc123"
}
```

### Métricas CloudWatch Customizadas

Namespace: `FinOpsBot`

| Métrica | Tipo | Dimensões | Descrição |
|---------|------|-----------|-----------|
| `AnomaliesDetected` | Count | ExecutionType | Anomalias detectadas por execução |
| `AlertsSent` | Count | Severity | Alertas Slack enviados por severidade |
| `CollectionErrors` | Count | AccountId | Erros de coleta por conta |
| `NotificationFailures` | Count | — | Falhas de envio ao Slack |
| `ExecutionDuration` | Milliseconds | ExecutionType | Duração total da execução |
| `ThrottlingRetries` | Count | — | Tentativas de retry por throttling |

---

## Testing Strategy

### Visão Geral

O FinOps Bot é adequado para property-based testing em seus módulos de lógica pura (AnomalyDetector, AlertDispatcher/formatação, ReportGenerator/cálculos, ConfigLoader, HistoryStore/chaves). Os módulos de I/O (Collector, HistoryStore/persistência, AlertDispatcher/HTTP) são testados com mocks e testes de integração/exemplo.

### Biblioteca de Property-Based Testing

**Linguagem**: Python 3.12  
**Biblioteca PBT**: [Hypothesis](https://hypothesis.readthedocs.io/) — biblioteca madura, amplamente adotada no ecossistema Python, com suporte a estratégias customizadas (`@st.composite`), shrinking automático de contraexemplos e integração com pytest.

```
hypothesis>=6.112.0
pytest>=8.0.0
pytest-cov>=5.0.0
moto[dynamodb,s3,secretsmanager,ce]>=5.0.0  # AWS mocks
```

### Configuração das Property Tests

Cada property test é configurado com no mínimo **100 iterações** via `@settings(max_examples=100)`. Cada teste é taggeado com um comentário referenciando a propriedade do design:

```python
# Feature: finops-bot, Property 6: calculate_moving_average is arithmetically correct
@settings(max_examples=100)
@given(cost_records=st.lists(cost_record_strategy(), min_size=1, max_size=60))
def test_moving_average_correctness(cost_records):
    ...
```

### Estrutura de Testes

```
finops_bot/
└── tests/
    ├── unit/
    │   ├── test_anomaly_detector.py     # Properties 6, 7, 8, 9, 10, 11 (PBT)
    │   ├── test_alert_dispatcher.py     # Properties 12, 13, 14, 15 (PBT + example)
    │   ├── test_report_generator.py     # Properties 16, 17, 18, 19 (PBT)
    │   ├── test_config_loader.py        # Properties 20, 21 (PBT)
    │   └── test_history_store.py        # Properties 2, 3 (PBT)
    ├── integration/
    │   ├── test_collector_integration.py   # Critérios 1.3, 1.4 (moto mocks)
    │   ├── test_history_store_integration.py  # Critério 5.5 (moto DynamoDB)
    │   └── test_report_generator_integration.py  # Critérios 4.2, 4.8 (moto)
    └── smoke/
        └── test_infrastructure_config.py   # Critérios 1.1, 1.2, 4.1, 5.2, 6.1-6.7
```

### Estratégias Hypothesis para os Geradores

```python
from hypothesis import strategies as st
from decimal import Decimal

@st.composite
def cost_record_strategy(draw) -> CostRecord:
    return CostRecord(
        account_id=draw(st.from_regex(r'\d{12}', fullmatch=True)),
        account_name=draw(st.text(min_size=1, max_size=50)),
        service_name=draw(st.sampled_from([
            "Amazon EC2", "Amazon S3", "Amazon RDS",
            "AWS Lambda", "Amazon CloudFront", "Amazon DynamoDB"
        ])),
        date=draw(st.dates(
            min_value=date(2024, 1, 1),
            max_value=date(2025, 12, 31)
        ).map(str)),
        cost_usd=draw(st.decimals(min_value=Decimal('0'), max_value=Decimal('100000'), places=4)),
        currency="USD",
        tags=draw(st.fixed_dictionaries({
            "environment": st.sampled_from(["DEV", "QA", "PRD"]),
            "team": st.text(min_size=1, max_size=30),
        })),
        collected_at=draw(st.datetimes().map(lambda d: d.isoformat() + "Z"))
    )

@st.composite
def threshold_config_strategy(draw) -> ThresholdConfig:
    return ThresholdConfig(
        global_warning_pct=draw(st.floats(min_value=1.0, max_value=100.0)),
        global_critical_pct=draw(st.floats(min_value=50.0, max_value=200.0)),
        global_emergency_pct=draw(st.floats(min_value=100.0, max_value=500.0)),
        per_account=draw(st.dictionaries(
            st.from_regex(r'\d{12}', fullmatch=True),
            st.floats(min_value=1.0, max_value=200.0),
            max_size=5
        )),
        per_service=draw(st.dictionaries(
            st.text(min_size=1, max_size=50),
            st.floats(min_value=1.0, max_value=200.0),
            max_size=5
        )),
        per_account_service={},
        exceptions=[]
    )
```

### Mapeamento Propriedade → Teste

| Propriedade | Arquivo de Teste | Tipo | Iterações |
|-------------|-----------------|------|-----------|
| Property 1 (janela 90 dias) | test_collector.py | PBT | 100 |
| Property 2 (campos CostRecord) | test_history_store.py | PBT | 100 |
| Property 3 (TTL correto) | test_history_store.py | PBT | 100 |
| Property 4 (retry Collector) | test_collector.py | PBT | 100 |
| Property 5 (isolamento de falha) | test_collector.py | PBT | 100 |
| Property 6 (média móvel) | test_anomaly_detector.py | PBT | 100 |
| Property 7 (detecção determinística) | test_anomaly_detector.py | PBT | 100 |
| Property 8 (hierarquia threshold) | test_anomaly_detector.py | PBT | 100 |
| Property 9 (classificação severidade) | test_anomaly_detector.py | PBT | 100 |
| Property 10 (supressão exceções) | test_anomaly_detector.py | PBT | 100 |
| Property 11 (campos AnomalyRecord) | test_anomaly_detector.py | PBT | 100 |
| Property 12 (payload Block Kit completo) | test_alert_dispatcher.py | PBT | 100 |
| Property 13 (URL Cost Explorer) | test_alert_dispatcher.py | PBT | 100 |
| Property 14 (retry Slack) | test_alert_dispatcher.py | PBT | 100 |
| Property 15 (sem envio para lista vazia) | test_alert_dispatcher.py | Example | 1 |
| Property 16 (top accounts ordenado) | test_report_generator.py | PBT | 100 |
| Property 17 (top growing services) | test_report_generator.py | PBT | 100 |
| Property 18 (variação percentual) | test_report_generator.py | PBT | 100 |
| Property 19 (S3 key pattern) | test_report_generator.py | PBT | 100 |
| Property 20 (fallback config inválida) | test_config_loader.py | PBT | 100 |
| Property 21 (preservação config válida) | test_config_loader.py | PBT | 100 |

### Testes de Integração e Smoke

**Testes de Integração** (usando `moto` para AWS mocks):
- Coleta completa com múltiplas contas (mock Cost Explorer)
- Persistência e leitura round-trip no DynamoDB (moto DynamoDB)
- Upload de relatório ao S3 e recuperação (moto S3)
- Fluxo end-to-end: coleta → detecção → alerta (integração dos módulos)

**Testes Smoke** (verificações de configuração):
- EventBridge Scheduler: cron expressions corretas (11h UTC diário, 12h UTC segunda)
- IAM Role: permissions mínimas definidas
- Lambda: runtime Python 3.12, timeout 15 min, memória 512 MB
- S3 Bucket: versionamento habilitado, lifecycle 12 meses
- CloudWatch Log Group: retenção 30 dias

### Cobertura de Testes Esperada

- Módulos de lógica pura (anomaly_detector, report_generator, config_loader, alert_dispatcher/build): ≥ 95%
- Módulos de I/O com mocks (collector, history_store, alert_dispatcher/send): ≥ 80%
- Cobertura global do projeto: ≥ 85%
