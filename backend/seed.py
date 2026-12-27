import json
from pathlib import Path
from typing import Any

from backend.database import get_db, init_db

DATA_DIR = Path("data")


def _normalize_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip().lower() for v in value if str(v).strip()]
    if isinstance(value, str):
        text = value.strip()
        if not text or text.lower() in {"none", "nan", "n/a", "[]"}:
            return []
        return [p.strip().lower() for p in text.replace(";", ",").split(",") if p.strip()]
    return []


def _normalize_diet(item: dict) -> str:
    raw = str(item.get("diet") or item.get("type") or item.get("veg_type") or "").strip().lower()
    if "jain" in raw:
        return "jain"
    if "egg" in raw:
        return "eggetarian"
    if "non" in raw:
        return "nonveg"
    if "veg" in raw:
        return "veg"
    if item.get("is_veg") is True or item.get("veg") is True:
        return "veg"
    if item.get("is_veg") is False or item.get("veg") is False:
        return "nonveg"
    return "veg"


def _find_json_file(keyword: str) -> Path | None:
    if not DATA_DIR.exists():
        return None
    for path in DATA_DIR.rglob("*.json"):
        if keyword in path.name.lower():
            return path
    return None


def _load_records(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for val in data.values():
            if isinstance(val, list):
                return val
    return []


def seed_if_empty() -> dict:
    init_db()
    with get_db() as conn:
        existing_r = conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
        existing_d = conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0]
        if existing_r > 0 and existing_d > 0:
            return {"status": "already_seeded", "restaurants": existing_r, "dishes": existing_d}

    r_path = _find_json_file("restaurant")
    d_path = _find_json_file("dish") or _find_json_file("menu")
    if not r_path or not d_path:
        raise FileNotFoundError(
            f"Could not find restaurant/dish JSON files in {DATA_DIR.resolve()}"
        )

    restaurants = _load_records(r_path)
    dishes = _load_records(d_path)

    with get_db() as conn:
        for r in restaurants:
            r_id = str(r.get("id") or r.get("restaurant_id"))
            cuisine = r.get("cuisine") or r.get("cuisines") or "Indian"
            if isinstance(cuisine, list):
                cuisine = ", ".join(str(c) for c in cuisine)
            is_open_val = r.get("is_open", r.get("open", True))
            is_open = 1 if str(is_open_val).lower() not in {"false", "0", "closed"} else 0

            conn.execute(
                """
                INSERT OR REPLACE INTO restaurants
                (id, name, city, cuisine, rating, is_open, distance_km, prep_time_min, description, raw_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    r_id,
                    str(r.get("name") or r.get("restaurant_name") or "Unknown"),
                    str(r.get("city") or "Delhi").strip(),
                    str(cuisine),
                    float(r.get("rating") or 4.0),
                    is_open,
                    float(r.get("distance_km") or r.get("distance") or 3.0),
                    int(r.get("prep_time_min") or r.get("prep_time") or r.get("avg_prep_time") or 20),
                    str(r.get("description") or r.get("bio") or ""),
                    json.dumps(r),
                ),
            )

        for d in dishes:
            d_id = str(d.get("id") or d.get("dish_id"))
            r_id = str(d.get("restaurant_id"))
            jain_val = d.get("jain_friendly", d.get("is_jain", False))
            jain_friendly = 1 if str(jain_val).lower() in {"true", "1", "yes"} else 0
            allergens = _normalize_list(d.get("allergens"))

            conn.execute(
                """
                INSERT OR REPLACE INTO dishes
                (id, restaurant_id, name, description, price, diet, jain_friendly, spice_level, allergens_json, prep_time_min, raw_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    d_id,
                    r_id,
                    str(d.get("name") or d.get("dish_name") or "Unknown Dish"),
                    str(d.get("description") or ""),
                    float(d.get("price") or 199.0),
                    _normalize_diet(d),
                    jain_friendly,
                    str(d.get("spice_level") or d.get("spice") or "medium").lower(),
                    json.dumps(allergens),
                    int(d.get("prep_time_min") or d.get("prep_time") or 15),
                    json.dumps(d),
                ),
            )

    return {"status": "seeded", "restaurants": len(restaurants), "dishes": len(dishes)}


if __name__ == "__main__":
    print(seed_if_empty())
