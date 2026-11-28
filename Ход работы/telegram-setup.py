"""Bind a new Telegram bot to the operator who sends a one-time phrase."""

import getpass
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import socket
import time


def telegram(token, method, parameters):
    # Keep the Telegram hostname for TLS and use Hermes' documented fallback IP.
    connection = HTTPSConnection("api.telegram.org", timeout=20)
    connection._create_connection = lambda address, timeout, source: socket.create_connection(
        ("149.154.167.220", address[1]), timeout, source
    )
    try:
        connection.request(
            "POST",
            f"/bot{token}/{method}",
            body=json.dumps(parameters),
            headers={"Content-Type": "application/json"},
        )
        with connection.getresponse() as response:
            if response.status != 200:
                raise SystemExit(
                    f"Telegram API вернул HTTP {response.status}. Проверьте токен и что бот ещё не запущен."
                )
            result = json.load(response)
    except (HTTPException, OSError, ValueError) as error:
        raise SystemExit(f"Запрос к Telegram API не выполнен ({type(error).__name__}).") from None
    finally:
        connection.close()
    if not result.get("ok"):
        raise SystemExit("Telegram API отклонил запрос.")
    return result["result"]


def main():
    path = Path.home() / ".config/webpython-lab2/credentials.env"
    if path.exists() and path.stat().st_size:
        raise SystemExit(f"Учётные данные уже есть в {path}.")
    token = getpass.getpass("Токен от @BotFather (ввод скрыт): ").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise SystemExit("Неверный формат токена.")
    bot = telegram(token, "getMe", {})
    phrase = "lab2-" + secrets.token_hex(8)
    print(f"Откройте @{bot['username']} в Telegram, нажмите Start и отправьте:\n{phrase}", flush=True)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        for update in telegram(token, "getUpdates", {"timeout": 10, "allowed_updates": ["message"]}):
            message = update.get("message", {})
            if message.get("chat", {}).get("type") != "private" or message.get("text") != phrase:
                continue
            operator = message["from"]["id"]
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            temp = path.with_suffix(".pending")
            descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w") as stream:
                stream.write(f"TELEGRAM_BOT_TOKEN={token}\nTELEGRAM_ALLOWED_USERS={operator}\n")
            temp.replace(path)
            telegram(token, "getUpdates", {"offset": update["update_id"] + 1, "timeout": 0})
            print("Токен и ID сохранены. В этой сессии больше ничего вводить не нужно.")
            return
        time.sleep(1)
    raise SystemExit("За три минуты контрольная фраза не получена. Запустите скрипт повторно.")


if __name__ == "__main__":
    main()
