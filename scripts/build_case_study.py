"""Make the case study PDF from its template and the result files.

    python scripts/build_case_study.py

Every measured number is read from evaluation/results. The PDF is printed by the same Chromium
that the browser tests use.
"""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import math
import random
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.build_site import page_data, percent, read_rows

OUTPUT = ROOT / "site/palamedes-case-study.pdf"
MARK = ROOT / "docs/case-study/built-from.txt"  # a test compares it, so the PDF cannot go stale
DATE = "1 January 2027"
METHODS = [
    ("Old rule", "Ten accounts hold at least 30% of all alerts"),
    ("Old rule with its best limit", "The same, with the limit that did best on the practice days"),
    ("Look twice, then the old rule", "Remove the new version's own alerts, then use the 30% rule"),
    ("Score mapping, then the old rule", "Undo the change in alert numbers, then use the 30% rule"),
    (
        "Look twice, top ten against chance",
        "Remove, then compare the top ten accounts with calm days",
    ),
    ("Linked alerts, one look", "Compare linked alerts with calm days, without removing any"),
    ("Score mapping, linked alerts", "Undo the change in alert numbers, then check linked alerts"),
    ("Look twice, linked alerts (ours)", "Remove, then check linked alerts. This is the repair."),
]
LEVELS = (0, 10, 25, 50, 100, 200, 400)
ATTACKS = {
    "edit": "Change a number in an old record",
    "delete": "Delete a record from the middle",
    "swap": "Swap two records",
    "approve": "Approve a repair with one stolen key",
    "model": "Replace the model file",
}
BROKEN = {
    "": "None of them",
    "ed25519": "Elliptic curves",
    "ed25519 ml-dsa-65": "Elliptic curves and lattices",
    "ed25519 ml-dsa-65 slh-dsa-sha2-192f": "All three",
}
SITUATIONS = {
    "bad_release_during_attack": "Bad release during an attack",
    "bad_release": "Bad release, no attack",
    "attack": "Attack, no release",
    "harmless_release_during_attack": "Harmless release during an attack",
    "calm": "Nothing happens",
}
# Published by IBM's researchers: arXiv 2402.08593 (table) and arXiv 2306.16424 (table 2).
IBM_WITHOUT_GRAPH, IBM_WITH_GRAPH = 19.75, 63.23


def dots(attack: int, other: int, seed: int = 4) -> Markup:
    """Spread the alerts of one hour over a square. The places mean nothing."""
    rng = random.Random(seed)
    places: list[tuple[float, float]] = []
    while len(places) < 63:
        x, y = rng.uniform(8, 192), rng.uniform(8, 132)
        if all(math.dist((x, y), p) > 13 for p in places):
            places.append((x, y))
    circles = "".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.6" fill="{"#c8151c" if i < attack else "#6b6b6b"}"/>'
        for i, (x, y) in enumerate(places[: attack + other])
    )
    return Markup(f'<svg viewBox="0 0 200 140" aria-hidden="true">{circles}</svg>')


def bar(name: str, value: float, shown: str, ours: bool = False) -> dict[str, Any]:
    return {"name": name, "width": round(value, 1), "shown": shown, "ours": ours}


def case_study_data() -> dict[str, Any]:
    data = page_data()
    network = data["network"]
    tries = [
        r
        for r in network["hours"]
        if r["case"] == "attack" and r["release"] in ("missed", "wrong_unit")
    ]
    kinds = []
    for kind in {r["kind"] for r in tries}:
        mine = [r for r in tries if r["kind"] == kind]
        seen = sum(r["release"] != "missed" for r in mine)
        name = kind.capitalize().replace("-", " ")
        kinds.append(bar(name, 100 * seen / len(mine), f"{seen} of {len(mine)}"))
    example = next(
        r
        for r in network["hours"]
        if (r["pattern"], r["hour"], r["extra"]) == ("344.0", "08-20", "50")
    )
    summary = {
        (r["method"], int(r["extra"])): r
        for r in read_rows("network_test.csv")
        if r["release"] == "loose_limit"
    }
    wrong_unit = {
        r["method"]: percent(r["reported"])
        for r in read_rows("network_test.csv")
        if r["release"] == "wrong_unit"
    }

    def shares(method: str, extra: int) -> list[int]:
        row = summary[method, extra]
        return [percent(row["reported"]), percent(row["wrong_warnings"])]

    three = ("today", "linked", "twice_linked")
    ours, linked = summary["twice_linked", 50], summary["linked", 400]
    tamper = json.loads((ROOT / "evaluation/results/tamper.json").read_text(encoding="utf-8"))
    found = int(float(example["found_now"]))
    left = int(float(example["n_kept"]))
    seen_share = network["attack_hours"] / network["attack_attempts"]
    return data | {
        "date": DATE,
        "pages": {},
        "method_table": METHODS,
        "final_three": [shares(m, 50)[0] for m in three],
        "busy_rows": [
            {"name": f"{b['size']} alerts", "first": b["new_only"], "second": b["both"]}
            for b in data["extra"]["busy"]
        ],
        "main_table": [
            {"name": name, "values": shares(m, 50) + shares(m, 400), "ours": m == "twice_linked"}
            for m, name in zip(
                three,
                ("Old rule", "Linked alerts, one look", "Look twice, then linked alerts (ours)"),
                strict=True,
            )
        ],
        "every_level": [
            {"extra": x, "values": [shares(m, x)[part] for part in (0, 1) for m in three]}
            for x in LEVELS
        ],
        "wrong_unit": {"old": wrong_unit["today"], "new": wrong_unit["twice_linked"]},
        "morning": [
            {"time": "09:00", "normal": 7, "attack": 0, "false": 0},
            {"time": "10:00", "normal": 7, "attack": 12, "false": 0},
            {"time": "11:00", "normal": 7, "attack": 12, "false": 100},
            {"time": "12:00", "normal": 7, "attack": 12, "false": 100},
        ],
        "before": dots(found, int(float(example["n_all"])) - found),
        "after": dots(found, left - found),
        "hour": {
            "n_all": int(float(example["n_all"])),
            "n_kept": left,
            "linked": int(float(example["linked_kept"])),
            "share": percent(example["share_all"]),
        },
        "one_look": {
            "at_400": percent(linked["reported"]),
            "wrong_400": percent(linked["wrong_warnings"]),
        },
        "tampering": [
            {
                "name": name,
                "off": tamper["accepted_seal_off"][key],
                "on": tamper["accepted_seal_on"][key],
            }
            for key, name in ATTACKS.items()
        ],
        "seal_ms": round(tamper["cost"]["seal_ms"], 2),
        "signature_bytes": sum(tamper["cost"]["signature_bytes"].values()),
        "check_ms": round(tamper["cost"]["check_ms"], 1),
        "broken": [
            {"name": BROKEN[" ".join(row["broken"])], **row["accepted"]}
            for row in data["quantum"]["false_records_accepted"]
            if " ".join(row["broken"]) in BROKEN
        ],
        "live_rows": [s | {"name": SITUATIONS[s["key"]]} for s in data["live"]["situations"]],
        "pie": round(2 * math.pi * 50 * seen_share, 1),
        "seen_share": percent(round(seen_share, 4)),
        "kinds": sorted(kinds, key=lambda k: (-k["width"], k["name"])),
        "always": ours["patterns_always_reported"],
        "range_low": percent(ours["patterns_low"]),
        "range_high": percent(ours["patterns_high"]),
        "wrong_high": percent(ours["wrong_high"]),
        "scores": [
            bar("IBM, no graph features", IBM_WITHOUT_GRAPH, f"{IBM_WITHOUT_GRAPH}"),
            bar(
                "Ours, normal days only",
                network["test_f1"] * 100,
                f"{network['test_f1'] * 100:.2f}",
                True,
            ),
            bar(
                "Ours, with the last days",
                network["test_with_last_days_f1"] * 100,
                f"{network['test_with_last_days_f1'] * 100:.2f}",
                True,
            ),
            bar("IBM, with graph features", IBM_WITH_GRAPH, f"{IBM_WITH_GRAPH}"),
        ],
    }


def render(pages: dict[str, int] | None = None) -> str:
    env = Environment(
        loader=FileSystemLoader([ROOT / "docs/case-study", ROOT / "console/templates"]),
        autoescape=select_autoescape(),
        undefined=StrictUndefined,
    )
    return env.get_template("template.html").render(**(case_study_data() | {"pages": pages or {}}))


def fingerprint() -> str:
    """Of everything that decides what the PDF says and how it looks."""
    text = render() + (ROOT / "docs/case-study/print.css").read_text(encoding="utf-8")
    return hashlib.sha256(text.encode()).hexdigest()


class Quiet(http.server.SimpleHTTPRequestHandler):
    page = ""

    def do_GET(self) -> None:
        if self.path != "/":
            super().do_GET()
            return
        body = self.page.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        """Say nothing for each file."""


def print_pdf(page: str, out: Path) -> None:
    from playwright.sync_api import sync_playwright

    Quiet.page = page
    handler = functools.partial(Quiet, directory=str(ROOT))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with sync_playwright() as play:
            browser = play.chromium.launch()
            tab = browser.new_page()
            tab.goto(f"http://127.0.0.1:{server.server_port}/", wait_until="networkidle")
            tab.pdf(
                path=str(out),
                prefer_css_page_size=True,
                print_background=True,
                tagged=True,
                outline=True,
            )
            browser.close()
        server.shutdown()


def heading_pages(pdf: Path, html: str) -> dict[str, int]:
    """The page of every numbered heading. The contents page itself is skipped."""
    text = subprocess.run(
        ["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True
    ).stdout
    sheets = [{" ".join(line.split()) for line in sheet.splitlines()} for sheet in text.split("\f")]
    found = {}
    for key, title in re.findall(r'<h[23][^>]* id="(\w+)">([^<]+)</h[23]>', html):
        found[key] = next(n for n, lines in enumerate(sheets, 1) if n > 2 and title in lines)
    return found


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        draft = Path(folder) / "draft.pdf"
        print_pdf(render(), draft)
        pages = heading_pages(draft, render())
        print_pdf(render(pages), draft)  # the same length, now with page numbers in the contents
        if heading_pages(draft, render()) != pages:
            sys.exit("The page numbers moved while they were being added")
        OUTPUT.write_bytes(draft.read_bytes())
    MARK.write_text(fingerprint() + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}: {OUTPUT.stat().st_size / 1e6:.1f} MB")
