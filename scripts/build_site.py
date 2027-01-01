"""Build the public website as plain files. The console is left out on purpose (SECURITY.md).

Needs only Jinja2, so the web host can run it without the rest of the project.
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
import shutil
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

ROOT = Path(__file__).resolve().parent.parent
LOGO_FILES = ("favicon.svg", "favicon.ico", "apple-touch-icon.png", "social-preview.png")
FULL_SIZE = {"dominoes"}  # wider than 1280 px on a laptop
CHART_LEFT, CHART_TOP, CHART_WIDTH, CHART_HEIGHT = 90, 30, 860, 380
BOARD_WIDTH = 1440
IMAGE = re.compile(r'<img src="/assets/objects/(\w+)\.webp"([^>]*)>')


def site_url() -> str:
    """The public address: set by hand, or given by Vercel during a build."""
    host = os.environ.get("SITE_URL") or os.environ.get("VERCEL_PROJECT_PRODUCTION_URL", "")
    return f"https://{host.removeprefix('https://').rstrip('/')}" if host else ""


METHOD_NAMES = {
    "today": "Old rule: ten accounts hold 30%",
    "lower_limit": "Old rule with its best limit",
    "twice_30": "Look twice, then the old rule",
    "mapped_30": "Score mapping, then the old rule",
    "twice_top_ten": "Look twice, top ten against chance",
    "linked": "Linked alerts, one look",
    "mapped_linked": "Score mapping, linked alerts",
    "twice_linked": "Look twice, linked alerts (ours)",
}


def percent(value: str | float) -> int:
    """Round halves up. The files hold four digits, so 0.145 must not turn into 14."""
    return int((Decimal(str(value)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def read_rows(name: str) -> list[dict[str, str]]:
    with (ROOT / "evaluation/results" / name).open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def linked_groups(hours: list[dict[str, str]]) -> dict[str, Any]:
    """How big the largest linked group is, in hours with and without an attack."""
    sizes: dict[str, list[int]] = {"attack": [], "quiet": []}
    for row in hours:
        if row["case"] in sizes and row["release"] == "loose_limit" and int(row["extra"]) == 50:
            sizes[row["case"]].append(int(float(row["linked_kept"])))
    bins = [
        {"size": size} | {c: percent(n.count(size) / len(n)) for c, n in sizes.items()}
        for size in range(max(sizes["attack"]) + 1)
    ]
    return {
        "bins": bins,
        "ticks": (0, 40, 80),
        "scale": 3.7,
        "quiet_most": max(sizes["quiet"]),
        "attack_middle": sorted(sizes["attack"])[len(sizes["attack"]) // 2],
    }


def network_result() -> dict[str, Any]:
    """The final test on IBM's data, ready for the charts."""
    facts = json.loads((ROOT / "evaluation/results/network_test.json").read_text(encoding="utf-8"))
    rows = [r for r in read_rows("network_test.csv") if r["release"] == "loose_limit"]
    points: dict[int, dict[str, Any]] = {}
    for row in rows:
        name = {"today": "old", "twice_linked": "new"}.get(row["method"])
        if name:
            extra = int(row["extra"])
            reported = float(row["reported"])
            point = points.setdefault(extra, {"extra": extra})
            # A square-root scale keeps 10 and 25 apart while 400 still fits.
            point["x"] = round(CHART_LEFT + CHART_WIDTH * math.sqrt(extra / 400), 1)
            point[name] = percent(row["reported"])
            point[f"{name}_y"] = round(CHART_TOP + CHART_HEIGHT * (1 - reported), 1)
            point[f"{name}_wrong"] = percent(row["wrong_warnings"])
    ordered = [points[extra] for extra in sorted(points)]
    at_50 = {r["method"]: r for r in rows if int(r["extra"]) == 50}
    hours = read_rows("network_test_hours.csv")
    return {
        **facts,
        "quiet_hours": int(at_50["today"]["quiet_hours"]),
        "patterns": int(at_50["today"]["patterns"]),
        "points": ordered,
        "main": points[50],
        "old_line": " ".join(f"{p['x']},{p['old_y']}" for p in ordered),
        "new_line": " ".join(f"{p['x']},{p['new_y']}" for p in ordered),
        "methods": [
            {
                "name": name,
                "reported": percent(at_50[key]["reported"]),
                "wrong": percent(at_50[key]["wrong_warnings"]),
                "ours": key == "twice_linked",
            }
            for key, name in METHOD_NAMES.items()
        ],
        "linked": linked_groups(hours),
        "hours": hours,
    }


SEEDS = range(8, 13)
THREE = ("today", "linked", "twice_linked")


def extra_result() -> dict[str, Any]:
    """The tests after the final one: other seeds, other data, and two ways to make it fail."""

    def one(name: str, file: str) -> dict[str, Any]:
        at_50 = {
            r["method"]: r
            for r in read_rows(f"{file}.csv")
            if r["release"] == "loose_limit" and int(r["extra"]) == 50
        }
        ours = at_50["twice_linked"]
        return {
            "name": name,
            "hours": int(ours["attack_hours"]),
            "patterns": int(ours["patterns"]),
            "reported": [percent(at_50[m]["reported"]) for m in THREE],
            "wrong": percent(ours["wrong_warnings"]),
        }

    seeds = [one(f"HI-Small, seed {s}", f"extra_seed_{s}") for s in SEEDS]
    stress = {
        (r["case"], int(float(r["level"])), r["method"]): r for r in read_rows("extra_stress.csv")
    }
    evade = []
    for level in (0, 10, 5, 3, 2, 1):
        row = stress["evade", level, "twice_linked"]
        seen = int(row["seen"])
        reported = round(float(row["warned"]) * seen)
        evade.append({"level": level, "tried": int(row["tried"]), "seen": seen, "ours": reported})
    old, new = ([s["reported"][i] for s in seeds] for i in (0, 2))
    return {
        "seeds": seeds,
        "old": (min(old), max(old)),
        "new": (min(new), max(new)),
        "other_data": one("LI-Small, seed 7", "extra_li_small"),
        "busy": [
            {
                "size": size,
                "new_only": percent(stress["busy_new_only", size, "twice_linked"]["warned"]),
                "both": percent(stress["busy_both", size, "twice_linked"]["warned"]),
                "one_look": percent(stress["busy_new_only", size, "linked"]["warned"]),
                "tried": int(stress["busy_both", size, "linked"]["tried"]),
            }
            for size in (2, 3, 5, 10, 20)
        ],
        "evade": evade,
    }


def live_result() -> dict[str, Any]:
    """The live repair with real containers: the run that counts and its repeat."""
    runs = [
        json.loads((ROOT / f"evaluation/results/{name}.json").read_text(encoding="utf-8"))
        for name in ("live-repair", "live-repair-repeat")
    ]
    rows = [r for run in runs for r in run["results"]]
    repaired = [r["numbers"] for r in rows if "scores_corrected" in r["numbers"]]

    def span(name: str) -> list[float]:
        values = [n[name] for n in repaired]
        return [min(values), max(values)]

    return {
        "runs": [run["run"] for run in runs],
        "tried": len(rows),
        "passed": sum(r["passed"] for r in rows),
        "repairs": len(repaired),
        "seeds": len({r["seed"] for r in rows}),
        "found": span("seconds_from_bad_release_to_verdict"),
        "back": span("seconds_from_second_signature_to_first_good_score"),
        "recovered": span("seconds_from_second_signature_to_recovered"),
        "corrected": [int(v) for v in span("scores_corrected")],
        "situations": [
            {
                "key": key,
                "tried": sum(r["situation"] == key for r in rows),
                "passed": sum(r["passed"] for r in rows if r["situation"] == key),
            }
            for key in dict.fromkeys(r["situation"] for r in rows)
        ],
    }


def page_data() -> dict[str, Any]:
    """Every number on the page, read from the files that the code wrote."""

    def read(name: str) -> Any:
        return json.loads((ROOT / name).read_text(encoding="utf-8"))

    tamper = read("evaluation/results/tamper.json")
    return {
        "example": read("site/example.json"),
        "simulated": read("evaluation/results/simulated.json"),
        "network": network_result(),
        "extra": extra_result(),
        "live": live_result(),
        "quantum": read("evaluation/results/quantum-safe.json"),
        "tamper_tries": tamper["trials"] * len(tamper["accepted_seal_off"]),
        "tamper_off": sum(tamper["accepted_seal_off"].values()),
        "tamper_on": sum(tamper["accepted_seal_on"].values()),
    }


def small_images(html: str) -> str:
    """Let the browser choose a small file, and load later scenes only when they come near."""
    first_scene_end = html.index('id="scene-08"')

    def swap(match: re.Match[str]) -> str:
        name, rest = match.groups()
        sizes = sorted(
            int(p.stem.rsplit("-", 1)[1]) for p in (ROOT / "assets/web").glob(f"{name}-*.webp")
        )
        files = [f"/assets/web/{name}-{s}.webp {s}w" for s in sizes]
        source = files[-1].split()[0]
        if name in FULL_SIZE:
            files.append(f"/assets/objects/{name}.webp 2200w")
        width = re.search(r"width: (\d+)px", rest)
        share = round(100 * int(width[1]) / BOARD_WIDTH) if width else 100
        phone = 160 if share > 70 else 54
        early = match.start() < first_scene_end
        loading = 'fetchpriority="high"' if early else 'loading="lazy"'
        return (
            f'<img src="{source}" srcset="{", ".join(files)}" '
            f'sizes="(max-width: 760px) {phone}vw, {share}vw" {loading} decoding="async"{rest}>'
        )

    return IMAGE.sub(swap, html)


def copy(source: str, out: Path, target: str | None = None) -> None:
    destination = out / (target or source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / source, destination)


def build(out: Path) -> None:
    """Write the whole website into an empty folder."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    env = Environment(
        loader=FileSystemLoader(ROOT / "console/templates"),
        autoescape=select_autoescape(),
        undefined=StrictUndefined,
    )
    page = env.get_template("website.html").render(public=True, site_url=site_url(), **page_data())
    names = {name for name, _ in IMAGE.findall(page)}
    (out / "index.html").write_text(small_images(page), encoding="utf-8")
    copy("site/404.html", out, "404.html")
    copy("site/robots.txt", out, "robots.txt")
    copy("site/palamedes-case-study.pdf", out, "palamedes-case-study.pdf")
    for name in ("palamedes.css", "website.css", "website.js"):
        copy(f"console/static/{name}", out, f"static/{name}")
    for name in LOGO_FILES:
        copy(f"assets/logo/{name}", out)
    copy("assets/elements/grain.png", out)
    for path in sorted((ROOT / "assets/fonts").iterdir()):
        copy(path.relative_to(ROOT).as_posix(), out)  # the licences travel with the fonts
    for path in sorted((ROOT / "assets/web").glob("*.webp")):
        if path.stem.rsplit("-", 1)[0] in names:
            copy(path.relative_to(ROOT).as_posix(), out)
    for name in sorted(FULL_SIZE):
        copy(f"assets/objects/{name}.webp", out)


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist"
    build(folder)
    total = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
    print(f"Built the website in {folder} ({total / 1e6:.1f} MB)")
