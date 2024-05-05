# Code style

The aim is code that you can still understand in ten months. Tools enforce formatting, so reviews can look at meaning. Run `make format` before a commit and `make lint` to check.

## Rules for all code

1. Write the simplest version that passes the requirement. Do not add options nobody asked for.
2. Use names from the [glossary](PLAN.md#appendix-a-glossary). An incident is always `incident`, never `case`, `event` or `alarm`.
3. A function does one thing. If its description needs the word "and", split it.
4. Comments explain **why**. If a comment explains what the code does, rename something.
5. No commented-out code. Git remembers it.
6. No limits or addresses inside logic. Put them in `config/` with a comment about where the value came from.
7. Fail with a clear message at the edge. Do not hide errors.

## Python

| Topic | Rule |
|---|---|
| Version | One version, pinned in `.python-version` and used in every image |
| Format and lint | `ruff format` and `ruff check` |
| Types | `mypy --strict` on `palamedes/`. Public functions elsewhere have type hints. |
| Line length | 100 |
| Imports | Absolute. Standard library, then packages, then ours. |
| Data shapes | Frozen `dataclass` inside the library. `pydantic` only where data enters from outside. |
| Money | `Decimal`, never `float` |
| Time | Timezone-aware UTC. Names say which clock: `event_time`, `wall_time`. |
| Randomness | Pass in a `numpy.random.Generator`. Never use the global one. |
| Files and paths | `pathlib.Path` |

### The core library has no input or output

Nothing in `palamedes/` may import Kafka, a database driver, `requests`, `urllib` or `os.environ`, or call `datetime.now()`. A test fails if it does.

```python
# Good: pure, so the live service, the evaluation and the gate can share it
def alert_rate_ratio(alerts: int, payments: int, normal_rate: float) -> float | None:
    if payments == 0 or normal_rate == 0:
        return None          # unknown, which is different from zero
    return (alerts / payments) / normal_rate


# Bad: reads a database and a clock, so it cannot be replayed
def alert_rate_ratio() -> float:
    rows = db.query("select ...", datetime.now())
    ...
```

### Unknown values

Use `None` for "we do not know" and `0` for "we measured zero". Do not write `value or 0`, because it turns the first into the second. Check with `if value is None`.

### Errors

- Catch the narrowest error you can handle. Never write a bare `except:`.
- An invalid event is not an exception. It is data, and it goes to `tx.dlq` with a reason.
- Retry only network calls. Limit the attempts, wait longer each time, and log the final failure once.

### Services

Each service has the same shape, so that you can find your way in any of them:

```text
services/scorer/
  main.py          # reads settings, connects, runs the loop, stops cleanly
  handler.py       # one event in, results out; calls the core library
  settings.py      # environment variables, checked at start
  Dockerfile
```

A service must stop cleanly on `SIGTERM`: finish the current event, commit, close, exit with code 0.

## SQL and dbt

- Keywords and names in lower case. Snake case for names.
- One column per line in a long `select`. Never `select *` outside a staging model.
- Name columns with their meaning and unit: `amount_paid`, `window_start`, `lag_seconds`.
- Use `with` steps with real names, not `t1` and `t2`.
- Always pass values as parameters.
- dbt names: `stg_`, `int_`, `mart_`. Refer to other models with `ref()` and to raw tables with `source()`.
- Every model has a description, and its key has `unique` and `not_null` tests.

```sql
with newest_score as (
    select distinct on (event_id)
        event_id,
        event_time,
        is_alert
    from {{ source('ops', 'scores') }}
    order by event_id, revision desc
)

select
    date_trunc('hour', event_time) as hour_start,
    count(*) as payments,
    avg(is_alert::int) as alert_rate
from newest_score
group by 1
```

## YAML, Docker and Kubernetes

- Two spaces. Quote anything that could be read as something else, such as `"on"`, `"1.10"` and times.
- Pin images by version. Released images are pinned by digest.
- Every container has a memory limit, a health check and a non-root user.
- Every port in Compose starts with `127.0.0.1:`.
- Workflow steps have a `name`. Longer scripts go in `scripts/`, not inside YAML.

## Console: HTML, CSS and JavaScript

- Server-rendered templates. Use plain JavaScript and only for live updates.
- Use the right element: `button` for actions, `a` for navigation, `table` for tables.
- Colours, spacing and type come from the tokens in [Design system](DESIGN_SYSTEM.md#4-tokens).
- Class names say what a thing is: `.verdict-panel`, not `.red-box`.
- Keep template escaping on. Never use `| safe` or `innerHTML` with data.

## Logs

One JSON object per line, written to standard output:

```json
{"ts": "2027-02-03T18:20:11.412Z", "event_time": "2022-09-06T10:14:00Z", "service": "validator", "level": "WARN", "run_id": "r-20270203-01", "event_type": "event_rejected", "message": "Required field is missing", "field": "pay_currency"}
```

| Field | Meaning |
|---|---|
| `ts` | Real time |
| `event_time` | Simulated time, or `null` if it does not apply |
| `service` | Folder name of the service |
| `level` | `DEBUG`, `INFO`, `WARN` or `ERROR` |
| `run_id` | The same for one full run across all services |
| `event_type` | A fixed word in snake case, used for searching |
| `message` | A fixed sentence. Put changing values in their own fields. |

- `ERROR` means a person has to do something. A rejected event is a `WARN`.
- Do not write one line per payment. At 1,400 a second it fills the disk. Write counts per minute.
- Never log secrets, full events, or anything about an injection. Injector logs go to a separate file.

## Git

**Branches:** `<type>/<task>-<short-name>`, such as `feat/3.3-scorer`.

**Commits:** `<type>(<area>): <what it does>`, in the present tense, up to 72 characters.

```text
feat(scorer): score valid events and record the model version

Uses the shared feature code so live and offline scores match.

Task: 3.3
Requirement: F3
```

Types: `feat`, `fix`, `test`, `docs`, `refactor`, `chore`, `ci`.

**Pull requests:** one task each, ideally under 400 changed lines. The description says what changed, why, how it was checked and what was not checked.

## Review list

- [ ] Does it meet the "done when" line of its task?
- [ ] Would a wrong result be noticed by a test?
- [ ] Are unknown values kept apart from zero?
- [ ] Can each write be repeated safely?
- [ ] Is it clear which clock is used?
- [ ] Is the core library still free of input and output?
- [ ] Could this change hide an attack?
