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


def network_result() -> dict[str, Any]:
    """The final test on IBM's data, and the two lines of the main chart."""
    folder = ROOT / "evaluation/results"
    facts = json.loads((folder / "network_test.json").read_text(encoding="utf-8"))
    points: dict[int, dict[str, Any]] = {}
    with (folder / "network_test.csv").open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            name = {"today": "old", "twice_linked": "new"}.get(row["method"])
            if row["release"] == "loose_limit" and name:
                extra = int(row["extra"])
                reported = float(row["reported"])
                point = points.setdefault(extra, {"extra": extra})
                # A square-root scale keeps 10 and 25 apart while 400 still fits.
                point["x"] = round(CHART_LEFT + CHART_WIDTH * math.sqrt(extra / 400), 1)
                point[name] = round(reported * 100)
                point[f"{name}_y"] = round(CHART_TOP + CHART_HEIGHT * (1 - reported), 1)
                point[f"{name}_wrong"] = round(float(row["wrong_warnings"]) * 100)
                facts["quiet_hours"] = int(row["quiet_hours"])
                facts["patterns"] = int(row["patterns"])
    ordered = [points[extra] for extra in sorted(points)]
    return {
        **facts,
        "points": ordered,
        "main": points[50],
        "old_line": " ".join(f"{p['x']},{p['old_y']}" for p in ordered),
        "new_line": " ".join(f"{p['x']},{p['new_y']}" for p in ordered),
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
