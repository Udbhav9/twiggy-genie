# Twiggy Genie — Architecture

## 1. System Overview

Twiggy Genie is built as three integrated layers in a single Python codebase:

1. **Commerce Backend & Auth (`backend/database.py`, `backend/seed.py`, `backend/auth.py`, `backend/commerce.py`)**
* SQLite database seeded automatically on startup from `data/` (120 restaurants, 3,000 dishes).
* Per-user data isolation using Bearer tokens (`tokens` table mapped to `users`).
* Timestamp-based order lifecycle simulator: `PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED` (or `CANCELLED` before dispatch).
* Delivery ETA calculation: `prep_time_min + distance_km * 4.0`.


2. **MCP Server (`backend/mcp_server.py`, mounted at `/mcp` via `backend/main.py`)**
* Built with the official Python MCP SDK (`FastMCP`, Streamable HTTP transport, `stateless_http=True`, pinned `mcp<2`).
* Exposes all 8 required tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, and `cancel_order`.
* Every tool authenticates the caller via the `Authorization: Bearer <token>` header—never accepting a `user_id` parameter from the model or client.


3. **Genie Web App (`app/streamlit_app.py`)**
* Streamlit chat interface powered by `gemini-3.5-flash-lite`.
* Displays expandable tool-call traces (`st.status`), a live cart sidebar, and an active order tracker.
* Supports English and Hinglish, multi-turn cart edits, asking one clarifying question on ambiguity, and requiring explicit user confirmation before placing an order.



## 2. Two-Phase Commit & Code-Level Guardrails

```mermaid
sequenceDiagram
    participant U as User / AI Client
    participant M as MCP Server (/mcp)
    participant C as Commerce Guardrails
    participant DB as SQLite

    U->>M: add_to_cart(dish_id, qty) + Bearer Token
    M->>C: Verify token, is_open, diet, allergens
    C-->>U: Updated cart OR DIET_VIOLATION / ALLERGEN_VIOLATION / RESTAURANT_CLOSED

    U->>M: preview_order()
    M->>C: Compute total + SHA-256 cart_hash
    C->>DB: Insert order_confirmations (TTL=5m, used=0)
    C-->>U: confirmation_id (+ warning if total > ₹2,000)

    U->>M: place_order(confirmation_id)
    M->>C: Verify owner, unexpired, unused, cart_hash matches
    C->>DB: Mark used=1, create order (PLACED), clear cart
    C-->>U: order_id + PLACED

```

## 3. Why `confirmation_id` Lives in Code

* Prompt instructions alone can be bypassed by hallucinations or indirect prompt injections.
* `preview_order` snapshots the cart's SHA-256 hash (`dish_id`, `quantity`, `price`, `total`) with a 5-minute TTL.
* `place_order` rejects any call where the `confirmation_id` is missing, invalid, belongs to another user, is expired, was already used, or if the cart changed after preview.

## 4. Prompt Injection Defense

* Restaurant descriptions are isolated inside a dedicated `"untrusted_description"` JSON field and never concatenated into system prompts.
* All diet, allergen, closed-restaurant, high-value budget (`> ₹2,000`), and confirmation checks execute deterministically in Python.

## 5. Data Model

* `users`: profile (`diet`, `allergens_json`, `city`, `budget`, `address`)
* `tokens`: opaque bearer tokens linked to `user_id`
* `restaurants`: metadata, `is_open`, `distance_km`, `prep_time_min`, `description`
* `dishes`: `price`, `diet`, `jain_friendly`, `spice_level`, `allergens_json`
* `cart_items`: per-user cart lines
* `order_confirmations`: short-lived two-phase commit records
* `orders`: placed order snapshots with live simulated status
