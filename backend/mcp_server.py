from typing import Optional

from mcp.server.fastmcp import Context, FastMCP

from backend import auth, commerce

mcp = FastMCP("Twiggy Genie", stateless_http=True)


def _require_user(ctx: Context) -> dict:
    request = ctx.request_context.request
    auth_header = request.headers.get("authorization") if request else None
    user = auth.get_user_by_token(auth_header)
    if not user:
        raise ValueError("Unauthorized: missing or invalid Bearer token.")
    return user


@mcp.tool()
def search_restaurants(
    ctx: Context,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    diet: Optional[str] = None,
    max_price: Optional[float] = None,
    min_rating: Optional[float] = None,
    max_eta_min: Optional[int] = None,
    include_closed: bool = False,
) -> list[dict]:
    """Search open Twiggy restaurants with ETA, rating, diet, and allergen-safe dish counts."""
    user = _require_user(ctx)
    return commerce.search_restaurants(
        user=user,
        city=city,
        cuisine=cuisine,
        diet=diet,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_min=max_eta_min,
        include_closed=include_closed,
    )


@mcp.tool()
def get_menu(
    ctx: Context,
    restaurant_id: str,
    spice_level: Optional[str] = None,
    max_price: Optional[float] = None,
    only_safe: bool = True,
) -> dict:
    """Get a restaurant's menu filtered by the user's diet, allergens, spice level, and max price."""
    user = _require_user(ctx)
    return commerce.get_menu(
        user=user,
        restaurant_id=restaurant_id,
        spice_level=spice_level,
        max_price=max_price,
        only_safe=only_safe,
    )


@mcp.tool()
def add_to_cart(ctx: Context, dish_id: str, quantity: int = 1) -> dict:
    """Add a dish to the user's cart. Enforces diet, allergen, and open-restaurant guardrails in code."""
    user = _require_user(ctx)
    return commerce.add_to_cart(user=user, dish_id=dish_id, quantity=quantity)


@mcp.tool()
def view_cart(ctx: Context) -> dict:
    """View the current user's cart, item subtotals, and total amount."""
    user = _require_user(ctx)
    return commerce.view_cart(user=user)


@mcp.tool()
def preview_order(ctx: Context) -> dict:
    """Preview the current cart and generate a short-lived confirmation_id required by place_order."""
    user = _require_user(ctx)
    return commerce.preview_order(user=user)


@mcp.tool()
def place_order(ctx: Context, confirmation_id: str) -> dict:
    """Place an order using a valid, unexpired confirmation_id returned by preview_order."""
    user = _require_user(ctx)
    return commerce.place_order(user=user, confirmation_id=confirmation_id)


@mcp.tool()
def track_order(ctx: Context, order_id: str) -> dict:
    """Track an order's live lifecycle status: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED."""
    user = _require_user(ctx)
    return commerce.track_order(user=user, order_id=order_id)


@mcp.tool()
def cancel_order(ctx: Context, order_id: str) -> dict:
    """Cancel an order before it is OUT_FOR_DELIVERY or DELIVERED."""
    user = _require_user(ctx)
    return commerce.cancel_order(user=user, order_id=order_id)
