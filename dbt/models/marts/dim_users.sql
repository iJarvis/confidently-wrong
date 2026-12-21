select u.user_id, u.signup_at, u.signup_date, u.country, u.signup_platform,
       coalesce(f.first_touch_channel, 'unknown') as first_touch_channel, f.first_touch_campaign
from {{ ref('stg_users') }} u
left join {{ ref('stg_first_touch') }} f using (user_id)
