#!/usr/bin/env python3
"""画像をサイト用に変換する（README のルールどおり）。

選出歴のロゴ:
    python3 _tools/images.py award 元画像 awards/bitsummit-2027.webp
    余白を切り詰め → 高さ192px → WebP（透過は保持）。縦横比から scale の目安を表示する

キャラクター:
    python3 _tools/images.py chara 元画像 chara/kia-angry.webp --height 383
    余白を切り詰め → 白背景に焼き込み（透過なし）→ 高さ = 表示の高さ × 1.25 → WebP
    --height は chara.yml の height（教師355・キア383・ポーラ260・車掌428）

元画像（透過PNG・高解像度）はリポジトリの外に置き、コミットしないこと。

必要なもの: pip install --break-system-packages pillow
"""
import argparse
import pathlib
import sys

from PIL import Image, ImageChops

AWARD_HEIGHT = 192
CHARA_RATIO = 1.25


def has_transparency(im):
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        return im.convert("RGBA").getchannel("A").getextrema()[0] < 255
    return False


def trim(im):
    """透明な余白、または白に近い余白を切り詰める。"""
    rgba = im.convert("RGBA")
    if has_transparency(im):
        bbox = rgba.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    else:
        rgb = rgba.convert("RGB")
        diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, (255, 255, 255)))
        bbox = diff.convert("L").point(lambda v: 255 if v > 12 else 0).getbbox()
    return rgba.crop(bbox) if bbox else rgba


def resize_to_height(im, height):
    w = max(1, round(im.width * height / im.height))
    return im.resize((w, height), Image.LANCZOS)


def suggest_scale(w, h):
    """既存の6つのロゴの値から求めた目安（正方形に近いほど1、横長ほど小さく）。"""
    ratio = w / h
    return round(min(1.0, max(0.7, 1 - 0.17 * (ratio - 1.1))), 2)


def award(src, dst):
    im = Image.open(src)
    transparent = has_transparency(im)
    out = resize_to_height(trim(im), AWARD_HEIGHT)
    out.save(dst, "WEBP", quality=90, method=6)
    print(f"{dst}: {out.width}x{out.height}px")
    print(f"scale の目安: {suggest_scale(out.width, out.height)}")
    if not transparent:
        print("警告: 元画像の背景が透明ではありません。黒い帯の上に四角い背景が出ます。透過版をもらえないか確認してください")


def chara(src, dst, display_height):
    im = Image.open(src)
    trimmed = trim(im)
    white = Image.new("RGBA", trimmed.size, (255, 255, 255, 255))
    flat = Image.alpha_composite(white, trimmed).convert("RGB")
    target = round(display_height * CHARA_RATIO)
    if flat.height < target:
        print(f"警告: 元画像の高さ {flat.height}px が目安 {target}px より小さいので、拡大します（ぼやける可能性）")
    out = resize_to_height(flat, target)
    out.save(dst, "WEBP", quality=85, method=6)
    print(f"{dst}: {out.width}x{out.height}px（表示の高さ {display_height}px × {CHARA_RATIO}）、白背景・透過なし")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="kind", required=True)
    a = sub.add_parser("award", help="選出歴のロゴ")
    a.add_argument("src")
    a.add_argument("dst")
    c = sub.add_parser("chara", help="キャラクターの表情")
    c.add_argument("src")
    c.add_argument("dst")
    c.add_argument("--height", type=int, required=True, help="chara.yml の height（表示の高さ px）")
    args = ap.parse_args()

    dst = pathlib.Path(args.dst)
    if dst.suffix.lower() != ".webp":
        sys.exit("出力ファイル名は .webp にしてください")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if args.kind == "award":
        award(args.src, dst)
    else:
        chara(args.src, dst, args.height)


if __name__ == "__main__":
    main()
