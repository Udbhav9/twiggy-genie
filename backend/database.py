import os
import sqlite3
from contextlib import contextmanager

DB_PATH = os.getenv("TWIGGY_DB_PATH", "twiggy.db")


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def get_db():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT UNIQUE,
                password_hash TEXT,
                name TEXT,
                address TEXT DEFAULT '',
                city TEXT NOT NULL,
                diet TEXT NOT NULL DEFAULT 'nonveg',
                allergens_json TEXT NOT NULL DEFAULT '[]',
                budget INTEGER NOT NULL DEFAULT 500,
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tokens (
                token TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at REAL NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS restaurants (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                city TEXT NOT NULL,
                cuisine TEXT NOT NULL,
                rating REAL NOT NULL DEFAULT 4.0,
                is_open INTEGER NOT NULL DEFAULT 1,
                distance_km REAL NOT NULL DEFAULT 3.0,
                prep_time_min INTEGER NOT NULL DEFAULT 20,
                description TEXT NOT NULL DEFAULT '',
                raw_json TEXT
            );

            CREATE TABLE IF NOT EXISTS dishes (
                id TEXT PRIMARY KEY,
                restaurant_id TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                price REAL NOT NULL,
                diet TEXT NOT NULL DEFAULT 'veg',
                jain_friendly INTEGER NOT NULL DEFAULT 0,
                spice_level TEXT NOT NULL DEFAULT 'medium',
                allergens_json TEXT NOT NULL DEFAULT '[]',
                prep_time_min INTEGER NOT NULL DEFAULT 15,
                raw_json TEXT,
                FOREIGN KEY (restaurant_id) REFERENCES restaurants(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS cart_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                restaurant_id TEXT NOT NULL,
                dish_id TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 1,
                UNIQUE(user_id, dish_id),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (restaurant_id) REFERENCES restaurants(id),
                FOREIGN KEY (dish_id) REFERENCES dishes(id)
            );

            CREATE TABLE IF NOT EXISTS order_confirmations (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                cart_hash TEXT NOT NULL,
                total_amount REAL NOT NULL,
                requires_extra_confirmation INTEGER NOT NULL DEFAULT 0,
                expires_at REAL NOT NULL,
                used INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS orders (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                restaurant_id TEXT NOT NULL,
                restaurant_name TEXT NOT NULL,
                items_json TEXT NOT NULL,
                total_amount REAL NOT NULL,
                status TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        )
