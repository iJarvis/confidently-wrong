-- Every signed-in product event, resolved to a user id. Web activity comes from the web tracker
-- only: since the tracker migration the web app also loads the app SDK, which records most web
-- sessions a second time in events_mobile under device ids that are not in identity_map
-- (issue.overlapping_trackers). Those platform = 'web' rows are dropped here.
select user_id, event_name, event_time, 'web' as platform, 'web_tracker' as tracker
from {{ source('raw', 'events_web') }}
where user_id is not null and event_name <> 'page_viewed'
union all
select m.user_id, e.event_name, e.event_time, e.platform, 'app_sdk' as tracker
from {{ source('raw', 'events_mobile') }} e
join {{ source('raw', 'identity_map') }} m using (device_id)
where e.platform <> 'web'
