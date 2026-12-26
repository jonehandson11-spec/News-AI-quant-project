"""Build the price redirect, training monitor and GVS04 explorer for GitHub Pages."""

import argparse
import gzip
import json
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MONITOR_FILES = ("index.html", "app.mjs", "research.mjs", "style.css", "snapshot.json", "replay.json",
                 "drivers.mjs", "drivers.json", "news.json")
GVS_FILES = ("index.html", "app.js", "app.css", "board.mjs", "monitor.mjs", "chart.mjs", "series.mjs", "monitor.css",
             "workflow.mjs", "workflow.css", "coverage.mjs", "coverage-frozen.json", "mark.svg",
             "studies.mjs", "studies.css", "research-v1.json", "research-manifest.json", "daily-v1.json")
PREDICT_FILES = ("index.html",)
PRICE_QUERY_URL = "https://news-price-query-en.onrender.com/"
REDIRECT_PAGE = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="refresh" content="0; url={PRICE_QUERY_URL}">
  <link rel="canonical" href="{PRICE_QUERY_URL}">
  <title>Hong Kong &amp; Oil Markets</title>
</head>
<body>
  <main>
    <h1>Hong Kong &amp; Oil Markets</h1>
    <p><a href="{PRICE_QUERY_URL}">Open the price lookup</a></p>
  </main>
</body>
</html>
"""


def read_asset(folder: Path, name: str) -> bytes:
    source = folder / name
    if folder.is_symlink() or source.is_symlink() or not source.is_file():
        raise ValueError(f"Missing regular file: {folder.name}/{name}")
    return source.read_bytes()


def unpack_results(archive: bytes) -> bytes:
    # Ignore any filename in the gzip header. Only publish validated JSON at the fixed path.
    try:
        body = gzip.decompress(archive)
        json.loads(body.decode("utf-8"), parse_constant=reject_nonfinite)
    except (OSError, EOFError, zlib.error, ValueError) as exc:
        raise ValueError("Invalid gzip or JSON in dashboard snapshot") from exc
    return body


def reject_nonfinite(value: str) -> None:
    raise ValueError(f"Invalid JSON number: {value}")


def build(output: Path) -> Path:
    if output.is_symlink():
        raise ValueError("Use a new or empty output directory to avoid publishing stale files.")
    output.mkdir(parents=True, exist_ok=True)
    page = output / "index.html"
    monitor = output / "monitor"
    gvs = output / "gvs04"
    predict = output / "predict"
    loader = output / "board-feed.mjs"
    contents = {page: REDIRECT_PAGE.encode("utf-8"), loader: read_asset(ROOT / "web", loader.name)}
    for folder, files in ((monitor, MONITOR_FILES), (gvs, GVS_FILES), (predict, PREDICT_FILES)):
        for name in files:
            contents[folder / name] = read_asset(ROOT / "web" / folder.name, name)
    for folder in (gvs, predict):
        contents[folder / "results.json"] = unpack_results(read_asset(ROOT / "web" / folder.name, "results.json.gz"))
    entries = set(output.iterdir())
    if entries:
        if (entries == {page, monitor, gvs, predict, loader}
                and all(not folder.is_symlink() and folder.is_dir()
                        and set(folder.iterdir()) == {p for p in contents if p.parent == folder}
                        for folder in (monitor, gvs, predict))
                and all(not p.is_symlink() and p.is_file() and p.read_bytes() == body
                        for p, body in contents.items())):
            return page
        raise ValueError("Use a new or empty output directory to avoid publishing stale files.")
    monitor.mkdir()
    gvs.mkdir()
    predict.mkdir()
    for p, body in contents.items():
        with p.open("xb") as handle:
            handle.write(body)
    return page


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    # Accept the previous workflow command without reading legacy data inputs.
    parser.add_argument("--news", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, default=ROOT / "_site")
    parser.add_argument("--public-prices", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        print(build(args.output))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
