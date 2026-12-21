-- One row per user, day and platform with any signed-in product event. Web from the web
-- tracker, iOS and Android from the app SDK through identity_map (see stg_product_events).
select
    user_id || '-' || cast(cast(event_time as date) as varchar) || '-' || platform as activity_key,
    user_id,
    cast(event_time as date) as activity_date,
    platform,
    count(*) as events
from {{ ref('stg_product_events') }}
group by all
