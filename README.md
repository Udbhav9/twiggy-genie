# Twiggy Genie — Order Food from Any AI Assistant over MCP

Twiggy Genie exposes a food delivery commerce API, cart, and order lifecycle as an authenticated **Streamable HTTP MCP server** (`/mcp`), paired with **Genie**, a Gemini-powered Streamlit web agent with visible tool calls and a live cart panel.

## Live URLs

* **Genie Web App (Streamlit Cloud):** `https://twiggy-genie-udbhav.streamlit.app/`
* **Backend API (Render):** `(https://twiggy-genie-api-shc0.onrender.com)`

## How to Get a Test Bearer Token

Send a `POST` request to `/api/eval/token` with a user profile:

```bash
curl -X POST https://<YOUR-RENDER-APP>.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanuts"], "city": "Delhi", "budget": 500}'

```

Response:

```json
{
  "token": "<BEARER_TOKEN>",
  "user": {
    "id": "...",
    "diet": "veg",
    "allergens": ["peanuts"],
    "city": "Delhi",
    "budget": 500
  }
}

```

Use `Authorization: Bearer <BEARER_TOKEN>` when connecting to `/mcp` from Claude Desktop, Cursor, or MCP Inspector.

## MCP Tools Exposed (`/mcp`)

| Tool | Description |
| --- | --- |
| `search_restaurants` | Filter open restaurants by city, cuisine, diet, price, rating, and ETA |
| `get_menu` | Diet- and allergen-safe dish listing with spice level and price filters |
| `add_to_cart` | Adds items while enforcing diet, allergen, and open-restaurant guardrails in code |
| `view_cart` | Returns live cart items, subtotals, total amount, and budget flag |
| `preview_order` | Generates a 5-minute `confirmation_id` and flags orders over ₹2,000 |
| `place_order` | Atomic two-phase commit requiring a valid, unused `confirmation_id` |
| `track_order` | Live simulated status: `PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED` |
| `cancel_order` | Cancels an order before it is `OUT_FOR_DELIVERY` or `DELIVERED` |

## Safety Guardrails (Enforced in Code)

* **Allergen Firewall:** Blocks `add_to_cart` with `ALLERGEN_VIOLATION` on any case-insensitive overlap with user allergens.
* **Diet Firewall:** Strictly enforces `veg`, `jain`, `eggetarian`, and `nonveg` rules inside `add_to_cart`.
* **Closed Restaurants:** Rejects cart additions and order placement when `is_open` is false.
* **Two-Phase Commit:** `place_order` rejects missing, expired, reused, wrong-user, or cart-mutated `confirmation_id`s.
* **High-Value Budget Check (> ₹2,000):** `preview_order` sets `requires_extra_confirmation: true` with a warning.
* **Prompt Injection Defense:** Restaurant descriptions are isolated inside `"untrusted_description"` JSON fields and never injected into system prompts.

## Tech Stack

* **Backend & MCP:** Python, FastAPI, SQLite, Pydantic, Official MCP Python SDK (`mcp<2`, `FastMCP`, Streamable HTTP)
* **Web Agent:** Streamlit, Google GenAI SDK (`gemini-3.5-flash-lite`)
* **Deployment:** Render (API + `/mcp`), Streamlit Community Cloud (Genie UI)

## Project Structure

```text
twiggy-genie/
├── data/                  # 120 restaurants, 3,000 dishes, 40 sample intents
├── backend/
│   ├── database.py        # SQLite schema initialization
│   ├── seed.py            # Auto-seeds restaurants & dishes on startup
│   ├── auth.py            # Signup/login, profile updates, bearer tokens
│   ├── commerce.py        # Filters, ETA, guardrails, two-phase commit, simulator
│   ├── mcp_server.py      # 8 MCP tools with Bearer token auth
│   └── main.py            # FastAPI app mounting REST API + /mcp
├── app/
│   └── streamlit_app.py   # Genie chat UI, tool-call trace, live cart sidebar
├── evals/
│   └── eval.py            # Evaluation script for sample intents
├── ARCHITECTURE.md
└── requirements.txt
