select trial_id, user_id, plan, platform, started_at, ends_at, card_on_file
from {{ source('raw', 'app_trials') }}
