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

**On GitHub, with nothing on your computer:** open Actions, choose `hi-small`, press Run workflow and pick `practice`. The results are at the bottom of the run page.

**On your computer:**

1. Read the [licence](https://github.com/IBM/AML-Data).
2. Download and check the two files. They go to `data/`, which Git ignores:

   ```sh
   .venv/bin/python scripts/fetch_hi_small.py
   ```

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

On GitHub, step 5 is the same workflow with `test`. The last command refuses to run twice, and refuses to run before step 4.
