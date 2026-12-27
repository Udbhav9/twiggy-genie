import hashlib
import json
import secrets
import time
import uuid

from backend.database import get_db


def _hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def _normalize_allergens(allergens: list[str] | None) -> list[str]:
    if not allergens:
        return []
    return sorted({str(a).strip().lower() for a in allergens if str(a).strip()})


def _normalize_diet(diet: str | None) -> str:
    d = (diet or "nonveg").strip().lower()
    if d in {"veg", "jain", "eggetarian", "nonveg"}:
        return d
    if "non" in d:
        return "nonveg"
    if "egg" in d:
        return "eggetarian"
    if "jain" in d:
        return "jain"
    return "veg"


def create_user_and_token(
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Delhi",
    budget: int = 500,
    email: str | None = None,
    password: str | None = None,
    name: str | None = None,
    address: str = "",
) -> dict:
    user_id = str(uuid.uuid4())
    token = secrets.token_urlsafe(32)
    now = time.time()
    norm_diet = _normalize_diet(diet)
    norm_allergens = _normalize_allergens(allergens)
    pw_hash = _hash_password(password) if password else None

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO users (id, email, password_hash, name, address, city, diet, allergens_json, budget, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                email,
                pw_hash,
                name or "Twiggy User",
                address,
                city.strip(),
                norm_diet,
                json.dumps(norm_allergens),
                int(budget),
                now,
            ),
        )
        conn.execute(
            "INSERT INTO tokens (token, user_id, created_at) VALUES (?, ?, ?)",
            (token, user_id, now),
        )

    return {
        "token": token,
        "user": {
            "id": user_id,
            "email": email,
            "name": name or "Twiggy User",
            "address": address,
            "city": city.strip(),
            "diet": norm_diet,
            "allergens": norm_allergens,
            "budget": int(budget),
        },
    }


def login_user(email: str, password: str) -> dict | None:
    pw_hash = _hash_password(password)
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE email = ? AND password_hash = ?",
            (email.strip().lower(), pw_hash),
        ).fetchone()
        if not row:
            return None
        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO tokens (token, user_id, created_at) VALUES (?, ?, ?)",
            (token, row["id"], time.time()),
        )
    return {"token": token, "user": _row_to_user(row)}


def get_user_by_token(token: str | None) -> dict | None:
    if not token:
        return None
    raw = token.strip()
    if raw.lower().startswith("bearer "):
        raw = raw[7:].strip()
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT u.* FROM tokens t
            JOIN users u ON u.id = t.user_id
            WHERE t.token = ?
            """,
            (raw,),
        ).fetchone()
    return _row_to_user(row) if row else None


def update_user_profile(
    user_id: str,
    diet: str | None = None,
    allergens: list[str] | None = None,
    city: str | None = None,
    budget: int | None = None,
    address: str | None = None,
) -> dict:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise ValueError("User not found")
        new_diet = _normalize_diet(diet) if diet is not None else row["diet"]
        new_allergens = (
            _normalize_allergens(allergens)
            if allergens is not None
            else json.loads(row["allergens_json"])
        )
        new_city = city.strip() if city is not None else row["city"]
        new_budget = int(budget) if budget is not None else row["budget"]
        new_address = address if address is not None else row["address"]
        conn.execute(
            """
            UPDATE users
            SET diet = ?, allergens_json = ?, city = ?, budget = ?, address = ?
            WHERE id = ?
            """,
            (new_diet, json.dumps(new_allergens), new_city, new_budget, new_address, user_id),
        )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return _row_to_user(updated)


def _row_to_user(row) -> dict:
    return {
        "id": row["id"],
        "email": row["email"],
        "name": row["name"],
        "address": row["address"],
        "city": row["city"],
        "diet": row["diet"],
        "allergens": json.loads(row["allergens_json"] or "[]"),
        "budget": int(row["budget"]),
    }
