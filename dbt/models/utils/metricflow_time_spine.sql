select cast(range as date) as date_day
from range(timestamp '2026-01-01', timestamp '2027-12-31', interval 1 day)
