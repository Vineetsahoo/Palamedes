with source_tx as (
    select
        event_id,
        event_time,
        date_trunc('hour', event_time) as hour_start,
        from_bank,
        from_account,
        to_bank,
        to_account,
        amount_paid::numeric(20, 2) as amount_paid,
        pay_currency,
        amount_recv::numeric(20, 2) as amount_recv,
        recv_currency,
        pay_format,
        loaded_at
    from {{ source('raw', 'transactions') }}
)

select
    event_id,
    event_time,
    hour_start,
    from_bank,
    from_account,
    to_bank,
    to_account,
    amount_paid,
    pay_currency,
    amount_recv,
    recv_currency,
    pay_format,
    loaded_at
from source_tx
