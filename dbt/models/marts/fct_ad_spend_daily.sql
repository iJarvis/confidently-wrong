select country || '-' || ad_platform || '-' || cast(date as varchar) as ad_day_key, *
from {{ ref('stg_ad_spend') }}
