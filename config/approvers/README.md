# People who may approve a rollback

One public key file for each person, made with `python scripts/keys.py <name>` on that person's own computer. Two of them have to sign before the scorer goes back to an older version.

This folder is empty on purpose. While it is empty, nobody can roll back, and Palamedes only proposes.

Adding a file here gives someone that right, so treat it like any other access change: in a pull request.
