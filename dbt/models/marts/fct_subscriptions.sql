-- One row per paid subscription on any rail. Trials that never paid are not subscriptions.
select
    p.subscription_id, p.rail,
    any_value(p.user_id) as user_id,
    any_value(p.plan) as plan,
    {{ plan_price('any_value(p.plan)') }} as monthly_price_usd,
    min(p.period_start) as started_at,
    s.ended_at
from {{ ref('stg_payments') }} p
left join {{ ref('stg_subscription_status') }} s using (subscription_id, rail)
group by p.subscription_id, p.rail, s.ended_at
