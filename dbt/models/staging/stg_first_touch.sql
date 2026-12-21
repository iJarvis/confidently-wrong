select user_id, channel as first_touch_channel, campaign as first_touch_campaign, touched_at as first_touch_at
from {{ source('raw', 'attribution_touches') }}
where user_id is not null
qualify row_number() over (partition by user_id order by touched_at) = 1
