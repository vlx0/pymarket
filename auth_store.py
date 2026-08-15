"""Пользователи, пароли и коды подтверждения email."""

from __future__ import annotations

import json
import random
import re
from datetime import datetime
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

from mailer import send_verification_code

DATA_DIR = Path(__file__).parent
USERS_FILE = DATA_DIR / "users.json"

USERNAME_RE = re.compile(r"^[A-Za-zА-Яа-яЁё0-9_]{3,32}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def _save_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_users() -> list[dict]:
    return _load_json(USERS_FILE, [])


def save_users(users: list[dict]) -> None:
    _save_json(USERS_FILE, users)


def find_user_by_id(user_id: int) -> dict | None:
    for user in load_users():
        if user["id"] == user_id:
            return user
    return None


def find_user_by_username(username: str) -> dict | None:
    username_l = username.strip().lower()
    for user in load_users():
        if user["username"].lower() == username_l:
            return user
    return None


def find_user_by_email(email: str) -> dict | None:
    email_l = email.strip().lower()
    for user in load_users():
        if user["email"].lower() == email_l:
            return user
    return None


def validate_register(username: str, email: str, password: str) -> dict[str, str]:
    errors: dict[str, str] = {}
    username = username.strip()
    email = email.strip()

    if not USERNAME_RE.match(username):
        errors["username"] = "Имя: 3–32 символа (буквы, цифры, _)."
    elif find_user_by_username(username):
        errors["username"] = "Такое имя уже занято."

    if not EMAIL_RE.match(email):
        errors["email"] = "Укажите корректный email."
    elif find_user_by_email(email):
        errors["email"] = "Этот email уже зарегистрирован."

    if len(password) < 6:
        errors["password"] = "Пароль не короче 6 символов."

    return errors


def create_user(username: str, email: str, password: str) -> tuple[dict, str]:
    users = load_users()
    next_id = max((u["id"] for u in users), default=0) + 1
    code = f"{random.randint(0, 9999):04d}"
    user = {
        "id": next_id,
        "username": username.strip(),
        "email": email.strip().lower(),
        "password_hash": generate_password_hash(password),
        "email_verified": False,
        "verify_code": code,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    users.append(user)
    save_users(users)
    _ok, channel = send_verification_code(user["email"], user["username"], code)
    return user, channel


def verify_user_email(user_id: int, code: str) -> tuple[bool, str]:
    users = load_users()
    for user in users:
        if user["id"] != user_id:
            continue
        if user.get("email_verified"):
            return True, "Email уже подтверждён."
        if code.strip() != str(user.get("verify_code") or ""):
            return False, "Неверный код. Проверьте письмо на своей почте."
        user["email_verified"] = True
        user["verify_code"] = None
        save_users(users)
        return True, "Email подтверждён."
    return False, "Пользователь не найден."


def resend_verification_code(user_id: int) -> tuple[bool, str]:
    users = load_users()
    for user in users:
        if user["id"] != user_id:
            continue
        if user.get("email_verified"):
            return False, "Email уже подтверждён."
        code = f"{random.randint(0, 9999):04d}"
        user["verify_code"] = code
        save_users(users)
        ok, channel = send_verification_code(user["email"], user["username"], code)
        if channel == "console":
            return True, "Новый код отправлен в окно сервера (терминал)."
        if ok:
            return True, "Новый код отправлен на вашу почту."
        return True, "SMTP не сработал — код в окне сервера (терминал)."
    return False, "Пользователь не найден."


def authenticate(login: str, password: str) -> tuple[dict | None, str]:
    """Вход по имени пользователя или email + пароль."""
    login = login.strip()
    user = find_user_by_username(login) or find_user_by_email(login)
    if not user or not check_password_hash(user["password_hash"], password):
        return None, "Неверный логин или пароль."
    return user, ""
