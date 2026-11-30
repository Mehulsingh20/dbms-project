import os
import secrets
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory, session
from mysql.connector import Error, IntegrityError
from werkzeug.exceptions import RequestEntityTooLarge

from auth import hash_password, verify_password
from product_images import (
    ASSETS,
    IMAGE_LIMIT,
    SEED_IMAGES,
    UPLOADS,
    migrate_product_images,
    new_upload_path,
    read_upload,
    upload_name,
    write_upload,
)
from store_db import CATALOG, StoreError, cancel_order, cart_items, database, line_amount, lock_cart, place_order

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "storefront"
app = Flask(__name__, static_folder=None)
app.config.update(
    SECRET_KEY=os.environ.get("ECOMMERCE_SESSION_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_NAME="market_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    TRUSTED_HOSTS=["127.0.0.1", "localhost"],
    MAX_CONTENT_LENGTH=64 * 1024,
)


@app.before_request
def require_json():
    if request.path.startswith("/api/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        if request.endpoint == "save_product" and request.mimetype == "multipart/form-data":
            if request.headers.get("X-Storefront-Upload") != "1":
                raise StoreError("Invalid product upload request.", 415)
            request.max_content_length = IMAGE_LIMIT + 64 * 1024
            return
        if not request.is_json:
            raise StoreError("Send an application/json request.", 415)


@app.errorhandler(RequestEntityTooLarge)
def request_too_large(error):
    return jsonify(error="The request is too large. Product images can be up to 5 MB."), error.code


@app.errorhandler(StoreError)
def store_error(error):
    return jsonify(error=str(error)), error.status


@app.errorhandler(Error)
def database_error(error):
    app.logger.warning("Storefront database error %s", error.errno)
    if error.errno in (1205, 1213):
        return jsonify(error="Another update was in progress. Review your changes and try again."), 409
    return jsonify(error="The database could not complete the request."), 503


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise StoreError("Invalid request.")
    return data


def field(data, key, limit, required=True):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value.strip()) > limit or (required and not value.strip()):
        raise StoreError(f"Enter a valid {key.replace('_', ' ')}.")
    return value.strip()


def integer(value, minimum=0, maximum=2147483647):
    if type(value) is not int or not minimum <= value <= maximum:
        raise StoreError(f"Enter a whole number between {minimum} and {maximum}.")
    return value


def decimal_value(value, maximum):
    try:
        amount = Decimal(str(value))
        if amount.is_finite() and 0 <= amount <= maximum and amount == amount.quantize(Decimal(".01")):
            return amount
    except InvalidOperation:
        pass
    raise StoreError(f"Enter a value between 0 and {maximum} with up to two decimal places.")


def current_user(cursor, role=None, optional=False):
    user_id = session.get("user_id")
    if user_id:
        cursor.execute("SELECT user_id, full_name, email, role FROM users WHERE user_id = %s", (user_id,))
        user = cursor.fetchone()
        if user:
            if role and user["role"] != role:
                raise StoreError("You do not have access to this area.", 403)
            return user
    if optional:
        return None
    raise StoreError("Sign in to continue.", 401)


@app.get("/")
def home():
    return send_from_directory(FRONTEND, "index.html")


@app.get("/store.css")
def stylesheet():
    return send_from_directory(FRONTEND, "store.css")


@app.get("/store.js")
def javascript():
    return send_from_directory(FRONTEND / "build", "store.js")


@app.get("/product-image.webp")
def product_image():
    return send_from_directory(ASSETS, SEED_IMAGES["ELEC001"])


@app.get("/product-images/<kind>/<filename>")
def stored_product_image(kind, filename):
    if kind == "assets" and filename in SEED_IMAGES.values():
        return send_from_directory(ASSETS, filename)
    if kind == "uploads" and upload_name(f"uploads/{filename}"):
        return send_from_directory(UPLOADS, filename)
    raise StoreError("Image not found.", 404)


@app.get("/api/catalog")
def catalog():
    with database() as cursor:
        cursor.execute(CATALOG + " ORDER BY p.product_id")
        products = cursor.fetchall()
        for product in products:
            product["unit_total"] = line_amount(product, 1)
        cursor.execute("SELECT category_id, category_name FROM categories ORDER BY category_name")
        return jsonify(products=products, categories=cursor.fetchall())


@app.get("/api/session")
def get_session():
    if not session.get("user_id"):
        return jsonify(user=None)
    with database() as cursor:
        return jsonify(user=current_user(cursor, optional=True))


@app.post("/api/login")
def login():
    data = body()
    email = field(data, "email", 150)
    password = data.get("password")
    if not isinstance(password, str) or not 1 <= len(password.encode("utf-8")) <= 72:
        raise StoreError("Invalid email or password.", 401)
    with database() as cursor:
        cursor.execute(
            "SELECT user_id, full_name, email, role, password_hash FROM users WHERE email = %s",
            (email,),
        )
        user = cursor.fetchone()
        try:
            valid = user and verify_password(password, user.pop("password_hash"))
        except ValueError:
            valid = False
        if not valid:
            raise StoreError("Invalid email or password.", 401)
    session.clear()
    session["user_id"] = user["user_id"]
    return jsonify(user=user)


@app.post("/api/register")
def register():
    data = body()
    name = field(data, "full_name", 100)
    email = field(data, "email", 150)
    phone = field(data, "phone", 20, required=False)
    password = data.get("password")
    if not isinstance(password, str) or len(password) < 8 or len(password.encode("utf-8")) > 72:
        raise StoreError("Use at least 8 characters and no more than 72 UTF-8 bytes for your password.")
    if password != data.get("confirm_password"):
        raise StoreError("The passwords do not match. Enter the same password in both fields.")
    local, separator, domain = email.partition("@")
    if not local or not separator or "." not in domain or "@" in domain or any(c.isspace() for c in email):
        raise StoreError("Enter a valid email address.")
    try:
        with database() as cursor:
            cursor.execute(
                "INSERT INTO users (full_name, email, phone, password_hash) VALUES (%s, %s, %s, %s)",
                (name, email, phone or None, hash_password(password)),
            )
            user = dict(user_id=cursor.lastrowid, full_name=name, email=email, role="CUSTOMER")
    except IntegrityError as error:
        if error.errno == 1062:
            raise StoreError("An account already exists for this email.", 409) from error
        raise
    session.clear()
    session["user_id"] = user["user_id"]
    return jsonify(user=user), 201


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


def cart_payload(items):
    for item in items:
        item["line_total"] = line_amount(item, item["quantity"])
    return jsonify(items=items, total=sum((item["line_total"] for item in items), Decimal("0.00")))


@app.get("/api/cart")
def get_cart():
    with database() as cursor:
        user = current_user(cursor, "CUSTOMER")
        cursor.execute("SELECT cart_id FROM carts WHERE user_id = %s", (user["user_id"],))
        cart = cursor.fetchone()
        return cart_payload(cart_items(cursor, cart["cart_id"]) if cart else [])


@app.put("/api/cart/<int:product_id>")
def set_cart_item(product_id):
    quantity = integer(body().get("quantity"), 0, 9999)
    with database() as cursor:
        user = current_user(cursor, "CUSTOMER")
        cart_id = lock_cart(cursor, user["user_id"])
        if quantity:
            cursor.execute("SELECT product_id FROM products WHERE product_id = %s", (product_id,))
            if not cursor.fetchone():
                raise StoreError("This product is no longer available.", 404)
            cursor.execute(
                """INSERT INTO cart_items (cart_id, product_id, quantity) VALUES (%s, %s, %s)
                   ON DUPLICATE KEY UPDATE quantity = %s""",
                (cart_id, product_id, quantity, quantity),
            )
        else:
            cursor.execute("DELETE FROM cart_items WHERE cart_id = %s AND product_id = %s", (cart_id, product_id))
        return cart_payload(cart_items(cursor, cart_id))


@app.post("/api/cart/merge")
def merge_cart():
    items = body().get("items")
    if not isinstance(items, list) or len(items) > 500:
        raise StoreError("Invalid guest cart.")
    with database() as cursor:
        user = current_user(cursor, "CUSTOMER")
        cart_id = lock_cart(cursor, user["user_id"])
        skipped = []
        for item in items:
            if not isinstance(item, dict):
                raise StoreError("Invalid guest cart item.")
            product_id = integer(item.get("product_id"), 1)
            quantity = integer(item.get("quantity"), 1, 9999)
            cursor.execute("SELECT product_id FROM products WHERE product_id = %s", (product_id,))
            if not cursor.fetchone():
                skipped.append(product_id)
                continue
            cursor.execute(
                """INSERT INTO cart_items (cart_id, product_id, quantity) VALUES (%s, %s, %s)
                   ON DUPLICATE KEY UPDATE quantity = GREATEST(quantity, %s)""",
                (cart_id, product_id, quantity, quantity),
            )
        return jsonify(skipped=skipped)


@app.post("/api/checkout")
def checkout():
    data = body()
    if data.get("payment") not in ("success", "fail") or not isinstance(data.get("quote"), list):
        raise StoreError("Review your cart and choose a demo payment.")
    with database() as cursor:
        user = current_user(cursor, "CUSTOMER")
        order_id = place_order(cursor, user, data["quote"], data["payment"])
        return jsonify(order_id=order_id), 201


@app.get("/api/orders")
def orders():
    with database() as cursor:
        user = current_user(cursor, "CUSTOMER")
        cursor.execute(
            """SELECT o.order_id, o.order_date, o.order_status, o.total_amount,
               EXISTS(SELECT 1 FROM payments p WHERE p.order_id = o.order_id AND
                      p.transaction_reference LIKE 'storefront-%%' AND p.payment_status = 'SUCCESS')
               AS can_cancel
               FROM orders o WHERE o.user_id = %s ORDER BY o.order_id DESC""",
            (user["user_id"],),
        )
        return jsonify(orders=cursor.fetchall())


@app.get("/api/orders/<int:order_id>")
def order_detail(order_id):
    with database() as cursor:
        user = current_user(cursor)
        cursor.execute(
            """SELECT order_id, user_id, order_date, order_status, total_amount
               FROM orders WHERE order_id = %s""",
            (order_id,),
        )
        order = cursor.fetchone()
        if not order or (user["role"] != "ADMIN" and order["user_id"] != user["user_id"]):
            raise StoreError("Order not found.", 404)
        cursor.execute(
            """SELECT product_name, oi.quantity, unit_price AS price,
                      COALESCE(oi.discount_percent, 0) AS discount_percent,
                      COALESCE(oi.tax_percent, 0) AS tax_percent
               FROM order_items oi JOIN products USING (product_id) WHERE order_id = %s
               ORDER BY order_item_id""",
            (order_id,),
        )
        order["items"] = cursor.fetchall()
        for item in order["items"]:
            item["line_total"] = line_amount(item, item["quantity"])
        return jsonify(order=order)


@app.post("/api/orders/<int:order_id>/cancel")
def cancel(order_id):
    with database() as cursor:
        user = current_user(cursor)
        cancel_order(cursor, user, order_id)
        return jsonify(ok=True)


ADMIN_QUERIES = {
    "products": CATALOG + " ORDER BY p.product_id",
    "customers": """SELECT user_id, full_name, email, phone, created_at FROM users
                    WHERE role = 'CUSTOMER' ORDER BY user_id DESC""",
    "orders": """SELECT o.order_id, u.full_name, o.order_status, o.total_amount, o.order_date
                 FROM orders o JOIN users u USING (user_id) ORDER BY order_id DESC""",
    "inventory": """SELECT i.product_id, p.product_name, i.quantity, i.reorder_level, i.updated_at
                    FROM inventory i JOIN products p USING (product_id) ORDER BY i.product_id""",
    "payments": """SELECT payment_id, order_id, payment_method, payment_status, amount, payment_date
                   FROM payments ORDER BY payment_id DESC""",
    "audit": """SELECT audit_id, actor_user_id, entity_type, entity_id, action_type, old_value,
                new_value, changed_at FROM audit_logs ORDER BY audit_id DESC LIMIT 200""",
}


@app.get("/api/admin/<section>")
def admin_data(section):
    with database() as cursor:
        current_user(cursor, "ADMIN")
        if section in ADMIN_QUERIES:
            cursor.execute(ADMIN_QUERIES[section])
            rows = cursor.fetchall()
            if section == "inventory":
                cursor.execute("""SELECT m.movement_id, p.product_name, m.order_id, m.movement_type,
                    m.quantity, m.movement_date, m.remarks
                    FROM inventory_movements m JOIN products p USING (product_id)
                    ORDER BY m.movement_id DESC LIMIT 100""")
                return jsonify(rows=rows, movements=cursor.fetchall())
            return jsonify(rows=rows)
        if section == "overview":
            cursor.execute("""SELECT (SELECT COUNT(*) FROM products) AS products,
                (SELECT COUNT(*) FROM orders) AS orders,
                (SELECT COUNT(*) FROM users WHERE role = 'CUSTOMER') AS customers,
                (SELECT COUNT(*) FROM low_stock_products) AS low_stock""")
            return jsonify(metrics=cursor.fetchone())
        if section == "reports":
            return jsonify(**reports(cursor))
        raise StoreError("Admin page not found.", 404)


def reports(cursor):
    try:
        start = date.fromisoformat(request.args.get("start") or "2000-01-01")
        end = date.fromisoformat(request.args.get("end") or date.today().isoformat())
    except ValueError as error:
        raise StoreError("Choose valid report dates.") from error
    if start > end:
        raise StoreError("The start date must be on or before the end date.")
    cursor.execute(
        """SELECT DATE_FORMAT(p.payment_date, '%Y-%m') AS month, SUM(p.amount) AS revenue
           FROM payments p JOIN orders o USING (order_id)
           WHERE p.payment_date >= %s AND p.payment_date < DATE_ADD(%s, INTERVAL 1 DAY)
           AND p.payment_status = 'SUCCESS' AND o.order_status NOT IN ('CANCELLED','RETURNED')
           GROUP BY month ORDER BY month""",
        (start, end),
    )
    revenue = cursor.fetchall()
    cursor.execute(
        """SELECT p.product_name, SUM(oi.quantity) AS units_sold
           FROM order_items oi JOIN orders o USING (order_id) JOIN products p USING (product_id)
           WHERE o.order_date >= %s AND o.order_date < DATE_ADD(%s, INTERVAL 1 DAY)
           AND o.order_status NOT IN ('CANCELLED','RETURNED')
           GROUP BY p.product_id, p.product_name ORDER BY units_sold DESC, p.product_name LIMIT 20""",
        (start, end),
    )
    top_products = cursor.fetchall()
    cursor.execute("SELECT * FROM low_stock_products ORDER BY quantity, product_id")
    return dict(revenue=revenue, top_products=top_products, low_stock=cursor.fetchall())


@app.post("/api/admin/products")
@app.put("/api/admin/products/<int:product_id>")
def save_product(product_id=None):
    previous_path = None
    image_path = None
    with database() as cursor:
        admin = current_user(cursor, "ADMIN")
        if request.mimetype == "multipart/form-data":
            data = request.form.to_dict()
            category = data.get("category_id", "")
            if category.isascii() and category.isdecimal() and len(category) <= 10:
                data["category_id"] = int(category)
            else:
                data["category_id"] = None
        else:
            data = body()
        values = (
            integer(data.get("category_id"), 1), field(data, "product_name", 150),
            field(data, "sku", 50), field(data, "description", 5000, required=False),
            decimal_value(data.get("price"), Decimal("99999999.99")),
            decimal_value(data.get("discount_percent"), 100),
            decimal_value(data.get("tax_percent"), Decimal("999.99")),
        )
        image = read_upload(request.files.get("image")) if request.mimetype == "multipart/form-data" else None
        if image is not None:
            image_path = new_upload_path()
        cursor.execute("SET @actor_user_id = %s", (admin["user_id"],))
        try:
            if product_id is None:
                cursor.execute("""INSERT INTO products
                    (category_id, product_name, sku, description, price, discount_percent, tax_percent, image_path)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""", (*values, image_path))
                product_id = cursor.lastrowid
                cursor.execute("INSERT INTO inventory (product_id) VALUES (%s)", (product_id,))
            else:
                cursor.execute("SELECT image_path FROM products WHERE product_id = %s FOR UPDATE", (product_id,))
                existing = cursor.fetchone()
                if not existing:
                    raise StoreError("Product not found.", 404)
                previous_path = existing["image_path"]
                cursor.execute("""UPDATE products SET category_id = %s, product_name = %s, sku = %s,
                    description = %s, price = %s, discount_percent = %s, tax_percent = %s,
                    image_path = COALESCE(%s, image_path)
                    WHERE product_id = %s""", (*values, image_path, product_id))
        except IntegrityError as error:
            raise StoreError("Use a unique SKU and an existing category.", 409) from error
        if image_path:
            write_upload(image, image_path)
    if image_path and (previous_name := upload_name(previous_path)):
        try:
            (UPLOADS / previous_name).unlink(missing_ok=True)
        except OSError:
            app.logger.warning("Could not remove replaced product image %s", previous_name)
    return jsonify(product_id=product_id)


@app.put("/api/admin/inventory/<int:product_id>")
def update_inventory(product_id):
    with database() as cursor:
        current_user(cursor, "ADMIN")
        data = body()
        quantity = integer(data.get("quantity"), 0, 1000000)
        reorder_level = integer(data.get("reorder_level"), 0, 1000000)
        expected = integer(data.get("expected_quantity"))
        cursor.execute("SELECT quantity FROM inventory WHERE product_id = %s FOR UPDATE", (product_id,))
        stock = cursor.fetchone()
        if not stock:
            raise StoreError("Inventory record not found.", 404)
        if stock["quantity"] != expected:
            raise StoreError("Stock changed. Refresh the inventory before editing.", 409)
        cursor.execute("UPDATE inventory SET quantity = %s, reorder_level = %s WHERE product_id = %s",
                       (quantity, reorder_level, product_id))
        difference = quantity - stock["quantity"]
        if difference:
            cursor.execute("""INSERT INTO inventory_movements (product_id, movement_type, quantity, remarks)
                VALUES (%s, %s, %s, 'Storefront admin stock update')""",
                           (product_id, "STOCK_IN" if difference > 0 else "STOCK_OUT", abs(difference)))
        return jsonify(ok=True)


@app.put("/api/admin/orders/<int:order_id>")
def update_order(order_id):
    next_status = {"PENDING": "CONFIRMED", "CONFIRMED": "SHIPPED", "SHIPPED": "DELIVERED"}
    with database() as cursor:
        admin = current_user(cursor, "ADMIN")
        status = body().get("status")
        cursor.execute("SELECT order_status FROM orders WHERE order_id = %s FOR UPDATE", (order_id,))
        order = cursor.fetchone()
        if not order:
            raise StoreError("Order not found.", 404)
        if status is None or status != next_status.get(order["order_status"]):
            raise StoreError("This order cannot be moved to that status.", 409)
        cursor.execute("SET @actor_user_id = %s", (admin["user_id"],))
        cursor.execute("UPDATE orders SET order_status = %s WHERE order_id = %s", (status, order_id))
        return jsonify(ok=True)


if __name__ == "__main__":
    try:
        migrate_product_images()
    except StoreError as error:
        raise SystemExit(str(error)) from error
    app.run(host="127.0.0.1", port=int(os.environ.get("ECOMMERCE_STOREFRONT_PORT", "8000")))
