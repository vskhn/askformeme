"""
Скрейпер канала t.me/s/answerwithmem.

Проходит по всем постам через публичный веб-превью (?before=ID),
вытаскивает из каждого поста с картинкой: id, прямой URL картинки,
подпись, хэштеги и ссылку на оригинальный пост.

Результат -> data/memes_raw.json
"""

import json
import re
import sys
import time
from html import unescape
from pathlib import Path

import requests

CHANNEL = "answerwithmem"
BASE = f"https://t.me/s/{CHANNEL}"
OUT = Path(__file__).parent / "data" / "memes_raw.json"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"

# Один блок поста в HTML превью
POST_RE = re.compile(
    r'<div class="tgme_widget_message[ "].*?data-post="%s/(\d+)".*?(?=<div class="tgme_widget_message[ "]|</section>)'
    % CHANNEL,
    re.S,
)
PHOTO_RE = re.compile(r"background-image:url\('([^']+)'\)")
TEXT_RE = re.compile(
    r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', re.S
)
TAG_STRIP = re.compile(r"<[^>]+>")


def clean_text(html: str) -> str:
    html = html.replace("<br/>", "\n").replace("<br>", "\n")
    text = TAG_STRIP.sub("", html)
    return unescape(text).strip()


def parse_page(html: str):
    posts = []
    for block in POST_RE.finditer(html):
        msg_id = int(block.group(1))
        chunk = block.group(0)

        # Берём только посты, где есть картинка-фото (не видео)
        photos = PHOTO_RE.findall(chunk)
        # Фото-обёртка отличается от аватарок: фото лежит в *_photo_wrap
        photo_urls = [
            u
            for u in photos
            if "telesco.pe/file" in u or "cdn-telegram.org/file" in u
        ]
        # Аватарки тоже на cdn, отсекаем их по классу: оставляем только если
        # в чанке есть photo_wrap рядом с этим url
        if "tgme_widget_message_photo_wrap" not in chunk:
            continue
        if not photo_urls:
            continue
        # Первый url из photo_wrap — он идёт после класса photo_wrap
        wrap_match = re.search(
            r'tgme_widget_message_photo_wrap[^>]*style="[^"]*background-image:url\(\'([^\']+)\'\)',
            chunk,
        )
        image_url = wrap_match.group(1) if wrap_match else photo_urls[-1]

        text_match = TEXT_RE.search(chunk)
        caption = clean_text(text_match.group(1)) if text_match else ""
        tags = re.findall(r"#(\w+)", caption)

        posts.append(
            {
                "id": msg_id,
                "image_url": image_url,
                "caption": caption,
                "tags": tags,
                "link": f"https://t.me/{CHANNEL}/{msg_id}",
            }
        )
    return posts


def scrape(max_pages: int | None = None):
    session = requests.Session()
    session.headers.update({"User-Agent": UA})

    seen = {}
    before = None
    page = 0
    while True:
        url = BASE if before is None else f"{BASE}?before={before}"
        r = session.get(url, timeout=30)
        r.raise_for_status()
        posts = parse_page(r.text)
        if not posts:
            break

        new = 0
        for p in posts:
            if p["id"] not in seen:
                seen[p["id"]] = p
                new += 1

        min_id = min(p["id"] for p in posts)
        page += 1
        print(
            f"  страница {page}: постов с фото {len(posts)}, "
            f"новых {new}, всего {len(seen)}, before -> {min_id}",
            flush=True,
        )

        if new == 0:
            break
        before = min_id
        if max_pages and page >= max_pages:
            break
        time.sleep(0.5)

    return sorted(seen.values(), key=lambda p: p["id"], reverse=True)


def main():
    max_pages = int(sys.argv[1]) if len(sys.argv) > 1 else None
    print(f"Скрейплю @{CHANNEL}" + (f" (макс {max_pages} страниц)" if max_pages else ""))
    memes = scrape(max_pages)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(memes, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nГотово: {len(memes)} мемов с картинками -> {OUT}")


if __name__ == "__main__":
    main()
