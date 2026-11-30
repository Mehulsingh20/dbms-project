from contextlib import contextmanager
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from db import create_connection


class StoreError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@contextmanager
def database():
    connection = create_connection()
    if connection is None:
        raise StoreError("The database is unavailable. Check the storefront terminal.", 503)
    try:
        with connection.cursor(dictionary=True, buffered=True) as cursor:
            yield cursor
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


CATALOG = """
    SELECT p.product_id, p.category_id, p.product_name, p.sku, p.description,
           p.price, p.image_path, COALESCE(p.discount_percent, 0) AS discount_percent,
           COALESCE(p.tax_percent, 0) AS tax_percent, c.category_name,
           COALESCE(i.quantity, 0) AS stock,
           COALESCE(i.reorder_level, 5) AS reorder_level
    FROM products p JOIN categories c USING (category_id)
    LEFT JOIN inventory i USING (product_id)
"""


def line_amount(product, quantity):
    hundred = Decimal(100)
    return (
        product["price"] * quantity
        * (100 - product["discount_percent"]) / hundred
        * (100 + product["tax_percent"]) / hundred
    ).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def lock_cart(cursor, user_id):
    cursor.execute(
        "INSERT INTO carts (user_id) VALUES (%s) ON DUPLICATE KEY UPDATE user_id = user_id",
        (user_id,),
    )
    cursor.execute("SELECT cart_id FROM carts WHERE user_id = %s FOR UPDATE", (user_id,))
    return cursor.fetchone()["cart_id"]


def cart_items(cursor, cart_id, lock=False):
    query = """
        SELECT p.product_id, p.product_name, p.price, p.image_path,
               COALESCE(p.discount_percent, 0) AS discount_percent,
               COALESCE(p.tax_percent, 0) AS tax_percent,
               ci.quantity, COALESCE(i.quantity, 0) AS stock
        FROM cart_items ci JOIN products p USING (product_id)
        LEFT JOIN inventory i USING (product_id)
        WHERE ci.cart_id = %s ORDER BY p.product_id
    """
    cursor.execute(query + (" FOR UPDATE" if lock else ""), (cart_id,))
    return cursor.fetchall()


def place_order(cursor, user, expected, payment):
    cart_id = lock_cart(cursor, user["user_id"])
    items = cart_items(cursor, cart_id, lock=True)
    if not items:
        raise StoreError("Your cart is empty.", 409)
    total = Decimal("0.00")
    quote = []
    for item in items:
        if item["quantity"] > item["stock"]:
            raise StoreError(f"Only {item['stock']} left for {item['product_name']}. Update your cart.", 409)
        amount = line_amount(item, item["quantity"])
        quote.append([item["product_id"], item["quantity"], str(amount)])
        total += amount
    if quote != expected:
        raise StoreError("Your cart or prices changed. Review the updated total before placing the order.", 409)
    if total > Decimal("9999999999.99"):
        raise StoreError("This order exceeds the maximum total. Reduce your cart quantities.")
    if payment == "fail":
        raise StoreError("The simulated payment was declined. Your cart is ready to retry.", 402)

    cursor.execute(
        "INSERT INTO orders (user_id, order_status, total_amount) VALUES (%s, 'CONFIRMED', %s)",
        (user["user_id"], total),
    )
    order_id = cursor.lastrowid
    for item in items:
        product_id, quantity = item["product_id"], item["quantity"]
        cursor.execute(
            """INSERT INTO order_items
               (order_id, product_id, quantity, unit_price, discount_percent, tax_percent)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (order_id, product_id, quantity, item["price"], item["discount_percent"], item["tax_percent"]),
        )
        cursor.execute(
            "UPDATE inventory SET quantity = quantity - %s WHERE product_id = %s AND quantity >= %s",
            (quantity, product_id, quantity),
        )
        if cursor.rowcount != 1:
            raise StoreError("Stock changed. Review your cart and try again.", 409)
        cursor.execute(
            """INSERT INTO inventory_movements (product_id, order_id, movement_type, quantity, remarks)
               VALUES (%s, %s, 'STOCK_OUT', %s, 'Storefront checkout')""",
            (product_id, order_id, quantity),
        )
    cursor.execute(
        """INSERT INTO payments (order_id, payment_method, payment_status, amount, transaction_reference)
           VALUES (%s, 'CARD', 'SUCCESS', %s, %s)""",
        (order_id, total, f"storefront-{uuid4()}"),
    )
    cursor.execute("DELETE FROM cart_items WHERE cart_id = %s", (cart_id,))
    return order_id


def cancel_order(cursor, user, order_id):
    cursor.execute(
        "SELECT user_id, order_status FROM orders WHERE order_id = %s FOR UPDATE", (order_id,)
    )
    order = cursor.fetchone()
    if not order or (user["role"] != "ADMIN" and order["user_id"] != user["user_id"]):
        raise StoreError("Order not found.", 404)
    if order["order_status"] != "CONFIRMED":
        raise StoreError("Only confirmed storefront orders can be cancelled.", 409)
    cursor.execute(
        """SELECT payment_id FROM payments WHERE order_id = %s AND payment_status = 'SUCCESS'
           AND transaction_reference LIKE 'storefront-%%' FOR UPDATE""",
        (order_id,),
    )
    payment = cursor.fetchone()
    if not payment:
        raise StoreError("This order was placed outside the storefront.", 409)
    cursor.execute(
        """SELECT product_id, quantity FROM inventory_movements
           WHERE order_id = %s AND movement_type = 'STOCK_OUT' AND remarks = 'Storefront checkout'
           ORDER BY product_id""",
        (order_id,),
    )
    movements = cursor.fetchall()
    if not movements:
        raise StoreError("Stock movements are missing for this order.", 409)
    for movement in movements:
        product_id, quantity = movement["product_id"], movement["quantity"]
        cursor.execute("UPDATE inventory SET quantity = quantity + %s WHERE product_id = %s", (quantity, product_id))
        if cursor.rowcount != 1:
            raise StoreError("An inventory record is missing for this order.", 409)
        cursor.execute(
            """INSERT INTO inventory_movements (product_id, order_id, movement_type, quantity, remarks)
               VALUES (%s, %s, 'RETURN', %s, 'Storefront cancellation')""",
            (product_id, order_id, quantity),
        )
    cursor.execute("UPDATE payments SET payment_status = 'REFUNDED' WHERE payment_id = %s", (payment["payment_id"],))
    cursor.execute("SET @actor_user_id = %s", (user["user_id"],))
    cursor.execute("UPDATE orders SET order_status = 'CANCELLED' WHERE order_id = %s", (order_id,))
