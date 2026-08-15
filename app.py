"""Мини-маркетплейс на Flask: каталог, товар, корзина, заказ, аккаунт."""

from __future__ import annotations

import json
from datetime import datetime
from functools import wraps
from pathlib import Path
from urllib.parse import urlparse

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

import auth_store
import mailer
from products import PRODUCTS, format_price, get_product

app = Flask(__name__)
app.secret_key = "dev-secret-change-me-for-production"

ORDERS_FILE = Path(__file__).parent / "orders.json"


def current_user() -> dict | None:
    user_id = session.get("user_id")
    if not user_id:
        return None
    return auth_store.find_user_by_id(int(user_id))


def login_user(user: dict) -> None:
    session["user_id"] = user["id"]
    session.permanent = True


def logout_user() -> None:
    session.pop("user_id", None)


def is_verified(user: dict | None = None) -> bool:
    user = user if user is not None else current_user()
    return bool(user and user.get("email_verified"))


def safe_next_url(target: str | None, fallback: str = "/") -> str:
    if not target:
        return fallback
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc:
        if parsed.path.startswith("/"):
            path = parsed.path
            if parsed.query:
                path = f"{path}?{parsed.query}"
            return path
        return fallback
    if not target.startswith("/"):
        return fallback
    return target


def require_account(view):
    """Нужен вход; если email не подтверждён — на страницу кода."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            flash("Чтобы пользоваться корзиной, войдите в аккаунт.", "error")
            if request.method == "POST":
                next_url = request.referrer or url_for("index")
            else:
                next_url = request.full_path if request.query_string else request.path
                next_url = next_url.rstrip("?")
            return redirect(url_for("login", next=safe_next_url(next_url, url_for("index"))))
        if not user.get("email_verified"):
            flash("Сначала подтвердите email кодом из письма.", "error")
            return redirect(url_for("verify_email"))
        return view(*args, **kwargs)

    return wrapped


def cart_items() -> list[dict]:
    raw = session.get("cart", {})
    items = []
    for product_id, quantity in raw.items():
        product = get_product(int(product_id))
        if not product or quantity < 1:
            continue
        line_total = product["price"] * quantity
        items.append(
            {
                "product": product,
                "quantity": quantity,
                "line_total": line_total,
                "line_total_fmt": format_price(line_total),
                "price_fmt": format_price(product["price"]),
            }
        )
    return items


def cart_total(items: list[dict] | None = None) -> int:
    items = items if items is not None else cart_items()
    return sum(item["line_total"] for item in items)


def cart_count() -> int:
    if not is_verified():
        return 0
    return sum(session.get("cart", {}).values())


def clear_cart() -> None:
    session.pop("cart", None)


@app.context_processor
def inject_globals():
    user = current_user()
    return {
        "cart_count": cart_count(),
        "format_price": format_price,
        "current_user": user,
        "is_verified": is_verified(user),
    }


@app.route("/")
def index():
    category = request.args.get("category", "").strip()
    products = PRODUCTS
    if category:
        products = [p for p in PRODUCTS if p["category"] == category]
    categories = sorted({p["category"] for p in PRODUCTS})
    return render_template(
        "index.html",
        products=products,
        categories=categories,
        active_category=category,
    )


@app.route("/product/<int:product_id>")
def product_page(product_id: int):
    product = get_product(product_id)
    if not product:
        flash("Товар не найден.", "error")
        return redirect(url_for("index"))
    return render_template(
        "product.html",
        product=product,
        price_fmt=format_price(product["price"]),
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user() and is_verified():
        return redirect(url_for("index"))

    form = {"username": "", "email": "", "password": ""}
    errors: dict[str, str] = {}

    if request.method == "POST":
        form = {
            "username": request.form.get("username", "").strip(),
            "email": request.form.get("email", "").strip(),
            "password": request.form.get("password", ""),
        }
        errors = auth_store.validate_register(
            form["username"], form["email"], form["password"]
        )
        if not errors:
            user, channel = auth_store.create_user(
                form["username"], form["email"], form["password"]
            )
            login_user(user)
            if channel == "smtp":
                flash(
                    "Аккаунт создан. Код пришёл на вашу почту (проверьте «Спам»).",
                    "ok",
                )
            else:
                flash(
                    "Аккаунт создан. Код смотрите в окне сервера (терминал), "
                    "на сайт он больше не выводится.",
                    "ok",
                )
            return redirect(url_for("verify_email"))

    return render_template("register.html", form=form, errors=errors)


@app.route("/login", methods=["GET", "POST"])
def login():
    next_url = safe_next_url(request.args.get("next") or request.form.get("next"))
    form = {"login": "", "password": ""}
    error = ""

    if request.method == "POST":
        form["login"] = request.form.get("login", "").strip()
        form["password"] = request.form.get("password", "")
        user, error = auth_store.authenticate(form["login"], form["password"])
        if user:
            login_user(user)
            if not user.get("email_verified"):
                flash("Войдите и подтвердите email кодом из письма.", "error")
                return redirect(url_for("verify_email"))
            flash(f'С возвращением, {user["username"]}!', "ok")
            return redirect(next_url or url_for("index"))

    return render_template(
        "login.html",
        form=form,
        error=error,
        next_url=next_url,
    )


@app.route("/logout", methods=["POST"])
def logout():
    logout_user()
    clear_cart()
    flash("Вы вышли из аккаунта.", "ok")
    return redirect(url_for("index"))


@app.before_request
def drop_guest_cart():
    """У гостей корзина не должна жить в сессии."""
    user = current_user()
    if not user or not user.get("email_verified"):
        if "cart" in session:
            clear_cart()


@app.route("/verify", methods=["GET", "POST"])
def verify_email():
    user = current_user()
    if not user:
        flash("Сначала зарегистрируйтесь или войдите.", "error")
        return redirect(url_for("login"))
    if user.get("email_verified"):
        flash("Email уже подтверждён.", "ok")
        return redirect(url_for("index"))

    error = ""
    if request.method == "POST":
        action = request.form.get("action", "verify")
        if action == "resend":
            ok, message = auth_store.resend_verification_code(user["id"])
            flash(message, "ok" if ok else "error")
            return redirect(url_for("verify_email"))

        code = request.form.get("code", "").strip()
        if not (code.isdigit() and len(code) == 4):
            error = "Введите ровно 4 цифры."
        else:
            ok, message = auth_store.verify_user_email(user["id"], code)
            if ok:
                flash(message, "ok")
                return redirect(url_for("index"))
            error = message

    return render_template(
        "verify.html",
        user=user,
        error=error,
        smtp_ready=mailer.smtp_configured(),
    )


@app.route("/cart/add/<int:product_id>", methods=["POST"])
@require_account
def add_to_cart(product_id: int):
    product = get_product(product_id)
    if not product:
        flash("Товар не найден.", "error")
        return redirect(url_for("index"))

    quantity = request.form.get("quantity", "1")
    try:
        quantity = max(1, min(99, int(quantity)))
    except ValueError:
        quantity = 1

    cart = session.get("cart", {})
    key = str(product_id)
    cart[key] = cart.get(key, 0) + quantity
    session["cart"] = cart
    flash(f'Добавлено в корзину: {product["name"]}', "ok")
    return redirect(request.referrer or url_for("cart"))


@app.route("/cart")
@require_account
def cart():
    items = cart_items()
    total = cart_total(items)
    return render_template(
        "cart.html",
        items=items,
        total=total,
        total_fmt=format_price(total),
    )


@app.route("/cart/update", methods=["POST"])
@require_account
def update_cart():
    cart_data = session.get("cart", {})
    for key, value in request.form.items():
        if not key.startswith("qty_"):
            continue
        product_id = key.removeprefix("qty_")
        try:
            qty = int(value)
        except ValueError:
            continue
        if qty <= 0:
            cart_data.pop(product_id, None)
        else:
            cart_data[product_id] = min(99, qty)
    session["cart"] = cart_data
    flash("Корзина обновлена.", "ok")
    return redirect(url_for("cart"))


@app.route("/cart/remove/<int:product_id>", methods=["POST"])
@require_account
def remove_from_cart(product_id: int):
    cart_data = session.get("cart", {})
    cart_data.pop(str(product_id), None)
    session["cart"] = cart_data
    flash("Товар удалён из корзины.", "ok")
    return redirect(url_for("cart"))


@app.route("/checkout", methods=["GET", "POST"])
@require_account
def checkout():
    items = cart_items()
    if not items:
        flash("Корзина пуста — добавьте товары перед заказом.", "error")
        return redirect(url_for("index"))

    user = current_user()
    total = cart_total(items)
    errors: dict[str, str] = {}
    form = {
        "name": user["username"] if user else "",
        "email": user["email"] if user else "",
        "address": "",
        "comment": "",
    }

    if request.method == "POST":
        form = {key: request.form.get(key, "").strip() for key in form}
        if len(form["name"]) < 2:
            errors["name"] = "Укажите имя."
        if form["email"] and "@" not in form["email"]:
            errors["email"] = "Некорректный email."
        if len(form["address"]) < 5:
            errors["address"] = "Укажите адрес доставки."

        if not errors:
            order = {
                "id": datetime.now().strftime("%Y%m%d-%H%M%S"),
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "user_id": user["id"] if user else None,
                "customer": form,
                "items": [
                    {
                        "id": item["product"]["id"],
                        "name": item["product"]["name"],
                        "price": item["product"]["price"],
                        "quantity": item["quantity"],
                        "line_total": item["line_total"],
                    }
                    for item in items
                ],
                "total": total,
            }
            _save_order(order)
            session["cart"] = {}
            return render_template(
                "order_success.html",
                order=order,
                total_fmt=format_price(total),
            )

    return render_template(
        "checkout.html",
        items=items,
        total_fmt=format_price(total),
        form=form,
        errors=errors,
    )


def _save_order(order: dict) -> None:
    orders = []
    if ORDERS_FILE.exists():
        try:
            orders = json.loads(ORDERS_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            orders = []
    orders.append(order)
    ORDERS_FILE.write_text(
        json.dumps(orders, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)
