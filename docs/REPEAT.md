# Repeat it yourself

Everything here runs without Docker. Plan for under 2 GB of memory and about 1 GB of disk.

## 1. Set up

```sh
make setup
.venv/bin/pip install -e '.[sign]'
```

If the signing package does not load on your Python, use Python 3.14 for `evaluation.tamper` only.

## 2. Tests that need no download

```sh
.venv/bin/python -m evaluation.simulated    # second look, before and after
.venv/bin/python -m evaluation.tamper       # five tamper attacks
.venv/bin/python -m evaluation.bb84         # quantum key teaching demo
```

The first one gives exactly the saved file. The second gives the same counts, and different times.

## 3. The test on IBM's data

1. Read the [licence](https://github.com/IBM/AML-Data) and download `HI-Small_Trans.csv` and `HI-Small_Patterns.txt`.
2. Put both in `data/`. Git ignores that folder.
3. Cut the five banks:

   ```sh
   .venv/bin/python -m evaluation.five_banks data/HI-Small_Trans.csv
   ```

4. Run the practice days. This also fixes the settings:

   ```sh
   .venv/bin/python -m evaluation.hidden_attack practice
   ```

5. Commit `evaluation/results/settings.json`. Then run the test days **once**:

   ```sh
   .venv/bin/python -m evaluation.hidden_attack test --final
   ```

The last command refuses to run twice, and refuses to run before step 4.
