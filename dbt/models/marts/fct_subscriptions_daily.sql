-- One row per paid subscription per day it was paying at the end of the day (23:59:59).
with days as (
    select cast(range as date) as date
    from range(cast('{{ var("data_start") }}' as timestamp), cast('{{ var("as_of") }}' as timestamp), interval 1 day)
)
select
    s.subscription_id || '-' || cast(d.date as varchar) as subscription_day_key,
    d.date, s.subscription_id, s.user_id, s.rail, s.plan,
    true as is_paying_subscriber,
    s.monthly_price_usd as mrr_usd
from days d
join {{ ref('fct_subscriptions') }} s
  on s.started_at <= d.date + interval 1 day - interval 1 second
 and (s.ended_at is null or s.ended_at > d.date + interval 1 day - interval 1 second)
