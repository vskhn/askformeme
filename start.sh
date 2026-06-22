#!/bin/bash
# Запуск мем-бота локально.
# Убивает старый процесс бота (правило проекта) и поднимает новый.
#   ./start.sh          — запустить в фоне (лог в data/bot.log)
#   ./start.sh fg       — запустить в текущем терминале (видно вывод)

cd "$(dirname "$0")" || exit 1

echo "Останавливаю старого бота, если запущен…"
pkill -f "Telegram-meme-bot.*bot.py" 2>/dev/null
sleep 2

if [ "$1" = "fg" ]; then
    exec ./venv/bin/python bot.py
else
    PYTHONUNBUFFERED=1 nohup ./venv/bin/python bot.py > data/bot.log 2>&1 &
    sleep 3
    echo "Бот запущен в фоне (PID $!). Лог: data/bot.log"
    tail -2 data/bot.log
fi
