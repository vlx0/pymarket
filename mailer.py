"""Отправка кода подтверждения на настоящий email (SMTP)."""

from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from pathlib import Path


def _load_dotenv() -> None:
    env_path = Path(__file__).parent / ".env"
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv()


def smtp_configured() -> bool:
    return bool(os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER"))


def send_verification_code(to_email: str, username: str, code: str) -> tuple[bool, str]:
    """
    Шлёт код на email через SMTP.
    Код никогда не показывается на сайте — только в письме (или в терминале сервера, если SMTP не настроен).
    """
    subject = "Код подтверждения PyMarket"
    body = (
        f"Здравствуйте, {username}!\n\n"
        f"Ваш код подтверждения email: {code}\n\n"
        "Введите эти 4 цифры на сайте PyMarket.\n"
        "Если вы не регистрировались — проигнорируйте письмо.\n"
    )

    if not smtp_configured():
        # Локальный режим: код только у того, кто запустил сервер (в терминале).
        print("\n========== PyMarket ==========")
        print(f"Код для {to_email}: {code}")
        print("Настройте SMTP в файле .env, чтобы письмо уходило на Gmail.")
        print("==============================\n")
        return True, "console"

    host = os.environ["SMTP_HOST"]
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ["SMTP_USER"]
    password = os.environ.get("SMTP_PASSWORD", "")
    mail_from = os.environ.get("SMTP_FROM", user)
    use_tls = os.environ.get("SMTP_TLS", "1") != "0"

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = mail_from
    message["To"] = to_email
    message.set_content(body)

    try:
        with smtplib.SMTP(host, port, timeout=20) as smtp:
            if use_tls:
                smtp.starttls()
            smtp.login(user, password)
            smtp.send_message(message)
        return True, "smtp"
    except Exception as exc:  # noqa: BLE001 — показываем понятную ошибку пользователю
        print(f"[PyMarket] не удалось отправить письмо: {exc}")
        # Запасной вариант только в терминал сервера — не на веб-страницу
        print(f"[PyMarket] код для {to_email}: {code}")
        return False, str(exc)
