# Twiggy Genie — Architecture

## System Overview

Twiggy Genie consists of three layers deployed from a single Python codebase:

1. **Commerce API & Auth (`backend/commerce.py`, `backend/auth.py`, `backend/database.py`)**
   - SQLite database seeded automatically on startup from `data/` (120 restaurants, 3,000 dishes).
   - Per-user isolation via Bearer tokens (`tokens` → `users`).
   - Timestamp-based order lifecycle simulator: `PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED` (or `CANCELLED` before dispatch).
   - ETA calculation: `prep_time_min + distance_km * 4.0`.

2. **MCP Server (`backend/mcp_server.py`, mounted at `/mcp`)**
   - Built with the official Python MCP SDK (`FastMCP`, Streamable HTTP transport, `stateless_http=True`).
   - Exposes all 8 required tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
   - Every tool extracts the authenticated user from the `Authorization: Bearer <token>` header—never trusting a `user_id` argument.

3. **Genie Web Agent (`app/streamlit_app.py`)**
   - Streamlit chat UI with expandable tool-call traces (`st.status`), a live cart sidebar, and an active order tracker.
   - Supports English and Hinglish ordering, multi-turn edits, one clarifying question on ambiguity, and explicit user confirmation before placing orders.

## Two-Phase Commit & Safety Guardrails (In Code)

```mermaid
sequenceDiagram
    participant U as User / AI Client
    participant M as MCP Server (/mcp)
    participant C as Commerce Guardrails
    participant DB as SQLite

    U->>M: add_to_cart(dish_id, qty) + Bearer Token
    M->>C: Verify token, restaurant.is_open, diet, allergens
    C-->>U: Added OR DIET_VIOLATION / ALLERGEN_VIOLATION / RESTAURANT_CLOSED

    U->>M: preview_order()
    M->>C: Compute total + cart_hash
    C->>DB: Save order_confirmations (TTL=5m, used=0)
    C-->>U: confirmation_id (+ warning if total > ₹2,000)

    U->>M: place_order(confirmation_id)
    M->>C: Verify owner, not expired, not used, cart_hash matches
    C->>DB: Mark used=1, create order (PLACED), clear cart
    C-->>U: order_id + PLACED
