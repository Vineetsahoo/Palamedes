# Security

What must be protected, how, and what to do when something goes wrong. Palamedes is a research project on synthetic data. It is **not** a compliance product and must not be used to make decisions about real customers.

## What we protect

| Asset | What could go wrong | Main protection |
|---|---|---|
| Your laptop | A stranger's code runs on it through a GitHub runner | The runner serves only the private repository |
| Tokens and passwords | They leak through Git, logs or a pull request | Secret scan, small permissions, GitHub secrets |
| The replay gate | Someone weakens it so that a bad fix passes | Protected files, required check, human approval |
| Attack evidence | A repair or a planted log line hides an attack | Verdict rules, the gate's attack check, no raw log text in decisions |
| The evaluation | The answers leak into the evidence | A separate `truth` schema and separate database users |

## Trust boundaries

```mermaid
flowchart LR
    subgraph Untrusted
        A[Pull requests from other people]
        B[Log text and event fields]
    end
    subgraph GitHub
        C[Public repository checks<br/>no secrets]
        D[Approval step]
    end
    subgraph Laptop
        E[Private runner]
        F[Services, database, console]
    end
    A --> C --> D --> E --> F
    B --> F
```

Anything that crosses from left to right is checked as untrusted input.

## Rules

### Data

1. Use only public synthetic data. Never add real payment records, not even for a quick test.
2. Do not upload the dataset. Link to its source and follow its licence.
3. The label `Is Laundering` never enters Kafka, logs or any live table. A contract test checks this.

### Secrets

1. Local secrets live in `.env`, which Git ignores. Workflow secrets live in GitHub.
2. Commit only `.env.example`, with names and no values.
3. Never print a secret, not even partly. Do not pass one on a command line, because other programs can read it there.
4. A secret scan runs before each commit and in `ci.yml`.

| Secret | Used by | Allowed to |
|---|---|---|
| Database passwords, one per user | Each service | Only what its role in [Database](DATABASE.md#who-may-do-what) allows |
| `JSM_API_KEY` | Notifier | Create, read and close alerts |
| Deploy token | `promote.yml` | Send one event to `palamedes-deploy` |
| Fix bot app key | Fix bot (version 3) | Create branches and pull requests in `palamedes` |

### GitHub Actions

1. Start every workflow with `permissions: contents: read`. Add more only to the job that needs it.
2. Pin third-party actions to a full commit hash, not a tag.
3. Never use `pull_request_target` to run code from a pull request.
4. Never paste `${{ github.event... }}` text into a `run:` line. Pass it through `env:` and quote it.
5. Protect `main`: pull request needed, required checks, no force push.
6. The `production` environment needs your approval.

### Network

1. Bind every port to `127.0.0.1`, including PostgreSQL, Kafka, Elasticsearch, Kibana and the console.
2. The console has no login in version 1. Do not put it on the internet or behind a tunnel. The public website is a separate build of plain files without it (`scripts/build_site.py`, `tests/unit/test_public_site.py`).
3. Containers run as a non-root user without Linux privileges and with a read-only file system. The console is the one exception: it writes exported replay packs.
4. The console answers only to `127.0.0.1` and `localhost`, refuses changes sent by other websites, and allows only its own scripts (`tests/unit/test_console_security.py`).
5. Services switch to the `palamedes_app` database role when they connect, so they cannot read the `truth` schema or change tables.

### Untrusted text

Log lines and event fields can be written by an attacker. Published work has shown that misleading text in logs can steer an automated operations agent ([arXiv:2508.06394](https://arxiv.org/abs/2508.06394)).

1. The classifier reads numbers and fixed field names. It never reads log text.
2. The console escapes all text. Never mark a value as safe HTML.
3. All SQL uses parameters. Never build a query by joining strings.
4. Links in the console are built from known addresses and IDs, not from event content.

### Signed evidence

A record may be checked years later, when today's signatures could be forged. `palamedes/seal.py` signs each record three times: Ed25519 (elliptic curves), ML-DSA-65 (lattices) and SLH-DSA-SHA2-192f (hash functions only). All three must be valid, so a forger has to break three different kinds of mathematics. The reason for the third is in [results](results-v5.md#when-a-signature-method-breaks).

| Attack | Protection | Tested |
|---|---|---|
| Edit, delete or swap a record | Each record holds the fingerprint of the one before it | Yes |
| Approve a fix with one stolen key | Two different, known people must sign the same fix | Yes |
| Replace the model file | The file is signed and checked before loading | Yes, in the library. The scorer does not call it yet. |
| Cut off the newest records | Publish the last fingerprint outside the system, such as in a release note | Yes, and it cannot be seen without that |
| Copy an auditor's package now and read it later | Locked with ML-KEM-1024 and P-384 together (`palamedes/envelope.py`) | Yes |
| Record traffic between services now and read it later | Nothing yet. Everything runs on one computer. | No |
| Send the scorer a false order through Kafka | The scorer checks both signatures, the release and both versions itself | Yes |
| Swap the fix after a person has read it | `approve_fix.py` signs only the fix that it showed | Yes |

1. Private keys stay in `.keys/`, which Git ignores. Never print or commit one.
2. A signature is bound to its use, so an approval cannot pass as a record.
3. The numbers are in [version 4](results-v4.md) and [version 5](results-v5.md) results.
4. The repair service holds the seal key and no person's key, so it can never approve. Only it can read the private seal key.
5. `pqcrypto` is young and has had no audit that we know of. It can stop a good signature from being accepted, but it cannot make a forgery easier, because the other two must be valid as well. It does see one private key, so its version is pinned.
6. `config/approvers` is empty. While it is, nobody can roll back. Two files for one person would defeat the rule, so check every change to that folder.

### Cryptography in this project

| Where | Method | Quantum risk |
|---|---|---|
| Sealed records, approvals, model files | Ed25519, ML-DSA-65 and SLH-DSA together, SHA-256 | Low: two of the three are built to resist it |
| Package for an auditor | HPKE with ML-KEM-1024 and P-384, AES-256-GCM | Low: ML-KEM is built to resist it |
| Duplicate check and account routing | SHA-256 | Low, and not a security feature |
| Calls to Jira and GitHub | TLS, set by their servers | Depends on them |
| Kafka and PostgreSQL on the laptop | None. They listen on `127.0.0.1` only. | Not exposed |

### Using an LLM

An LLM may do one optional thing in the product: turn a finished evidence record into a readable summary (F26). It must not choose the cause, write a fix, run commands or read raw logs. Coding agents that work on this repository follow [AGENTS.md](AGENTS.md).

### The fix bot

| It may | It must never |
|---|---|
| Create a branch and a pull request | Merge, approve or deploy |
| Edit files in `adapters/`, `config/` and `warehouse/models/` | Edit workflows, tests, packs, the gate or its own code |
| Read the evidence record | Read `truth`, replay packs or the injector recipe |
| Use templates H1 to H7 | Raise the alert limit, drop failing rows or block accounts |

The allowed paths are checked twice: in the bot and again inside the gate. The gate applies this rule to pull requests from a bot and to branches that start with `fix/`. Every other pull request still has to pass the other four checks.

### Alerts

Send the verdict, the names of the reasons and the link. Never send accounts, amounts or names to Jira.

## Public or private

This repository is **private** today, but the release design was written for a public one. Decide before task 7.1.

| | Public (recommended) | Private on a free plan |
|---|---|---|
| Approval step before release | Available | Required reviewers are not available |
| GitHub machine | 4 CPUs, 16 GB of memory | 2 CPUs, 8 GB of memory |
| Workflow minutes | Free on standard machines | A monthly limit |
| Who can read the code | Everyone | People you invite |

Source: GitHub's pages on [runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) and [environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments), checked in December 2026.

If it stays private, replace the approval step with a workflow that you start by hand (`workflow_dispatch`), and expect the replay gate to need a smaller profile.

Before making it public, scan the whole Git history for secrets. Deleting a file does not remove it from history.

## If something goes wrong

| Event | First step | Then |
|---|---|---|
| A secret was committed | Revoke it at its provider, right away | Make a new one, then clean the history. Cleaning alone is not enough. |
| Unknown workflow run | Disable Actions for the repository | Revoke tokens, read the audit log, check recent commits |
| The runner did something strange | Stop the runner service | Remove it from GitHub, inspect the machine, install it again |
| A fix that hides an attack was merged | Roll back the release | Save the incident as a replay pack so the gate catches it next time |

## Check before every release

- [x] The secret scan is clean, including history (`scripts/secret_scan.py` + `scripts/release_check.py`)
- [x] Dependencies have no known high or critical problems, or the exception is written down

  Checked with `pip-audit` on 27 December 2026. One finding: `pillow` 13.0.0 (CVE-2026-137940), which has no fixed version yet. Only the optional `viz` group installs it, through `matplotlib`. The problem needs `ImageMath` and a crafted image; no Palamedes code uses `ImageMath` or opens images from other people. Check again before each release.
- [x] Every action is pinned to a full commit hash (`scripts/release_check.py`)
- [x] No service listens on `0.0.0.0` (`verify_localhost_bindings`)
- [x] The database permission tests pass (`tests/db/test_migrations_and_roles.py`)
- [x] The label contract test passes (`tests/contract/test_contracts.py`)
- [x] From version 3: the fix bot fails when it tries to merge, deploy or edit a workflow (`tests/unit/test_deploy_chaos_fixbot_release.py`)

## Reporting a problem

Use "Report a vulnerability" in the repository's Security tab, once the owner has turned on private reporting. Please do not open a public issue for a security problem.
