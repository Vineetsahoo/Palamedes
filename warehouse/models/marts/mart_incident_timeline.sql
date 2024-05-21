with incidents as (
    select
        incident_id,
        opened_at,
        closed_at,
        trigger,
        verdict,
        stage,
        confidence,
        reasons,
        failing_steps,
        feedback
    from {{ source('ops', 'incidents') }}
),

recent_releases as (
    select
        incidents.incident_id,
        count(releases.release_id) as releases_before_2h
    from incidents
    left join {{ source('ops', 'releases') }} as releases
        on releases.released_at between incidents.opened_at - interval '2 hours' and incidents.opened_at
    group by 1
)

select
    incidents.incident_id,
    incidents.opened_at,
    incidents.closed_at,
    incidents.trigger,
    incidents.verdict,
    incidents.stage,
    incidents.confidence,
    incidents.reasons,
    incidents.failing_steps,
    incidents.feedback,
    coalesce(recent_releases.releases_before_2h, 0) as releases_before_2h
from incidents
left join recent_releases
    on incidents.incident_id = recent_releases.incident_id
