"""Serve the internal query page and its same-origin data API."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import time
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from http.cookies import SimpleCookie
import webbrowser

from news_price_query.prices import FutuPriceProvider
from web.board_api import BoardStore, MAX_BOARD_BYTES
from web.monitor_api import MAX_BODY_BYTES, MonitorError, MonitorStore, parse_replay, parse_news
from web.service import LocalNewsStore, QueryService


WEB_ROOT = Path(__file__).resolve().parent
REPO_NEWS = WEB_ROOT.parent / "data" / "news.csv"

MONITOR_API = "/api/training-monitor"
REPLAY_API = "/api/asset-replay"
NEWS_API = "/api/news-forward"
MONITOR_ORIGIN = "https://jonehandson11-spec.github.io"
MONITOR_PAGES = {"/monitor/", "/monitor/index.html", "/monitor/app.mjs", "/monitor/research.mjs",
                 "/monitor/style.css", "/monitor/snapshot.json", "/monitor/replay.json",
                 "/monitor/drivers.mjs", "/monitor/drivers.json", "/monitor/news.json"}
STATIC_PAGES = {"/", "/index.html", "/styles.css", "/app.mjs", "/core.mjs", "/chart.mjs"} | MONITOR_PAGES


def allowed_static_path(path: str) -> bool:
    """Serve the query page, public monitor, and vendored frontend libraries only."""
    if path in STATIC_PAGES:
        return True
    if not path.startswith("/vendor/") or "\\" in path:
        return False
    root = WEB_ROOT.resolve()
    candidate = (WEB_ROOT / path.lstrip("/")).resolve()
    try:
        candidate.relative_to(root / "vendor")
    except ValueError:
        return False
    return candidate.is_file()


# Windows 的注册表通常没有 .mjs 的 MIME 映射，标准库会退回 text/plain；
# 浏览器按 ES Module 规范拒绝执行 text/plain 的模块脚本，结果是整个前端脚本不运行、
# 页面只剩 index.html 里静态写死的几个选项，查询按钮也点不动。
# 这里显式注册，保证跨平台都把 .mjs/.js 当 JavaScript 发出去。
MODULE_MIME = {"text/javascript": (".mjs", ".js")}
for _mime, _suffixes in MODULE_MIME.items():
    for _suffix in _suffixes:
        mimetypes.add_type(_mime, _suffix)


def _market_state_flag(request):
    value = request.get("market_state", False)
    if not isinstance(value, bool):
        raise ValueError("market_state 必须是布尔值")
    return value



def create_server(service: QueryService, host="127.0.0.1", port=8765, access=None):
    monitor = MonitorStore(WEB_ROOT / "monitor" / "snapshot.json")
    replays = MonitorStore(WEB_ROOT / "monitor" / "replay.json", parse_replay)
    news = MonitorStore(WEB_ROOT / "monitor" / "news.json", parse_news)
    feeds = {MONITOR_API: monitor, REPLAY_API: replays, NEWS_API: news}
    boards = {"/api/board-" + kind: BoardStore(kind) for kind in ("backtest", "predict")}
    feeds.update(boards)
    if access is None:
        from web.gvs_inbox import ScoreInbox, ROUTE, ISSUER_ROUTE
        feeds[ROUTE] = ScoreInbox()
        feeds[ISSUER_ROUTE] = ScoreInbox(company=True)
    fallbacks = {"/monitor/snapshot.json": monitor.read(), "/monitor/replay.json": replays.read(),
                 "/monitor/news.json": news.read()}

    class Handler(SimpleHTTPRequestHandler):
        # SimpleHTTPRequestHandler.extensions_map 在类定义时就从 mimetypes 建好了，
        # 之后再 add_type 不会回填，所以这里必须显式覆盖一次。
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                          ".mjs": "text/javascript", ".js": "text/javascript"}

        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(WEB_ROOT), **kwargs)

        def end_headers(self):
            if access is not None:
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def _client(self):
            forwarded = self.headers.get("CF-Connecting-IP")
            return forwarded if forwarded is not None else self.client_address[0]

        def _session_name(self):
            cookie = SimpleCookie()
            try:
                cookie.load(self.headers.get("Cookie", ""))
                morsel = cookie.get("pq_session")
                return access.check(morsel.value) if morsel else None
            except (ValueError, TypeError):
                return None

        def _login_page(self, status=200, error=None):
            message = (f'<p class="error">{error}</p>' if error else "")
            body = ("<!doctype html><html lang=\"en\"><meta charset=\"utf-8\">"
                    "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
                    "<title>Hong Kong &amp; Oil Markets | Sign In</title><style>"
                    "body{margin:0;background:#f4f7f2;color:#26352a;font:16px sans-serif;"
                    "display:grid;min-height:100vh;place-items:center}.card{box-sizing:border-box;"
                    "width:min(92vw,380px);padding:32px;background:white;border:1px solid #dce7dc;"
                    "border-radius:14px;box-shadow:0 8px 28px #193d2512}h1{font-size:22px;margin:0 0 24px}"
                    "label{display:block;margin-bottom:8px}input{box-sizing:border-box;width:100%;"
                    "padding:12px;border:1px solid #b9cabb;border-radius:8px;font:inherit}"
                    "button{width:100%;margin-top:16px;padding:12px;background:#23834a;color:white;"
                    "border:0;border-radius:8px;font:inherit;cursor:pointer}.note{color:#68776b;"
                    "font-size:13px;margin:18px 0 0}.error{color:#b42318;margin:0 0 16px}"
                    "</style><main class=\"card\"><h1>Sign In</h1>" + message +
                    "<form method=\"post\" action=\"/login\"><label for=\"code\">Access Code</label>"
                    "<input id=\"code\" name=\"code\" autocomplete=\"off\" required>"
                    "<button type=\"submit\">Sign In</button></form>"
                    "<p class=\"note\">Keep your personal access code private.</p></main></html>").encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _redirect(self, location, cookie=None):
            self.send_response(303)
            self.send_header("Location", location)
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _authorized_or_reject(self, path):
            if access is None or self._session_name() is not None:
                return True
            if path.startswith("/api/"):
                self._json(401, {"error": "未登录"})
            else:
                self._redirect("/login")
            return False

        def _json(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self._json_bytes(status, body)

        def _json_bytes(self, status, body, *, cors=False):
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            if access is None:
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
            if cors:
                self.send_header("Access-Control-Allow-Origin", MONITOR_ORIGIN)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _read_monitor(self, path):
            if path in feeds or path in fallbacks:
                if path in boards and parse_qs(urlsplit(self.path).query).get("meta") == ["1"]:
                    body = boards[path].metadata()
                else:
                    body = feeds[path].read() if path in feeds else fallbacks[path]
                self._json_bytes(200 if body else 503, body or b'{"error":"Snapshot unavailable"}',
                                 cors=path in feeds)
            else:
                # Never allow SimpleHTTPRequestHandler to generate a directory listing.
                self.path = "/monitor/index.html" if path == "/monitor/" else path
                if self.command == "HEAD":
                    super().do_HEAD()
                else:
                    super().do_GET()

        def _publish_monitor(self, store):
            self.close_connection = True
            if (self.headers.get_content_type() != "application/json" or
                    "Content-Encoding" in self.headers or "Transfer-Encoding" in self.headers):
                self._json(415, {"error": "Expected uncompressed JSON"})
                return
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) != 1 or len(lengths[0]) > 10 or
                    not lengths[0].isascii() or not lengths[0].isdigit() or int(lengths[0]) == 0):
                self._json(400, {"error": "Invalid content length"})
                return
            length = int(lengths[0])
            limit = MAX_BOARD_BYTES if isinstance(store, BoardStore) else MAX_BODY_BYTES
            if length > limit:
                self._json(413, {"error": "Snapshot too large"})
                return
            signatures = self.headers.get_all("X-Monitor-Signature", [])
            if len(signatures) != 1 or len(signatures[0]) != 88:
                self._json(401, {"error": "Invalid signature"})
                return
            try:
                self.connection.settimeout(10)
                body = self.rfile.read(length)
                if len(body) != length:
                    raise MonitorError(400, "Incomplete body")
                as_of = store.publish(body, signatures[0])
            except TimeoutError:
                self._json(408, {"error": "Request timed out"})
            except MonitorError as exc:
                self._json(exc.status, {"error": str(exc)})
            else:
                self._json(200, {"asOf": as_of})

        def _error(self, exc):
            self._json(400 if isinstance(exc, (ValueError, KeyError, TypeError)) else 503,
                       {"error": str(exc)})

        def do_GET(self):
            parsed = urlsplit(self.path)
            if access is None and parsed.path == "/api/board-carry":
                from web import board_carry
                try:
                    observed = board_carry.release()
                except Exception:
                    self._json(503, {"error":"Archive receipts not ready"})
                    return
                self._json(200, {"rows":observed})
                return
            if parsed.path in feeds or parsed.path in MONITOR_PAGES:
                self._read_monitor(parsed.path)
                return
            if access is not None:
                if parsed.path == "/login":
                    self._login_page()
                    return
                if parsed.path == "/logout":
                    self._redirect("/login", "pq_session=; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=0")
                    return
                if not self._authorized_or_reject(parsed.path):
                    return
            if parsed.path == "/api/assets":
                info = service.source_info() if hasattr(service, "source_info") else {"price_source": "富途 OpenD"}
                self._json(200, {"assets": service.catalog(), **info})
                return
            if parsed.path == "/api/news":
                try:
                    params = parse_qs(parsed.query)
                    rows = service.news(params["asset"][0],
                                        params.get("start", [None])[0], params.get("end", [None])[0])
                    self._json(200, {"matches": rows,
                                     "source": getattr(service.news_source, "source_info", None),
                                     "stale": bool(getattr(service.news_source, "stale", False))})
                except (KeyError, IndexError, TypeError, ValueError, OSError, RuntimeError) as exc:
                    self._error(exc)
                return
            if parsed.path == "/api/price":
                try:
                    params = parse_qs(parsed.query)
                    symbol = params.get("symbol", [""])[0].strip()
                    interval = params.get("interval", ["1d"])[0]
                    on_date = params.get("date", [None])[0]
                    market_state = params.get("market_state", ["0"])[0]
                    if not symbol or len(symbol) > 120:
                        raise ValueError("Enter a valid symbol or asset name.")
                    if market_state not in ("0", "1"):
                        raise ValueError("market_state must be 0 or 1.")
                    self._json(200, service.price(symbol, interval, on_date,
                                                   market_state=market_state == "1",
                                                   as_of=params.get("as_of", [None])[0]))
                except (TypeError, ValueError, OSError, RuntimeError) as exc:
                    self._error(exc)
                return
            if parsed.path == "/api/bars":
                try:
                    params = parse_qs(parsed.query)

                    def first(*names):
                        for name in names:
                            values = params.get(name)
                            if values and values[0] != "":
                                return values[0]
                        return None

                    symbol = first("symbol", "asset")
                    interval, start, end = first("interval"), first("start"), first("end")
                    if not symbol or not interval or not start or not end:
                        raise ValueError("需要提供 symbol、interval、start、end")
                    refresh=first("refresh") or "0"
                    if refresh not in ("0","1"):
                        raise ValueError("refresh must be 0 or 1")
                    if refresh=="1":
                        if interval!="1h":raise ValueError("refresh only supports 1h")
                        self._json(200,service.bars(symbol,interval,start,end,refresh=True))
                    else:
                        self._json(200, service.bars(symbol, interval, start, end))
                except (KeyError, IndexError, TypeError, ValueError, OSError, RuntimeError) as exc:
                    self._error(exc)
                return
            if parsed.path.startswith("/api/"):
                self._json(404, {"error": "未知 API 路径"})
                return
            if not allowed_static_path(parsed.path):
                self.send_error(404)
                return
            super().do_GET()

        def do_HEAD(self):
            path = urlsplit(self.path).path
            if path in feeds or path in MONITOR_PAGES:
                self._read_monitor(path)
                return
            if access is not None:
                self.send_response(405)
                self.send_header("Allow", "GET, POST")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if not allowed_static_path(path):
                self.send_error(404)
                return
            super().do_HEAD()

        def do_POST(self):
            path = urlsplit(self.path).path
            if path in feeds:
                self._publish_monitor(feeds[path])
                return
            if access is not None and path == "/login":
                client = self._client()
                if not access.allowed(client):
                    access.log("rate_limited", None, client)
                    self._login_page(429, "Too many attempts. Try again in 15 minutes.")
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = 0
                if length <= 0 or length > 1024:
                    code = ""
                    if length > 1024:
                        self.close_connection = True
                else:
                    raw = self.rfile.read(length)
                    try:
                        code = parse_qs(raw.decode("utf-8"), keep_blank_values=True).get("code", [""])[0]
                    except UnicodeDecodeError:
                        code = ""
                name = access.verify(code)
                if name is not None:
                    access.clear_failures(client)
                    access.log("login", name, client)
                    self._redirect("/", f"pq_session={access.issue(name)}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=2592000")
                    return
                access.record_failure(client)
                access.log("login_failed", None, client)
                time.sleep(0.3)
                self._login_page(401, "Incorrect access code.")
                return
            if access is not None and not self._authorized_or_reject(path):
                return
            if path != "/api/query":
                self._json(404, {"error": "未知 API 路径"})
                return
            try:
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("请求必须使用 JSON")
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 65536:
                    raise ValueError("请求大小无效")
                request = json.loads(self.rfile.read(length))
                if not isinstance(request, dict):
                    raise ValueError("请求内容必须是对象")
                market_state = _market_state_flag(request)
                result = service.query(request["asset"], request["published_at"],
                                       benchmarks=request.get("benchmarks", []),
                                       market_state=market_state)
                self._json(200, result)
            except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
                self._error(exc)

    return ThreadingHTTPServer((host, port), Handler)


def build_service(args, *, gvs_quality_source=None) -> QueryService:
    if args.news_csv:
        news_source = LocalNewsStore(args.news_csv)
    elif REPO_NEWS.exists():
        news_source = LocalNewsStore(REPO_NEWS, repository_snapshot=True)
    else:
        news_source = None  # public team feed on GitHub
    if args.provider == "futu":
        return QueryService(partial(FutuPriceProvider, host=args.futu_host, port=args.futu_port),
                            news_source=news_source, mode=args.mode,
                            price_source_en="Futu OpenD",
                            gvs_quality_source=gvs_quality_source)
    from news_price_query.price_store import LocalDbPriceProvider, PriceStore

    store = PriceStore(args.db, create=False)
    provider = LocalDbPriceProvider(store=store)

    def version():
        return provider.data_version()

    run = version()
    finished_at = run['finished_at'][:16].replace('T', ' ') if run else None
    label = "本地价格库 · yfinance 日线" + (f" · 更新于 {finished_at} HKT" if finished_at else "")
    label_en = "Price database · Yahoo Finance" + (f" · Updated {finished_at} HKT" if finished_at else "")
    return QueryService(lambda: provider, news_source=news_source, mode=args.mode,
                        instruments=store.instruments, price_source=label, price_source_en=label_en,
                        data_version=version,
                        yahoo_ondemand=getattr(args, "yahoo_ondemand", False),
                        gvs_quality_source=gvs_quality_source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.environ.get("NEWS_PRICE_HOST", "127.0.0.1"), help="监听地址；默认只在本机。公开部署须先获 Ek 批准并加访问控制")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8765)),
                        help="端口；云平台会通过 PORT 环境变量指定")
    parser.add_argument("--provider", choices=("local", "futu"), default="local",
                        help="local：本地价格库（默认，免 OpenD）；futu：富途 OpenD")
    parser.add_argument("--db", default=None, help="本地价格库路径，默认 ~/.news_price_query/prices.sqlite3 或 NEWS_PRICE_DB")
    parser.add_argument("--mode", choices=("hourly", "daily", "minute"), default="hourly",
                        help="hourly：交易小时窗口（默认）；daily：交易日窗口；minute：旧版自然时间窗口")
    parser.add_argument("--news-csv", default=None, help="新闻 CSV；默认仓库 data/news.csv，不存在时读团队公开源")
    parser.add_argument("--futu-host", default="127.0.0.1")
    parser.add_argument("--futu-port", type=int, default=11111)
    parser.add_argument("--open-browser", action="store_true", help="启动后打开本地查询网页")
    parser.add_argument("--access-codes", default=os.environ.get("NEWS_PRICE_ACCESS_CODES"),
                        help="访问码哈希文件；也可设置 NEWS_PRICE_ACCESS_CODES")
    parser.add_argument("--session-secret", default=None, help="会话密钥文件；默认与访问码文件同目录")
    parser.add_argument("--access-log", default=None, help="访问日志文件；默认与访问码文件同目录")
    parser.add_argument("--yahoo-ondemand", action="store_true",
                        help="价格库没有的标的，现场从 Yahoo 拉取并缓存；云端默认打开，本机默认关闭")
    args = parser.parse_args()
    if args.provider == "local" and args.mode == "minute":
        parser.error("本地价格库没有分钟线，请用 --mode hourly/daily 或 --provider futu")
    try:
        service = build_service(args)
    except FileNotFoundError as exc:
        print(f"{exc}\n先运行：python scripts/update_prices.py --universe news_price_query/data/universe_example_hk.csv")
        raise SystemExit(2)
    access = None
    if args.access_codes:
        from web.access import AccessControl
        codes_path = Path(args.access_codes)
        secret_path = Path(args.session_secret) if args.session_secret else codes_path.with_name("session_secret")
        log_path = Path(args.access_log) if args.access_log else codes_path.with_name("access_log.jsonl")
        access = AccessControl(codes_path, secret_path, log_path)
    server = create_server(service, args.host, args.port, access=access)
    print(f"内部查询网页：http://{args.host}:{server.server_port}/  （{service.price_source}，{args.mode}）")
    if args.open_browser:
        Thread(target=webbrowser.open,
               args=(f"http://127.0.0.1:{server.server_port}/",), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
