select payment_id, rail, subscription_id, user_id, plan, charged_at, cast(charged_at as date) as charged_date,
       period_start, period_end, gross_usd, discount_usd, tax_usd, net_usd
from {{ ref('stg_payments') }}
