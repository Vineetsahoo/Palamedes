# Setting up the Fix Bot GitHub App (Task 17.2)

1. Register a private GitHub App using `scripts/github-app-manifest.json`.
   - Granted permissions: **Contents (Read & write)**, **Pull requests (Read & write)**, **Metadata (Read-only)**.
   - Denied permissions: **Workflows**, **Administration**, **Deployments**, **Environments** (enforces N9: the bot cannot merge, deploy, or edit workflows).
2. Install the App only on your `palamedes` repository.
3. Store the generated private key in `.env` as `FIXBOT_APP_KEY` (locally) or as a GitHub Secret in `palamedes`.
4. Ensure branch protection on `main` requires the `replay-gate` and `ci` checks and forbids force pushes.
