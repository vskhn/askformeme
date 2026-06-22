"""
Сборка поискового индекса по мемам.

Для каждого мема:
  1. скачивает картинку (кэш в data/images/{id}.jpg)
  2. распознаёт текст внутри картинки через easyocr (рус + англ)
  3. собирает searchable-текст = подпись + OCR-текст + хэштеги

Скрипт резюмируемый: уже обработанные мемы (есть в index.json) пропускаются,
прогресс сохраняется каждые SAVE_EVERY штук. Можно прерывать и запускать снова.

  ./venv/bin/python build_index.py            # весь канал
  ./venv/bin/python build_index.py --limit 50 # только первые 50 (для теста)
"""

import argparse
import json
import os
import time
from pathlib import Path

import certifi
import requests

# macOS Python без системных CA -> easyocr не может скачать модели по HTTPS.
# Указываем валидный bundle из certifi (проверка SSL остаётся включённой).
os.environ.setdefault("SSL_CERT_FILE", certifi.where())
os.environ.setdefault("CURL_CA_BUNDLE", certifi.where())

DATA = Path(__file__).parent / "data"
RAW = DATA / "memes_raw.json"
INDEX = DATA / "index.json"
IMG_DIR = DATA / "images"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
SAVE_EVERY = 10

_reader = None


def get_reader():
    global _reader
    if _reader is None:
        import easyocr

        # gpu=False — на CPU; рус и англ в одной (кириллица + латиница совместимы)
        _reader = easyocr.Reader(["ru", "en"], gpu=False, verbose=False)
    return _reader


def load_index() -> dict:
    if INDEX.exists():
        return {int(k): v for k, v in json.loads(INDEX.read_text("utf-8")).items()}
    return {}


def save_index(idx: dict):
    INDEX.write_text(
        json.dumps({str(k): v for k, v in idx.items()}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def download(meme: dict) -> Path | None:
    path = IMG_DIR / f"{meme['id']}.jpg"
    if path.exists() and path.stat().st_size > 0:
        return path
    try:
        r = requests.get(meme["image_url"], headers={"User-Agent": UA}, timeout=30)
        r.raise_for_status()
        path.write_bytes(r.content)
        return path
    except Exception as e:
        print(f"  [{meme['id']}] ошибка скачивания: {e}", flush=True)
        return None


def ocr(path: Path) -> str:
    try:
        reader = get_reader()
        lines = reader.readtext(str(path), detail=0, paragraph=True)
        return " ".join(lines).strip()
    except Exception as e:
        print(f"  OCR ошибка {path.name}: {e}", flush=True)
        return ""


def build_search_text(caption: str, ocr_text: str, tags: list) -> str:
    parts = [caption, ocr_text, " ".join(tags)]
    return "  ".join(p for p in parts if p).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    memes = json.loads(RAW.read_text("utf-8"))
    if args.limit:
        memes = memes[: args.limit]

    IMG_DIR.mkdir(parents=True, exist_ok=True)
    idx = load_index()

    todo = [m for m in memes if m["id"] not in idx]
    print(f"Всего мемов: {len(memes)}, уже в индексе: {len(idx)}, обработать: {len(todo)}")
    if not todo:
        print("Нечего делать — индекс полный.")
        return

    t0 = time.time()
    for i, meme in enumerate(todo, 1):
        path = download(meme)
        ocr_text = ocr(path) if path else ""
        search_text = build_search_text(meme["caption"], ocr_text, meme["tags"])
        idx[meme["id"]] = {
            "id": meme["id"],
            "image_url": meme["image_url"],
            "link": meme["link"],
            "caption": meme["caption"],
            "ocr": ocr_text,
            "tags": meme["tags"],
            "text": search_text,
        }

        if i % SAVE_EVERY == 0 or i == len(todo):
            save_index(idx)
            rate = i / (time.time() - t0)
            eta = (len(todo) - i) / rate if rate else 0
            print(
                f"  [{i}/{len(todo)}] id={meme['id']} "
                f"ocr={repr(ocr_text[:45])} | {rate:.2f}/с, ETA {eta/60:.1f}мин",
                flush=True,
            )

    save_index(idx)
    print(f"\nГотово. В индексе {len(idx)} мемов -> {INDEX}")


if __name__ == "__main__":
    main()
