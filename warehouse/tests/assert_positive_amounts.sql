-- Fail if any transaction has zero or negative amount_paid or amount_recv
select
    event_id,
    amount_paid,
    amount_recv
from {{ ref('stg_transactions') }}
where amount_paid is null
   or amount_paid <= 0
   or amount_recv is null
   or amount_recv <= 0
