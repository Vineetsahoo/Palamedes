with newest_scores as (
    select distinct on (event_id)
        event_id,
        event_time,
        score,
        is_alert,
        model_version
    from {{ source('ops', 'scores') }}
    where not is_shadow
    order by event_id, revision desc
),

hourly_tx as (
    select
        hour_start,
        count(*) as payment_count,
        sum(case when pay_currency is null or amount_paid is null then 1 else 0 end) as broken_field_count,
        sum(amount_paid) as total_amount_paid
    from {{ ref('stg_transactions') }}
    group by 1
),

hourly_scores as (
    select
        date_trunc('hour', event_time) as hour_start,
        count(*) as scored_count,
        sum(case when is_alert then 1 else 0 end) as alert_count,
        avg(case when is_alert then 1.0 else 0.0 end) as alert_rate
    from newest_scores
    group by 1
)

select
    hourly_tx.hour_start,
    hourly_tx.payment_count,
    hourly_tx.broken_field_count,
    hourly_tx.total_amount_paid,
    coalesce(hourly_scores.scored_count, 0) as scored_count,
    coalesce(hourly_scores.alert_count, 0) as alert_count,
    hourly_scores.alert_rate
from hourly_tx
left join hourly_scores
    on hourly_tx.hour_start = hourly_scores.hour_start
