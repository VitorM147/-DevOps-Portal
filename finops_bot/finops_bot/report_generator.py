"""
ReportGenerator — consolidação semanal de custos.

Gera um WeeklyReport a partir de uma lista de CostRecord cobrindo
a semana atual e a semana anterior.
"""

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from finops_bot.models import (
    AccountSummary,
    CostRecord,
    OptimizationRecommendation,
    ServiceSummary,
    WeeklyReport,
)

logger = logging.getLogger(__name__)


def generate_weekly_report(
    history: list,           # list[CostRecord] — inclui semana atual E anterior
    current_week_start: str, # YYYY-MM-DD (segunda-feira da semana atual)
    current_week_end: str,   # YYYY-MM-DD (domingo da semana atual)
) -> WeeklyReport:
    """
    Consolida custos e gera WeeklyReport.

    Pipeline:
    1. Separar records da semana atual (current_week_start..current_week_end)
       e da semana anterior (7 dias antes de current_week_start)
    2. Calcular total_cost_usd = soma de todos os custos da semana atual
    3. Calcular previous_week_cost_usd = soma da semana anterior
    4. Calcular variation_pct = (total - prev) / prev * 100  (se prev > 0)
    5. Top 10 accounts: agrupar por account_id, somar custos, ordenar DESC, pegar [:10]
    6. Top 5 growing services: comparar semana atual vs anterior por service_name,
       calcular growth_pct = (current - prev) / prev * 100, ordenar DESC, pegar [:5]
    7. optimization_recommendations: lista vazia por ora
    8. Retornar WeeklyReport com report_date = hoje, generated_at = utcnow
    """
    # --- Parse week boundaries ---
    week_start_dt = datetime.strptime(current_week_start, "%Y-%m-%d").date()
    week_end_dt = datetime.strptime(current_week_end, "%Y-%m-%d").date()

    prev_week_start_dt = week_start_dt - timedelta(days=7)
    prev_week_end_dt = week_end_dt - timedelta(days=7)

    # --- 1. Partition records ---
    current_records: list[CostRecord] = []
    previous_records: list[CostRecord] = []

    for record in history:
        try:
            record_date = datetime.strptime(record.date, "%Y-%m-%d").date()
        except ValueError:
            logger.warning(
                '{"component": "ReportGenerator", "message": "skipping record with invalid date", "date": "%s"}',
                record.date,
            )
            continue

        if week_start_dt <= record_date <= week_end_dt:
            current_records.append(record)
        elif prev_week_start_dt <= record_date <= prev_week_end_dt:
            previous_records.append(record)

    # --- 2. Total costs ---
    total_cost_usd: Decimal = sum(
        (r.cost_usd for r in current_records), Decimal("0")
    )

    # --- 3. Previous week total ---
    previous_week_cost_usd: Decimal = sum(
        (r.cost_usd for r in previous_records), Decimal("0")
    )

    # --- 4. Variation % ---
    if previous_week_cost_usd > Decimal("0"):
        variation_pct = float(
            (total_cost_usd - previous_week_cost_usd) / previous_week_cost_usd * 100
        )
    else:
        variation_pct = 0.0

    # --- 5. Top 10 accounts ---
    account_costs: dict[str, Decimal] = {}
    account_names: dict[str, str] = {}

    for record in current_records:
        account_costs[record.account_id] = (
            account_costs.get(record.account_id, Decimal("0")) + record.cost_usd
        )
        account_names[record.account_id] = record.account_name

    sorted_accounts = sorted(
        account_costs.items(), key=lambda x: x[1], reverse=True
    )[:10]

    top_accounts = [
        AccountSummary(
            account_id=acc_id,
            account_name=account_names[acc_id],
            total_cost_usd=cost,
            rank=rank + 1,
        )
        for rank, (acc_id, cost) in enumerate(sorted_accounts)
    ]

    # --- 6. Top 5 growing services ---
    current_service_costs: dict[str, Decimal] = {}
    for record in current_records:
        current_service_costs[record.service_name] = (
            current_service_costs.get(record.service_name, Decimal("0")) + record.cost_usd
        )

    previous_service_costs: dict[str, Decimal] = {}
    for record in previous_records:
        previous_service_costs[record.service_name] = (
            previous_service_costs.get(record.service_name, Decimal("0")) + record.cost_usd
        )

    growing_services = []
    for service_name, current_cost in current_service_costs.items():
        prev_cost = previous_service_costs.get(service_name, Decimal("0"))
        if prev_cost > Decimal("0"):
            growth_pct = float(
                (current_cost - prev_cost) / prev_cost * 100
            )
            growing_services.append((service_name, current_cost, prev_cost, growth_pct))

    growing_services.sort(key=lambda x: x[3], reverse=True)
    top_growing = growing_services[:5]

    top_growing_services = [
        ServiceSummary(
            service_name=svc,
            current_week_cost_usd=curr,
            previous_week_cost_usd=prev,
            growth_pct=gpct,
            rank=rank + 1,
        )
        for rank, (svc, curr, prev, gpct) in enumerate(top_growing)
    ]

    # --- 7. Optimization recommendations (empty for now) ---
    optimization_recommendations: list[OptimizationRecommendation] = []

    # --- 8. Build report ---
    now_utc = datetime.now(tz=timezone.utc)
    report_date = now_utc.strftime("%Y-%m-%d")
    generated_at = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    return WeeklyReport(
        report_date=report_date,
        week_start=current_week_start,
        week_end=current_week_end,
        total_cost_usd=total_cost_usd,
        previous_week_cost_usd=previous_week_cost_usd,
        variation_pct=variation_pct,
        top_accounts=top_accounts,
        top_growing_services=top_growing_services,
        optimization_recommendations=optimization_recommendations,
        generated_at=generated_at,
    )
