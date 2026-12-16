"""Build the price redirect and the public training monitor for GitHub Pages."""

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MONITOR_FILES = ("index.html", "app.mjs", "research.mjs", "style.css", "snapshot.json", "replay.json",
                 "drivers.mjs", "drivers.json", "news.json")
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


def build(output: Path) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    page = output / "index.html"
    assets = ROOT / "web" / "monitor"
    folder = output / "monitor"
    contents = {page: REDIRECT_PAGE.encode("utf-8")}
    for name in MONITOR_FILES:
        source = assets / name
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"Missing regular file: {name}")
        contents[folder / name] = source.read_bytes()
    entries = set(output.iterdir())
    if entries:
        if (entries == {page, folder} and not folder.is_symlink() and folder.is_dir()
                and set(folder.iterdir()) == set(contents) - {page}
                and all(not p.is_symlink() and p.is_file() and p.read_bytes() == body
                        for p, body in contents.items())):
            return page
        raise ValueError("Use a new or empty output directory to avoid publishing stale files.")
    folder.mkdir()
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
