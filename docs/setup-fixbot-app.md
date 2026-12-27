# Setting up the Fix Bot GitHub App (Task 17.2)

1. Register a private GitHub App using `scripts/github-app-manifest.json`.
   - Granted permissions: **Contents (Read & write)**, **Pull requests (Read & write)**, **Metadata (Read-only)**.
   - Denied permissions: **Workflows**, **Administration**, **Deployments**, **Environments** (enforces N9: the bot cannot merge, deploy, or edit workflows).
2. Install the App only on your `palamedes` repository.
3. Create an **installation access token** for the App and store it in `.env` as `FIXBOT_APP_KEY` (locally) or as a GitHub Secret in `palamedes`.
   - The bot sends this value to GitHub as its token. It refuses to start with the App's private key, because that key must never leave the machine that creates tokens.
   - GitHub ends an installation token after one hour. The bot does not renew it yet, so replace it and restart `fixbot` before a live test.
4. Ensure branch protection on `main` requires the `replay-gate` and `ci` checks and forbids force pushes.
