# Repeat it yourself

Everything here runs without Docker. Part 2 needs under 2 GB of memory. Part 3 needs about 4 GB of memory and 1 GB of disk.

## 1. Set up

```sh
make setup
.venv/bin/pip install -e '.[sign]'
```

If the signing package does not load on your Python, use Python 3.14 for `evaluation.tamper` and `evaluation.quantum_safe` only.

## 2. Tests that need no download

```sh
.venv/bin/python -m evaluation.simulated    # second look, before and after
.venv/bin/python -m evaluation.tamper       # five tamper attacks
.venv/bin/python -m evaluation.quantum_safe # what happens when a signature method breaks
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

3. Run the practice days. This also fixes the settings. It takes about 10 minutes and 4 GB of memory:

   ```sh
   .venv/bin/python -m evaluation.network practice
   ```

4. Commit `evaluation/results/network_settings.json`. Then run the test days **once**:

   ```sh
   .venv/bin/python -m evaluation.network test --final
   ```

On GitHub, step 4 is the same workflow with `test`. The last command refuses to run twice, and refuses to run before step 3.

## 4. The extra tests

On GitHub, choose `seeds`, `li-small` or `stress` in the same workflow. On your computer:

```sh
.venv/bin/python -m evaluation.extra seed --seed 8
.venv/bin/python -m evaluation.extra stress
.venv/bin/python scripts/fetch_hi_small.py LI-Small   # another download
.venv/bin/python -m evaluation.extra li-small
```

Each one takes 15 to 40 minutes. A test whose result file exists does not run again, so use `--out` with a new folder that holds a copy of `network_settings.json`.

## 5. The case study and the website

```sh
make case-study   # site/palamedes-case-study.pdf
make site         # dist/
```

Both read their numbers from `evaluation/results`.
