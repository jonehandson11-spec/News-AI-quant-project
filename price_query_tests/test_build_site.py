from contextlib import contextmanager
import base64
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from web.build_site import MONITOR_FILES, PRICE_QUERY_URL, ROOT, build
from web.board_api import parse_board


class SiteBuildTests(unittest.TestCase):
    def test_checked_in_fallbacks_obey_the_signed_feed_schema(self):
        for folder, monitor in (("gvs04", "backtest"), ("predict", "predict")):
            with self.subTest(monitor=monitor):
                packed = (ROOT / "web" / folder / "results.json.gz").read_bytes()
                raw = gzip.decompress(packed)
                data = json.loads(raw)
                envelope = dict(schema=1, monitor=monitor, at=data["at"],
                                asOf=data["history"]["checked"],
                                sha256=hashlib.sha256(raw).hexdigest(),
                                payload=base64.b64encode(packed).decode("ascii"))
                parse_board(json.dumps(envelope).encode(), monitor)
                if monitor == "backtest":
                    walk = data["queries"]["walk"]["rows"]
                    self.assertTrue(walk)
                    self.assertEqual(len(walk), len({(r["asset"], r["t"]) for r in walk}))
                else:
                    paper = data["queries"]["paper"]["rows"]
                    self.assertEqual(len(paper), sum(d["n"] for d in data["history"]["daily"]))
                    self.assertEqual(len({(r["asset"], r["t"]) for r in paper}), data["history"]["hours"])

    def test_legacy_command_builds_redirect_and_only_public_monitor_and_gvs_files(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "site"
            subprocess.run(
                [sys.executable, str(ROOT / "web" / "build_site.py"),
                 "--news", str(root / "absent-news.csv"),
                 "--public-prices", str(root / "absent-prices.csv"),
                 "--output", str(output)],
                check=True, capture_output=True,
            )
            self.assertEqual({path.name for path in output.iterdir()}, {"index.html", "monitor", "gvs04", "predict", "board-feed.mjs"})
            monitor = output / "monitor"
            self.assertEqual({p.name for p in monitor.iterdir()},
                             {"index.html", "app.mjs", "research.mjs", "style.css", "snapshot.json", "replay.json",
                              "drivers.mjs", "drivers.json", "news.json"})
            for path in monitor.iterdir():
                self.assertEqual(path.read_bytes(), (ROOT / "web" / "monitor" / path.name).read_bytes())
            gvs = output / "gvs04"
            self.assertEqual({p.name for p in gvs.iterdir()}, {"index.html", "app.js", "app.css", "board.mjs", "monitor.mjs", "chart.mjs", "series.mjs", "monitor.css",
                                "workflow.mjs", "workflow.css", "coverage.mjs", "coverage-frozen.json", "mark.svg",
             "studies.mjs", "studies.css", "research-v1.json", "research-manifest.json", "daily-v1.json", "results.json"})
            for name in ("index.html", "app.js", "app.css", "board.mjs", "monitor.mjs", "chart.mjs", "series.mjs", "monitor.css",
                                "workflow.mjs", "workflow.css", "coverage.mjs", "coverage-frozen.json", "mark.svg",
             "studies.mjs", "studies.css", "research-v1.json", "research-manifest.json", "daily-v1.json"):
                self.assertEqual((gvs / name).read_bytes(), (ROOT / "web" / "gvs04" / name).read_bytes())
            with gzip.open(ROOT / "web" / "gvs04" / "results.json.gz", "rb") as handle:
                self.assertEqual((gvs / "results.json").read_bytes(), handle.read())
            for name in ("predict/index.html", "board-feed.mjs"):
                self.assertEqual((output/name).read_bytes(), (ROOT/"web"/name).read_bytes())
            with gzip.open(ROOT/"web/predict/results.json.gz","rb") as handle:
                self.assertEqual((output/"predict/results.json").read_bytes(),handle.read())
            page = (output / "index.html").read_text(encoding="utf-8")
            self.assertIn(f'http-equiv="refresh" content="0; url={PRICE_QUERY_URL}"', page)
            self.assertIn(f'<a href="{PRICE_QUERY_URL}">', page)
            self.assertEqual(build(output).read_text(encoding="utf-8"), page)
            (monitor / "extra.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "empty output directory"):
                build(output)

    def test_only_allowlisted_sources_reach_output_and_stale_results_are_rejected(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            gvs = self.fixture(root)
            (gvs / "secret.txt").write_bytes(b"private")
            (gvs / "results.json").write_bytes(b"not the compressed results")
            (root / "web" / "monitor" / "old.json").write_bytes(b"stale")
            output = root / "site"
            with patch("web.build_site.ROOT", root):
                build(output)
                self.assertEqual({p.name for p in (output / "gvs04").iterdir()},
                                 {"index.html", "app.js", "app.css", "board.mjs", "monitor.mjs", "chart.mjs", "series.mjs", "monitor.css",
                                "workflow.mjs", "workflow.css", "coverage.mjs", "coverage-frozen.json", "mark.svg",
             "studies.mjs", "studies.css", "research-v1.json", "research-manifest.json", "daily-v1.json", "results.json"})
                self.assertFalse((output / "monitor" / "old.json").exists())
                result = output / "gvs04" / "results.json"
                self.assertEqual(result.read_bytes(), b'{"a":[1,2]}')
                stale = output / "gvs04" / "results.json.gz"
                stale.write_bytes(b"stale")
                with self.assertRaisesRegex(ValueError, "empty output directory"):
                    build(output)
                stale.unlink()
                result.write_bytes(b"stale")
                with self.assertRaisesRegex(ValueError, "empty output directory"):
                    build(output)
                self.assertEqual(result.read_bytes(), b"stale")

    def test_missing_inputs_and_invalid_archives_fail_before_publication(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "site"
            gvs = self.fixture(root)
            archive = gvs / "results.json.gz"
            with patch("web.build_site.ROOT", root):
                archive.unlink()
                with self.assertRaisesRegex(ValueError, "Missing regular file"):
                    build(output)
                self.assertEqual(list(output.iterdir()), [])
                for invalid in (b"{}", gzip.compress(b"{}")[:-3], gzip.compress(b"invalid"),
                                gzip.compress(b"[NaN]"), gzip.compress(b"[Infinity]")):
                    with self.subTest(archive=invalid):
                        archive.write_bytes(invalid)
                        with self.assertRaisesRegex(ValueError, "Invalid gzip or JSON"):
                            build(output)
                        self.assertEqual(list(output.iterdir()), [])

    def test_symlinks_are_rejected_even_when_contents_match(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            gvs = self.fixture(root)
            output = root / "site"
            with patch("web.build_site.ROOT", root):
                archive = gvs / "results.json.gz"
                with self.link_to_copy(archive, root / "private.gz"):
                    with self.assertRaisesRegex(ValueError, "Missing regular file"):
                        build(output)
                build(output)
                with self.link_to_copy(output / "gvs04" / "results.json", root / "private.json"):
                    with self.assertRaisesRegex(ValueError, "empty output directory"):
                        build(output)

    @staticmethod
    @contextmanager
    def link_to_copy(path, target):
        path.rename(target)
        try:
            path.symlink_to(target)
        except (NotImplementedError, OSError):
            # Windows may require developer mode to create a real link.
            target.rename(path)
            is_link = Path.is_symlink
            with patch.object(Path, "is_symlink", lambda p: p == path or is_link(p)):
                yield
        else:
            try:
                yield
            finally:
                path.unlink()
                target.rename(path)

    @staticmethod
    def fixture(root):
        gvs = root / "web" / "gvs04"
        gvs.mkdir(parents=True)
        for name in ("index.html", "app.js", "app.css", "board.mjs", "monitor.mjs", "chart.mjs", "series.mjs", "monitor.css",
                                "workflow.mjs", "workflow.css", "coverage.mjs", "coverage-frozen.json", "mark.svg",
             "studies.mjs", "studies.css", "research-v1.json", "research-manifest.json", "daily-v1.json"):
            (gvs / name).write_bytes(name.encode("ascii"))
        (gvs / "results.json.gz").write_bytes(gzip.compress(b'{"a":[1,2]}'))
        (root / "web" / "board-feed.mjs").write_bytes(b"watch")
        predict = root / "web" / "predict"
        predict.mkdir()
        (predict / "index.html").write_bytes(b"Predict")
        (predict / "results.json.gz").write_bytes(gzip.compress(b'{"paper":[]}'))
        monitor = root / "web" / "monitor"
        monitor.mkdir()
        for name in MONITOR_FILES:
            (monitor / name).write_bytes(name.encode("ascii"))
        return gvs

    def test_existing_page_and_data_are_not_overwritten(self):
        with TemporaryDirectory() as temp:
            output = Path(temp)
            index = output / "index.html"
            index.write_text("<h1>Existing page</h1>", encoding="utf-8")
            prices = output / "price-history.csv"
            prices.write_text("existing prices", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "empty output directory"):
                build(output)
            self.assertEqual(index.read_text(encoding="utf-8"), "<h1>Existing page</h1>")
            self.assertEqual(prices.read_text(encoding="utf-8"), "existing prices")


if __name__ == "__main__":
    unittest.main()
