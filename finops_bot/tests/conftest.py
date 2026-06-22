"""
Shared Hypothesis strategies for FinOps Bot property-based tests.
"""
from hypothesis import strategies as st
from decimal import Decimal
from datetime import date


@st.composite
def cost_record_strategy(draw):
    from finops_bot.models import CostRecord
    return CostRecord(
        account_id=draw(st.from_regex(r'\d{12}', fullmatch=True)),
        account_name=draw(st.text(min_size=1, max_size=50).filter(lambda s: s.strip())),
        service_name=draw(st.sampled_from([
            "Amazon EC2", "Amazon S3", "Amazon RDS",
            "AWS Lambda", "Amazon CloudFront", "Amazon DynamoDB"
        ])),
        date=draw(st.dates(
            min_value=date(2024, 1, 1),
            max_value=date(2025, 12, 31)
        ).map(str)),
        cost_usd=draw(st.decimals(
            min_value=Decimal('0.0001'),
            max_value=Decimal('100000'),
            places=4,
            allow_nan=False,
            allow_infinity=False
        )),
        currency="USD",
        tags=draw(st.fixed_dictionaries({
            "environment": st.sampled_from(["DEV", "QA", "PRD"]),
            "team": st.text(min_size=1, max_size=30).filter(lambda s: s.strip()),
        })),
        collected_at=draw(
            st.datetimes(
                min_value=__import__('datetime').datetime(2024, 1, 1),
                max_value=__import__('datetime').datetime(2025, 12, 31)
            ).map(lambda d: d.strftime('%Y-%m-%dT%H:%M:%SZ'))
        )
    )


@st.composite
def threshold_config_strategy(draw):
    from finops_bot.models import ThresholdConfig, ExceptionRule
    warning = draw(st.floats(min_value=1.0, max_value=49.9, allow_nan=False, allow_infinity=False))
    critical = draw(st.floats(min_value=50.0, max_value=99.9, allow_nan=False, allow_infinity=False))
    emergency = draw(st.floats(min_value=100.0, max_value=500.0, allow_nan=False, allow_infinity=False))
    return ThresholdConfig(
        global_warning_pct=warning,
        global_critical_pct=critical,
        global_emergency_pct=emergency,
        per_account=draw(st.dictionaries(
            st.from_regex(r'\d{12}', fullmatch=True),
            st.floats(min_value=1.0, max_value=200.0, allow_nan=False, allow_infinity=False),
            max_size=5
        )),
        per_service=draw(st.dictionaries(
            st.sampled_from(["Amazon EC2", "Amazon S3", "Amazon RDS", "AWS Lambda"]),
            st.floats(min_value=1.0, max_value=200.0, allow_nan=False, allow_infinity=False),
            max_size=4
        )),
        per_account_service=draw(st.dictionaries(
            st.text(min_size=1, max_size=30).filter(lambda s: '#' in s or len(s) > 5),
            st.floats(min_value=1.0, max_value=200.0, allow_nan=False, allow_infinity=False),
            max_size=3
        )),
        exceptions=draw(st.lists(
            st.builds(
                ExceptionRule,
                account_id=st.from_regex(r'\d{12}', fullmatch=True),
                service_name=st.sampled_from(["Amazon EC2", "Amazon S3", "Amazon RDS"]),
                reason=st.text(min_size=1, max_size=100).filter(lambda s: s.strip())
            ),
            max_size=5
        ))
    )
