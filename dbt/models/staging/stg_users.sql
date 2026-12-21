select user_id, created_at as signup_at, cast(created_at as date) as signup_date, country, signup_platform
from {{ source('raw', 'app_users') }}
