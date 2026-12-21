select
    user_id || '-' || cast(week_start as varchar) as activity_week_key,
    user_id, week_start, active_days, platforms
from (
    select user_id, cast(date_trunc('week', activity_date) as date) as week_start,
           count(distinct activity_date) as active_days,
           string_agg(distinct platform, ',' order by platform) as platforms
    from {{ ref('fct_activity_daily') }}
    group by all
)
