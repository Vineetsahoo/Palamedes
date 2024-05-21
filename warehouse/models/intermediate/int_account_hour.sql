with outgoing as (
    select
        from_account as account_id,
        hour_start,
        count(*) as out_count,
        coalesce(sum(amount_paid), 0) as out_amount,
        count(distinct to_account) as out_unique_counterparties
    from {{ ref('stg_transactions') }}
    group by 1, 2
),

incoming as (
    select
        to_account as account_id,
        hour_start,
        count(*) as in_count,
        coalesce(sum(amount_recv), 0) as in_amount,
        count(distinct from_account) as in_unique_counterparties
    from {{ ref('stg_transactions') }}
    group by 1, 2
),

combined_keys as (
    select account_id, hour_start from outgoing
    union
    select account_id, hour_start from incoming
)

select
    md5(combined_keys.account_id || '|' || combined_keys.hour_start::text) as account_hour_key,
    combined_keys.account_id,
    combined_keys.hour_start,
    coalesce(outgoing.out_count, 0) as out_count,
    coalesce(outgoing.out_amount, 0) as out_amount,
    coalesce(outgoing.out_unique_counterparties, 0) as out_unique_counterparties,
    coalesce(incoming.in_count, 0) as in_count,
    coalesce(incoming.in_amount, 0) as in_amount,
    coalesce(incoming.in_unique_counterparties, 0) as in_unique_counterparties
from combined_keys
left join outgoing
    on combined_keys.account_id = outgoing.account_id
    and combined_keys.hour_start = outgoing.hour_start
left join incoming
    on combined_keys.account_id = incoming.account_id
    and combined_keys.hour_start = incoming.hour_start
