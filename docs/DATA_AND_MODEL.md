# Data and model note

Which data each number comes from, and what it cannot show.

| Data | Where it comes from | Used for | Cannot show |
|---|---|---|---|
| Our simulator (`injector/`) | Made by this project | Checking rules, the console and the replay gate | How often anything happens in practice |
| AMLSim sample, 120,558 payments | IBM, on GitHub | Practice: loading and speed | Anything about single payments. It marks accounts, not payments. |
| HI-Small, about 5 million payments | IBM (AMLworld), synthetic | The case study test. **Practice days run. Test days not opened yet.** | Real bank behaviour |

## How HI-Small will be used

1. Check the fingerprint, the row count and the column names. Stop if one differs.
2. Take all payments as one network, as a company that serves many banks would see them.
3. Leave out every payment after 10 September 2022. That tail has 1,108 payments and most are laundering, which makes a test on it trivial ([arXiv 2605.18913](https://arxiv.org/abs/2605.18913)).
4. Split the rest by time: 60% to train, 20% to practise, 20% to test. The test part is opened once.
5. Replay IBM's own laundering patterns inside one normal hour. Squeezing them into an hour is our change.

The label `Is Laundering` trains the model, builds the hours and marks the answers. It is never evidence.

## The models

| Model | Trained on | Score | Status |
|---|---|---|---|
| `xgb-hi-small-v1.0` | 1,830 rows from our own generator (1,098 of them for training), not HI-Small. The name is misleading and older than this note. | F1 0.9955 on that small sample. Not comparable with any published result. | Used by tests |
| Network model | HI-Small, the first 60% of the payments | F1 0.46 on the practice days, with the alert limit chosen on those same days | Trained during the test on GitHub, not stored |
| Wrong-unit model | The same payments with amounts 100 times too large, on purpose | Not reported | The same |
