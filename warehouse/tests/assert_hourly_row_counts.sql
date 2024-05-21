-- Fail if any active hour drops to zero payments unexpectedly
select
    hour_start,
    payment_count
from {{ ref('mart_hourly_health') }}
where payment_count <= 0
