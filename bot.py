"""
Telegram-бот: отвечает мемом из канала @answerwithmem на текстовый запрос.

Пользователь пишет вопрос/слова -> бот ищет подходящий мем в индексе
(подпись + распознанный текст с картинки) -> присылает картинку и ссылку
на оригинальный пост.

Запуск:
    ./venv/bin/python bot.py

Зависит от data/index.json, который собирает build_index.py.
"""

import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import requests
import urllib3
from dotenv import load_dotenv

from search import MemeSearch

# Учебный проект: глушим SSL-варнинги (см. CLAUDE.md). verify=False только локально.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

load_dotenv(Path(__file__).parent / ".env")
TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    sys.exit("Нет BOT_TOKEN — задай переменную окружения BOT_TOKEN (локально в .env)")

API = f"https://api.telegram.org/bot{TOKEN}"
VERIFY_SSL = False  # учебный проект

WELCOME = (
    "Привет! Я отвечаю мемом из канала @answerwithmem 🖼\n\n"
    "Напиши вопрос или просто слова — найду подходящий мем.\n"
    "Например: «понедельник», «дедлайн горит», «кофе».\n\n"
    "/random — случайный мем"
)
NOT_FOUND = (
    "Не нашёл мем под этот запрос 😕\n"
    "Попробуй другие слова — я ищу по тексту на самих мемах.\n"
    "Или жми /random."
)


def api(method: str, **params):
    r = requests.post(f"{API}/{method}", data=params, timeout=60, verify=VERIFY_SSL)
    return r.json()


def send_message(chat_id, text):
    return api("sendMessage", chat_id=chat_id, text=text, disable_web_page_preview=True)


def send_meme(chat_id, meme, score=None):
    """Отправляем картинку мема по прямому URL + ссылку на пост."""
    caption_parts = []
    if meme.get("caption"):
        caption_parts.append(meme["caption"][:200])
    caption_parts.append(f'<a href="{meme["link"]}">📎 пост в канале</a>')
    caption = "\n\n".join(caption_parts)

    res = api(
        "sendPhoto",
        chat_id=chat_id,
        photo=meme["image_url"],
        caption=caption,
        parse_mode="HTML",
    )
    if not res.get("ok"):
        # запасной вариант: вдруг URL протух — шлём ссылкой
        send_message(chat_id, f'Мем: {meme["link"]}')
    return res


def handle_message(msg, search: MemeSearch):
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    if not text:
        send_message(chat_id, "Пришли текст — слова или вопрос, и я найду мем 🙂")
        return

    if text.startswith("/start"):
        send_message(chat_id, WELCOME)
        return
    if text.startswith("/help"):
        send_message(chat_id, WELCOME)
        return
    if text.startswith("/random"):
        meme = search.random_meme(_seed=int(time.time() * 1000) % 1_000_000)
        if meme:
            print(f"[{chat_id}] /random -> id={meme['id']}", flush=True)
            send_meme(chat_id, meme)
        else:
            send_message(chat_id, "Индекс ещё пуст, зайди попозже.")
        return

    search.maybe_reload()  # подхватить дособранный индекс
    result = search.best(text)
    if result:
        score, meme = result
        print(f"[{chat_id}] {text!r} -> id={meme['id']} score={score:.2f}", flush=True)
        send_meme(chat_id, meme, score)
    else:
        print(f"[{chat_id}] {text!r} -> НЕ НАЙДЕНО", flush=True)
        send_message(chat_id, NOT_FOUND)


class _HealthHandler(BaseHTTPRequestHandler):
    """Отвечает 200 на любой GET — нужно для хостинга (Render) и keep-alive пингера."""

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("askformeme bot is alive\n".encode("utf-8"))

    def log_message(self, *args):
        pass  # не засоряем лог пингами


def start_health_server():
    """На хостингах вроде Render процесс обязан слушать порт из $PORT.
    Поднимаем лёгкий HTTP-сервер в фоне; сюда же стучится keep-alive пингер."""
    port = os.getenv("PORT")
    if not port:
        return  # локально порт не нужен
    server = HTTPServer(("0.0.0.0", int(port)), _HealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Health-сервер слушает порт {port}", flush=True)


def main():
    start_health_server()
    search = MemeSearch()
    print(f"Индекс загружен: {len(search.memes)} мемов")

    me = api("getMe")
    if not me.get("ok"):
        sys.exit(f"getMe failed: {me}")
    print(f"Бот @{me['result']['username']} запущен. Жду сообщения…")

    offset = None
    # сбрасываем накопившиеся апдейты, чтобы не отвечать на старое
    drop = api("getUpdates", offset=-1, timeout=0)
    if drop.get("ok") and drop["result"]:
        offset = drop["result"][-1]["update_id"] + 1

    while True:
        try:
            resp = api("getUpdates", offset=offset, timeout=30)
        except requests.RequestException as e:
            print("getUpdates error:", e)
            time.sleep(3)
            continue
        if not resp.get("ok"):
            print("getUpdates not ok:", resp)
            time.sleep(3)
            continue

        for upd in resp["result"]:
            offset = upd["update_id"] + 1
            msg = upd.get("message") or upd.get("edited_message")
            if not msg:
                continue
            try:
                handle_message(msg, search)
            except Exception as e:
                print("handler error:", e)


if __name__ == "__main__":
    main()
