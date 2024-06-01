# Setting up Jira Service Management Alerts (Task 10.2)

Palamedes routes incident alerts to Jira Service Management (the official successor to Opsgenie, which stopped accepting new sign-ups and is scheduled for shutdown).

1. Create a free Jira Service Management site (includes up to 3 agents, schedules, and escalation rules).
2. Create two teams:
   - `fraud`: P1 alerts (`attack`, `*_and_possible_attack`), escalates to second contact after **5 minutes**.
   - `data`: P2 alerts (`pipeline_fault`, `bad_release`), escalates to second contact after **15 minutes**.
3. Create an API integration (`GenieKey`) and set `JSM_API_KEY` and `JSM_BASE_URL` in `.env` (never commit `.env`).
4. For local tests without spending free alert quota, run `e2e/fake_alerts/server.py`.
