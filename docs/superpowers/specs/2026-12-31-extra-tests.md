# Extra tests after the final result

*Saved on 31 December 2026, before any of these tests ran.*

The final test is done. Its method, its limits and its numbers do not change, whatever comes out here. These tests answer questions that a reviewer would ask. Every result is reported, good or bad.

All of them use the same code, features, model settings and limits as the final test. Nothing is tuned.

| Test | Question | Data |
|---|---|---|
| Seeds | Was seed 7 lucky? | HI-Small, the same final days, seeds 8 to 12. The seed changes the model, the chosen hours and the random draws. |
| Second data set | Does it hold on other data? | LI-Small from the same IBM work, with less laundering. Never opened before. |
| Busy accounts | Do honest customers of one busy account look like an attack? | HI-Small, the 32 quiet hours, seed 7 |
| Adapting attackers | What if the attacker shares fewer accounts? | HI-Small, the same attack hours, seed 7 |

Seeds, busy accounts and adapting attackers use days that the final test already opened. Only LI-Small is new data.

## Seeds and second data set

Same measures as the final test. We report every seed, and the lowest and highest. LI-Small is read against the same three pass marks at 50 extra alerts. With fewer than 30 attack hours or 5 patterns we call the LI-Small result too small to judge.

## Busy accounts

In each quiet hour we take up to 10 of the busiest accounts. For each, 2, 3, 5, 10 or 20 of its ordinary payments become alerts. Two cases:

- **Only the new version** flags them. Looking twice should remove them.
- **Both versions** flag them, such as customers of a shop on a sales day. Looking twice cannot remove them.

Every warning is wrong. **We expect looking twice to fail in the second case** once about 5 alerts share an account.

## Adapting attackers

Each attack keeps its payments, amounts and times, but uses new accounts. At most 10, 5, 3, 2 or 1 payments in a row may share accounts. As a control, the whole attack also moves to new accounts without being split. The model scores the changed payments again, because fewer payments per account can also hide them from the model.

We count the attempts in which the model still raises at least 5 alerts, and how many of those each method reports with 50 extra false alerts. **We expect linked alerts to fail** when only 1 or 2 payments share accounts.
