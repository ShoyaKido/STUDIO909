#!/usr/bin/env python3
"""ページを手元で組み立てて、PC幅とスマホ幅のスクリーンショットを撮る。

Jekyllの代わりに python-liquid で _data/*.yml を差し込んで描画する（本番の再現）。

使い方:
    python3 _tools/preview.py                  # トップページ
    python3 _tools/preview.py --page /guidelines/
    python3 _tools/preview.py --out /tmp/xxx   # 出力先（既定 /tmp/studio909-preview）

出力:
    pc-full.png / sp-full.png               ページ全体
    pc-news.png / sp-news.png など          セクションごと（トップページのみ）

必要なもの: pip install --break-system-packages pyyaml python-liquid playwright
"""
import argparse
import functools
import http.server
import json
import pathlib
import re
import shutil
import socketserver
import sys
import threading

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
FRONT_MATTER = re.compile(r"\A---\s*\n.*?^---\s*\n", re.S | re.M)
VIEWPORTS = {"pc": (1440, 900), "sp": (390, 844)}
SECTIONS = ["news", "game", "achievements", "company"]


def load_site():
    """Jekyll の site 変数の再現（data と _config.yml の値）。"""
    config = yaml.safe_load((ROOT / "_config.yml").read_text(encoding="utf-8")) or {}
    data = {}
    for p in sorted((ROOT / "_data").glob("*.yml")):
        data[p.stem] = yaml.safe_load(p.read_text(encoding="utf-8"))
    return {**config, "data": data}


def make_env():
    import liquid

    env = liquid.Environment()
    # Jekyll独自のフィルタ
    env.filters["jsonify"] = lambda ctx, v: json.dumps(v, ensure_ascii=False)
    return env


def render(path, site=None, env=None):
    """front matter のある HTML を描画して返す。無いものはそのまま返す。"""
    src = path.read_text(encoding="utf-8")
    if not FRONT_MATTER.match(src):
        return src
    site = site if site is not None else load_site()
    env = env or make_env()
    body = FRONT_MATTER.sub("", src, count=1)
    return env.parse(body).render({"site": site})


def build(dest):
    """公開されるファイルを dest にコピーし、HTML を描画する。"""
    if dest.exists():
        shutil.rmtree(dest)
    config = yaml.safe_load((ROOT / "_config.yml").read_text(encoding="utf-8")) or {}
    excluded = set(config.get("exclude") or [])

    def ignore(dirpath, names):
        rel = pathlib.Path(dirpath).relative_to(ROOT)
        return [n for n in names
                if n.startswith((".", "_")) or str(rel / n) in excluded or (rel == pathlib.Path(".") and n in excluded)]

    shutil.copytree(ROOT, dest, ignore=ignore)
    site, env = load_site(), make_env()
    for html in dest.rglob("*.html"):
        src_path = ROOT / html.relative_to(dest)
        html.write_text(render(src_path, site, env), encoding="utf-8")


def serve(directory):
    handler = functools.partial(QuietHandler, directory=str(directory))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def screenshot(base, page_path, out):
    from playwright.sync_api import sync_playwright

    problems = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, (w, h) in VIEWPORTS.items():
            ctx = browser.new_context(viewport={"width": w, "height": h})
            page = ctx.new_page()
            # 外部への通信（YouTube など）は止める。止めないと読み込み待ちで固まることがある
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
            page.on("console", lambda m, n=name: m.type == "error" and problems.append(f"[{n}] console: {m.text}"))
            page.on("pageerror", lambda e, n=name: problems.append(f"[{n}] script error: {e}"))
            page.goto(base + page_path, wait_until="load")
            # 画像の遅延読み込み・キャラクターのフェードインを待つ
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(800)
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(400)
            page.screenshot(path=str(out / f"{name}-full.png"), full_page=True)
            if page_path == "/":
                for sec in SECTIONS:
                    el = page.query_selector(f"#{sec}")
                    if el:
                        el.screenshot(path=str(out / f"{name}-{sec}.png"))
            ctx.close()
        browser.close()
    # 外部通信を止めたことによるエラーは無視する
    return [m for m in problems if "ERR_FAILED" not in m and "net::" not in m]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--page", default="/", help="撮るページ（例: / または /guidelines/）")
    ap.add_argument("--out", default="/tmp/studio909-preview", help="出力先フォルダ")
    args = ap.parse_args()

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.png"):
        old.unlink()
    site_dir = out / "_site"
    build(site_dir)
    httpd, base = serve(site_dir)
    try:
        problems = screenshot(base, args.page, out)
    finally:
        httpd.shutdown()

    for f in sorted(out.glob("*.png")):
        print(f)
    if problems:
        print("\nブラウザで出たエラー:")
        for m in problems:
            print("  " + m)
        sys.exit(1)


if __name__ == "__main__":
    main()
