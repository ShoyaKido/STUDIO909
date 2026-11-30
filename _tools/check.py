#!/usr/bin/env python3
"""studio909.jp のデータ・画像・テンプレートをチェックする。

使い方:
    python3 _tools/check.py          # エラーがあれば終了コード 1
    python3 _tools/check.py --all    # URLの追跡パラメータの警告を既存の項目にも出す
                                     # （既定は origin/main から追加・変更された項目だけ）

必要なもの: pip install --break-system-packages pyyaml python-liquid pillow
"""
import argparse
import datetime
import pathlib
import re
import subprocess
import sys
from urllib.parse import parse_qsl, urlsplit

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

NEWS_TAGS = {"MEDIA", "SNS", "EVENT"}
AWARD_HEIGHT = 192          # 既存のロゴの高さ（px）
CHARA_RATIO = 1.25          # 画像の高さ ÷ 表示の高さ
FORBIDDEN_EXT = {".psd", ".clip", ".ai", ".kra", ".sai", ".zip", ".7z", ".rar"}
JST = datetime.timezone(datetime.timedelta(hours=9))

errors, warns = [], []


def err(msg):
    errors.append(msg)


def warn(msg):
    warns.append(msg)


def load_yaml_list(rel):
    path = ROOT / rel
    if not path.exists():
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        err(f"{rel}: YAMLとして読めません（半角の : を含む値は \"…\" で囲む）\n      {e}")
        return None
    if data is None:
        return []
    if not isinstance(data, list):
        err(f"{rel}: 「- 」で始まる項目の並びになっていません")
        return None
    for i, item in enumerate(data, 1):
        if not isinstance(item, dict):
            err(f"{rel}: {i}番目の項目が「キー: 値」の形になっていません")
    return [d for d in data if isinstance(d, dict)]


def base_version(rel):
    """origin/main（無ければ HEAD）時点のデータ。追加・変更された項目の判定に使う。"""
    for ref in ("origin/main", "HEAD"):
        r = subprocess.run(["git", "-C", str(ROOT), "show", f"{ref}:{rel}"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            try:
                return yaml.safe_load(r.stdout) or []
            except yaml.YAMLError:
                return []
    return []


def tracking_params(url):
    u = urlsplit(url)
    host = u.netloc.lower().removeprefix("www.").removeprefix("m.")
    keys = [k for k, _ in parse_qsl(u.query, keep_blank_values=True)]
    if host in ("x.com", "twitter.com", "mobile.twitter.com"):
        return keys                     # Xの投稿URLにクエリは不要
    if host in ("youtube.com", "youtu.be"):
        return [k for k in keys if k in ("si", "feature", "pp")]   # t（再生位置）は残す
    return [k for k in keys if k.startswith("utm_") or k in ("fbclid", "gclid", "igshid", "mc_cid", "mc_eid")]


def check_news(show_all):
    rel = "_data/news.yml"
    items = load_yaml_list(rel)
    if items is None:
        return
    base = {(str(b.get("date")), b.get("title"), b.get("url")) for b in base_version(rel) if isinstance(b, dict)}
    today = datetime.datetime.now(JST).date()
    seen_urls = {}
    for i, n in enumerate(items, 1):
        label = f"{rel} {i}番目（{n.get('title', '?')}）"
        extra = set(n) - {"date", "tag", "title", "url"}
        if extra:
            warn(f"{label}: 使われない項目があります: {', '.join(sorted(extra))}")
        date = n.get("date")
        if not isinstance(date, str) or not re.fullmatch(r"\d{4}\.\d{2}\.\d{2}", date):
            err(f"{label}: date は 2026.01.05 のような形（ゼロ埋め）で書く（今: {date!r}）")
        else:
            try:
                d = datetime.datetime.strptime(date, "%Y.%m.%d").date()
                if d > today:
                    warn(f"{label}: date が未来の日付です（{date}）")
            except ValueError:
                err(f"{label}: 存在しない日付です（{date}）")
        if n.get("tag") not in NEWS_TAGS:
            err(f"{label}: tag は MEDIA / SNS / EVENT のどれか（今: {n.get('tag')!r}）")
        title = n.get("title")
        if not isinstance(title, str) or not title.strip():
            err(f"{label}: title が空か、文字列になっていません（半角の : を含むなら \"…\" で囲む）")
        url = n.get("url")
        if not isinstance(url, str) or not url.startswith(("https://", "http://")):
            err(f"{label}: url が https:// で始まっていません（今: {url!r}）")
            continue
        if url.startswith("http://"):
            warn(f"{label}: url が http:// です。https:// にできないか確認")
        if url in seen_urls:
            warn(f"{label}: 同じURLが {seen_urls[url]}番目にもあります")
        seen_urls.setdefault(url, i)
        is_new = (str(date), title, url) not in base
        params = tracking_params(url)
        if params and (show_all or is_new):
            warn(f"{label}: URLに追跡用パラメータがあります: {', '.join(params)}")


def image_info(path):
    from PIL import Image

    with Image.open(path) as im:
        has_alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
        if has_alpha:
            alpha = im.convert("RGBA").getchannel("A")
            has_alpha = alpha.getextrema()[0] < 255     # 実際に透けている画素があるか
        return im.size, has_alpha


def check_awards():
    rel = "_data/awards.yml"
    items = load_yaml_list(rel)
    if items is None:
        return
    used = set()
    for i, a in enumerate(items, 1):
        label = f"{rel} {i}番目（{a.get('name', '?')}）"
        if not isinstance(a.get("name"), str) or not a["name"].strip():
            err(f"{label}: name がありません")
        image = a.get("image")
        if not isinstance(image, str):
            err(f"{label}: image がありません")
            continue
        used.add(image)
        path = ROOT / "awards" / image
        if not path.exists():
            err(f"{label}: awards/{image} がありません")
            continue
        scale = a.get("scale", 1)
        if not isinstance(scale, (int, float)) or not 0.5 <= scale <= 1.2:
            err(f"{label}: scale は 0.5〜1.2 の数にする（今: {scale!r}）")
        (w, h), has_alpha = image_info(path)
        if abs(h - AWARD_HEIGHT) > 12:
            warn(f"{label}: 画像の高さが {h}px です（ほかのロゴは {AWARD_HEIGHT}px）。_tools/images.py award で変換を")
        if not has_alpha:
            warn(f"{label}: 背景が透明ではありません。黒い帯の上に四角い背景が出ます")
    if len(items) != 6:
        warn(f"{rel}: ロゴが {len(items)} 個です。スマホの「3つずつ2段」は6個前提なので、プレビューで並びを確認")
    for f in sorted((ROOT / "awards").glob("*")):
        if f.is_file() and f.name not in used:
            warn(f"awards/{f.name}: awards.yml から使われていません")


def check_chara():
    rel = "_data/chara.yml"
    items = load_yaml_list(rel)
    if items is None:
        return
    used, names = set(), set()
    for i, c in enumerate(items, 1):
        name = c.get("name")
        label = f"{rel} {i}番目（{name or '?'}）"
        if not isinstance(name, str) or not name.strip():
            err(f"{label}: name がありません")
        elif name in names:
            err(f"{label}: name が他のキャラクターと重なっています（表情の記録に使うので重複不可）")
        names.add(name)
        height = c.get("height")
        if not isinstance(height, int) or not 100 <= height <= 800:
            err(f"{label}: height は表示の高さ（px）の整数にする（今: {height!r}）")
            height = None
        images = c.get("images")
        if not isinstance(images, list) or not images:
            err(f"{label}: images に画像のファイル名を1つ以上書く")
            continue
        for image in images:
            used.add(image)
            path = ROOT / "chara" / str(image)
            if not path.exists():
                err(f"{label}: chara/{image} がありません")
                continue
            (w, h), _ = image_info(path)
            if height:
                target = round(height * CHARA_RATIO)
                if h > target * 1.1:
                    err(f"{label}: chara/{image} の高さ {h}px は大きすぎます（目安 {target}px）。"
                        "高解像度の画像は公開リポジトリに入れない")
                elif h < target * 0.85:
                    warn(f"{label}: chara/{image} の高さ {h}px は小さめです（目安 {target}px）。ぼやける可能性")
    for f in sorted((ROOT / "chara").glob("*")):
        if not f.is_file():
            continue
        if f.suffix.lower() == ".png":
            err(f"chara/{f.name}: PNGは置かない（白背景のWebPに変換してから入れる）")
        try:
            _, has_alpha = image_info(f)
            if has_alpha:
                err(f"chara/{f.name}: 透過があります。白背景に焼き込んだ画像だけを入れる")
        except Exception:
            err(f"chara/{f.name}: 画像として読めません")
        if f.name not in used:
            warn(f"chara/{f.name}: chara.yml から使われていません")


def check_repo():
    for page in ("index.html",):
        src = (ROOT / page).read_text(encoding="utf-8")
        if not re.match(r"\A---\s*\n---\s*\n", src):
            err(f"{page}: 先頭の --- の2行がありません（お知らせなどが表示されなくなる）")
    # 404ページはどのURLでも表示されるので、画像やリンクは「/」から始まる書き方にする
    page404 = ROOT / "404.html"
    if page404.exists():
        src = page404.read_text(encoding="utf-8")
        for m in re.finditer(r'(?:src|href)="([^"]*)"', src):
            url = m.group(1)
            if not url.startswith(("/", "http://", "https://", "mailto:", "#", "data:")):
                err(f"404.html: {url} は「/」から始まる書き方にする（どのURLでも表示されるため）")
            elif url.startswith("/") and not url.startswith("//") and url != "/":
                if not (ROOT / url.lstrip("/").split("?")[0]).exists():
                    err(f"404.html: {url} のファイルがありません")
    config = yaml.safe_load((ROOT / "_config.yml").read_text(encoding="utf-8")) or {}
    excluded = set(config.get("exclude") or [])
    for f in ("README.md", "CLAUDE.md"):
        if (ROOT / f).exists() and f not in excluded:
            warn(f"_config.yml: exclude に {f} がありません（サイト上で公開されてしまう）")
    for f in ROOT.rglob("*"):
        if ".git" in f.parts or not f.is_file():
            continue
        rel = f.relative_to(ROOT)
        if f.suffix.lower() in FORBIDDEN_EXT:
            err(f"{rel}: 制作用のファイルは置かない")
        elif f.stat().st_size > 10 * 1024 * 1024:
            warn(f"{rel}: {f.stat().st_size // (1024 * 1024)}MB あります。圧縮できないか確認")


def check_render():
    try:
        import preview
        preview.render(ROOT / "index.html")
    except ImportError as e:
        warn(f"テンプレートの描画チェックを飛ばしました（{e.name} が入っていない）")
    except Exception as e:
        err(f"index.html: テンプレートの描画でエラー\n      {e}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true", help="追跡パラメータの警告を既存の項目にも出す")
    args = ap.parse_args()

    check_news(args.all)
    check_awards()
    check_chara()
    check_repo()
    if not errors:
        check_render()

    for m in errors:
        print(f"エラー: {m}")
    for m in warns:
        print(f"警告: {m}")
    print(f"\nエラー {len(errors)} 件 / 警告 {len(warns)} 件")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
