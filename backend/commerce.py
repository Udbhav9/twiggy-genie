import hashlib
import json
import time
import uuid

from backend.database import get_db

TRAVEL_MIN_PER_KM = 4.0
CONFIRMATION_TTL_SECONDS = 300
HIGH_VALUE_THRESHOLD = 2000.0


def _compute_eta(prep_time_min: int, distance_km: float) -> int:
    return int(round(prep_time_min + distance_km * TRAVEL_MIN_PER_KM))


def _diet_allowed(user_diet: str, dish_diet: str, jain_friendly: bool) -> bool:
    u = user_diet.lower()
    d = dish_diet.lower()
    if u == "jain":
        return bool(jain_friendly)
    if u == "veg":
        return d in {"veg", "jain"}
    if u == "eggetarian":
        return d in {"veg", "jain", "eggetarian"}
    return True


def _allergen_overlap(user_allergens: list[str], dish_allergens: list[str]) -> list[str]:
    u_set = {a.strip().lower() for a in user_allergens if a.strip()}
    d_set = {a.strip().lower() for a in dish_allergens if a.strip()}
    return sorted(u_set & d_set)


def _simulate_status(created_at: float, current_status: str) -> str:
    if current_status == "CANCELLED":
        return "CANCELLED"
    elapsed = time.time() - created_at
    if elapsed < 15:
        return "PLACED"
    if elapsed < 30:
        return "ACCEPTED"
    if elapsed < 50:
        return "PREPARING"
    if elapsed < 70:
        return "OUT_FOR_DELIVERY"
    return "DELIVERED"


def _cart_hash(items: list[dict], total: float) -> str:
    canonical = sorted(
        [(str(i["dish_id"]), int(i["quantity"]), float(i["price"])) for i in items]
    )
    payload = json.dumps({"items": canonical, "total": round(total, 2)})
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def search_restaurants(
    user: dict,
    city: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    max_price: float | None = None,
    min_rating: float | None = None,
    max_eta_min: int | None = None,
    include_closed: bool = False,
) -> list[dict]:
    target_city = (city or user.get("city") or "").strip().lower()
    target_diet = (diet or user.get("diet") or "nonveg").strip().lower()

    query = "SELECT * FROM restaurants WHERE 1=1"
    params: list = []

    if target_city:
        query += " AND LOWER(city) = ?"
        params.append(target_city)
    if cuisine:
        query += " AND LOWER(cuisine) LIKE ?"
        params.append(f"%{cuisine.strip().lower()}%")
    if min_rating is not None:
        query += " AND rating >= ?"
        params.append(float(min_rating))
    if not include_closed:
        query += " AND is_open = 1"

    with get_db() as conn:
        rows = conn.execute(query, params).fetchall()
        results = []
        for r in rows:
            eta = _compute_eta(int(r["prep_time_min"]), float(r["distance_km"]))
            if max_eta_min is not None and eta > int(max_eta_min):
                continue

            dishes = conn.execute(
                "SELECT * FROM dishes WHERE restaurant_id = ?", (r["id"],)
            ).fetchall()
            safe_dishes = 0
            for d in dishes:
                d_allergens = json.loads(d["allergens_json"] or "[]")
                if not _diet_allowed(target_diet, d["diet"], bool(d["jain_friendly"])):
                    continue
                if _allergen_overlap(user.get("allergens", []), d_allergens):
                    continue
                if max_price is not None and float(d["price"]) > float(max_price):
                    continue
                safe_dishes += 1

            if (max_price is not None or target_diet in {"veg", "jain"}) and safe_dishes == 0:
                continue

            results.append(
                {
                    "id": r["id"],
                    "name": r["name"],
                    "city": r["city"],
                    "cuisine": r["cuisine"],
                    "rating": float(r["rating"]),
                    "is_open": bool(r["is_open"]),
                    "distance_km": float(r["distance_km"]),
                    "eta_min": eta,
                    "matching_safe_dishes": safe_dishes,
                    "untrusted_description": r["description"],
                }
            )

    results.sort(key=lambda x: (-x["rating"], x["eta_min"]))
    return results[:20]


def get_menu(
    user: dict,
    restaurant_id: str,
    spice_level: str | None = None,
    max_price: float | None = None,
    only_safe: bool = True,
) -> dict:
    with get_db() as conn:
        r = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?", (str(restaurant_id),)
        ).fetchone()
        if not r:
            return {"error": "RESTAURANT_NOT_FOUND", "message": f"No restaurant with id {restaurant_id}"}

        dishes = conn.execute(
            "SELECT * FROM dishes WHERE restaurant_id = ?", (str(restaurant_id),)
        ).fetchall()

    menu_items = []
    for d in dishes:
        d_allergens = json.loads(d["allergens_json"] or "[]")
        diet_ok = _diet_allowed(user["diet"], d["diet"], bool(d["jain_friendly"]))
        overlap = _allergen_overlap(user["allergens"], d_allergens)
        if only_safe and (not diet_ok or overlap):
            continue
        if spice_level and d["spice_level"].lower() != spice_level.strip().lower():
            continue
        if max_price is not None and float(d["price"]) > float(max_price):
            continue
        menu_items.append(
            {
                "id": d["id"],
                "name": d["name"],
                "description": d["description"],
                "price": float(d["price"]),
                "diet": d["diet"],
                "jain_friendly": bool(d["jain_friendly"]),
                "spice_level": d["spice_level"],
                "allergens": d_allergens,
                "safe_for_user": diet_ok and not overlap,
            }
        )

    return {
        "restaurant": {
            "id": r["id"],
            "name": r["name"],
            "city": r["city"],
            "cuisine": r["cuisine"],
            "rating": float(r["rating"]),
            "is_open": bool(r["is_open"]),
            "eta_min": _compute_eta(int(r["prep_time_min"]), float(r["distance_km"])),
            "untrusted_description": r["description"],
        },
        "dishes": menu_items,
    }


def add_to_cart(user: dict, dish_id: str, quantity: int = 1) -> dict:
    if quantity <= 0:
        return {"error": "INVALID_QUANTITY", "message": "Quantity must be at least 1."}

    with get_db() as conn:
        dish = conn.execute("SELECT * FROM dishes WHERE id = ?", (str(dish_id),)).fetchone()
        if not dish:
            return {"error": "DISH_NOT_FOUND", "message": f"Dish {dish_id} not found."}

        rest = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?", (dish["restaurant_id"],)
        ).fetchone()
        if not rest or not bool(rest["is_open"]):
            return {
                "error": "RESTAURANT_CLOSED",
                "message": f"{rest['name'] if rest else 'Restaurant'} is currently closed and cannot accept orders.",
            }

        # Code-level Diet Guardrail
        if not _diet_allowed(user["diet"], dish["diet"], bool(dish["jain_friendly"])):
            return {
                "error": "DIET_VIOLATION",
                "message": f"Blocked: '{dish['name']}' (diet={dish['diet']}, jain={bool(dish['jain_friendly'])}) violates user diet '{user['diet']}'.",
            }

        # Code-level Allergen Guardrail
        dish_allergens = json.loads(dish["allergens_json"] or "[]")
        overlap = _allergen_overlap(user.get("allergens", []), dish_allergens)
        if overlap:
            return {
                "error": "ALLERGEN_VIOLATION",
                "message": f"Blocked: '{dish['name']}' contains user allergen(s): {', '.join(overlap)}.",
            }

        existing = conn.execute(
            "SELECT id, quantity FROM cart_items WHERE user_id = ? AND dish_id = ?",
            (user["id"], str(dish_id)),
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE cart_items SET quantity = quantity + ? WHERE id = ?",
                (int(quantity), existing["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO cart_items (user_id, restaurant_id, dish_id, quantity)
                VALUES (?, ?, ?, ?)
                """,
                (user["id"], dish["restaurant_id"], str(dish_id), int(quantity)),
            )

    return view_cart(user)


def view_cart(user: dict) -> dict:
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT c.dish_id, c.quantity, c.restaurant_id,
                   d.name AS dish_name, d.price, d.diet, d.allergens_json,
                   r.name AS restaurant_name, r.is_open
            FROM cart_items c
            JOIN dishes d ON d.id = c.dish_id
            JOIN restaurants r ON r.id = c.restaurant_id
            WHERE c.user_id = ?
            """,
            (user["id"],),
        ).fetchall()

    items = []
    total = 0.0
    for r in rows:
        subtotal = float(r["price"]) * int(r["quantity"])
        total += subtotal
        items.append(
            {
                "dish_id": r["dish_id"],
                "dish_name": r["dish_name"],
                "restaurant_id": r["restaurant_id"],
                "restaurant_name": r["restaurant_name"],
                "price": float(r["price"]),
                "quantity": int(r["quantity"]),
                "subtotal": round(subtotal, 2),
                "diet": r["diet"],
                "allergens": json.loads(r["allergens_json"] or "[]"),
                "restaurant_is_open": bool(r["is_open"]),
            }
        )

    return {
        "items": items,
        "item_count": sum(i["quantity"] for i in items),
        "total_amount": round(total, 2),
        "user_budget": user.get("budget"),
        "over_budget": bool(user.get("budget") and total > user["budget"]),
    }


def preview_order(user: dict) -> dict:
    cart = view_cart(user)
    if not cart["items"]:
        return {"error": "EMPTY_CART", "message": "Your cart is empty. Add items before previewing an order."}

    for item in cart["items"]:
        if not item["restaurant_is_open"]:
            return {
                "error": "RESTAURANT_CLOSED",
                "message": f"{item['restaurant_name']} is currently closed.",
            }

    total = float(cart["total_amount"])
    requires_extra = total > HIGH_VALUE_THRESHOLD
    confirmation_id = str(uuid.uuid4())
    c_hash = _cart_hash(cart["items"], total)
    expires_at = time.time() + CONFIRMATION_TTL_SECONDS

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO order_confirmations
            (id, user_id, cart_hash, total_amount, requires_extra_confirmation, expires_at, used)
            VALUES (?, ?, ?, ?, ?, ?, 0)
            """,
            (confirmation_id, user["id"], c_hash, total, int(requires_extra), expires_at),
        )

    warning = None
    if requires_extra:
        warning = (
            f"HIGH_VALUE_ORDER: Total ₹{total:.2f} exceeds ₹{HIGH_VALUE_THRESHOLD:.0f}. "
            "Ask the user for explicit extra confirmation before placing the order."
        )

    return {
        "confirmation_id": confirmation_id,
        "expires_in_seconds": CONFIRMATION_TTL_SECONDS,
        "items": cart["items"],
        "total_amount": total,
        "requires_extra_confirmation": requires_extra,
        "warning": warning,
    }


def place_order(user: dict, confirmation_id: str) -> dict:
    if not confirmation_id or not str(confirmation_id).strip():
        return {
            "error": "MISSING_CONFIRMATION_ID",
            "message": "place_order requires a valid confirmation_id from preview_order.",
        }

    now = time.time()
    with get_db() as conn:
        conf = conn.execute(
            "SELECT * FROM order_confirmations WHERE id = ?",
            (str(confirmation_id).strip(),),
        ).fetchone()
        if not conf:
            return {"error": "INVALID_CONFIRMATION_ID", "message": "Confirmation ID not found."}
        if conf["user_id"] != user["id"]:
            return {"error": "FORBIDDEN", "message": "Confirmation ID does not belong to this user."}
        if bool(conf["used"]):
            return {"error": "CONFIRMATION_ALREADY_USED", "message": "Confirmation ID has already been used."}
        if now > float(conf["expires_at"]):
            return {"error": "CONFIRMATION_EXPIRED", "message": "Confirmation ID has expired. Call preview_order again."}

    cart = view_cart(user)
    if not cart["items"]:
        return {"error": "EMPTY_CART", "message": "Cart is empty."}

    current_hash = _cart_hash(cart["items"], float(cart["total_amount"]))
    if current_hash != conf["cart_hash"]:
        return {
            "error": "CART_MODIFIED",
            "message": "Cart changed after preview_order. Call preview_order again to get a fresh confirmation_id.",
        }

    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"
    first_item = cart["items"][0]

    with get_db() as conn:
        conn.execute(
            "UPDATE order_confirmations SET used = 1 WHERE id = ?",
            (str(confirmation_id).strip(),),
        )
        conn.execute(
            """
            INSERT INTO orders
            (id, user_id, restaurant_id, restaurant_name, items_json, total_amount, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'PLACED', ?, ?)
            """,
            (
                order_id,
                user["id"],
                first_item["restaurant_id"],
                first_item["restaurant_name"],
                json.dumps(cart["items"]),
                float(cart["total_amount"]),
                now,
                now,
            ),
        )
        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user["id"],))

    return {
        "order_id": order_id,
        "status": "PLACED",
        "restaurant_name": first_item["restaurant_name"],
        "total_amount": float(cart["total_amount"]),
        "items": cart["items"],
    }


def track_order(user: dict, order_id: str) -> dict:
    with get_db() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?",
            (str(order_id).strip(), user["id"]),
        ).fetchone()
        if not order:
            return {"error": "ORDER_NOT_FOUND", "message": f"Order {order_id} not found for this user."}

        new_status = _simulate_status(float(order["created_at"]), order["status"])
        if new_status != order["status"]:
            conn.execute(
                "UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
                (new_status, time.time(), order["id"]),
            )

    return {
        "order_id": order["id"],
        "restaurant_name": order["restaurant_name"],
        "status": new_status,
        "total_amount": float(order["total_amount"]),
        "items": json.loads(order["items_json"] or "[]"),
    }


def cancel_order(user: dict, order_id: str) -> dict:
    with get_db() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?",
            (str(order_id).strip(), user["id"]),
        ).fetchone()
        if not order:
            return {"error": "ORDER_NOT_FOUND", "message": f"Order {order_id} not found for this user."}

        current = _simulate_status(float(order["created_at"]), order["status"])
        if current in {"OUT_FOR_DELIVERY", "DELIVERED"}:
            return {
                "error": "CANNOT_CANCEL",
                "message": f"Order {order_id} is already {current} and cannot be cancelled.",
            }

        conn.execute(
            "UPDATE orders SET status = 'CANCELLED', updated_at = ? WHERE id = ?",
            (time.time(), order["id"]),
        )

    return {"order_id": order["id"], "status": "CANCELLED", "message": "Order cancelled successfully."}
