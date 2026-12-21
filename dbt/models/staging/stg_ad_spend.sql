select date, country, ad_platform,
       case ad_platform when 'google_search' then 'paid_search' when 'meta' then 'paid_social' end as channel,
       campaign, impressions, clicks, spend_usd
from {{ source('raw', 'ad_spend_daily') }}
