-- One row per paid subscription per month it was active at the start of. churned_in_month
-- is true if it ended before the next month started.
with months as (
    select cast(range as date) as month_start
    from range(cast('{{ var("data_start") }}' as timestamp), cast('{{ var("as_of") }}' as timestamp), interval 1 month)
)
select
    s.subscription_id || '-' || cast(m.month_start as varchar) as subscription_month_key,
    m.month_start, s.subscription_id, s.rail, s.plan,
    s.ended_at is not null and s.ended_at < m.month_start + interval 1 month as churned_in_month,
    m.month_start + interval 1 month <= cast('{{ var("as_of") }}' as timestamp) as is_complete_month
from (select cast(date_trunc('month', month_start) as date) as month_start from months) m
join {{ ref('fct_subscriptions') }} s
  on s.started_at < m.month_start and (s.ended_at is null or s.ended_at > m.month_start)
