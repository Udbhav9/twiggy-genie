from contextlib import asynccontextmanager
from typing import Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend import auth, commerce
from backend.mcp_server import mcp
from backend.seed import seed_if_empty


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_if_empty()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie API & MCP Server", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class EvalTokenRequest(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Delhi"
    budget: int = 500


class SignupRequest(BaseModel):
    email: str
    password: str
    name: str = "Twiggy User"
    address: str = ""
    city: str = "Delhi"
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = 500


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    diet: Optional[Literal["veg", "jain", "eggetarian", "nonveg"]] = None
    allergens: Optional[list[str]] = None
    city: Optional[str] = None
    budget: Optional[int] = None
    address: Optional[str] = None


class AddCartRequest(BaseModel):
    dish_id: str
    quantity: int = 1


class PlaceOrderRequest(BaseModel):
    confirmation_id: str


def get_current_user(authorization: Optional[str] = Header(default=None)) -> dict:
    user = auth.get_user_by_token(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or missing Bearer token")
    return user


@app.get("/")
def health():
    return {"status": "ok", "service": "Twiggy Genie", "mcp_endpoint": "/mcp"}


@app.post("/api/eval/token")
def create_eval_token(payload: EvalTokenRequest):
    result = auth.create_user_and_token(
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget=payload.budget,
    )
    return {"token": result["token"], "user": result["user"]}


@app.post("/api/auth/signup")
def signup(payload: SignupRequest):
    try:
        return auth.create_user_and_token(
            email=payload.email.strip().lower(),
            password=payload.password,
            name=payload.name,
            address=payload.address,
            city=payload.city,
            diet=payload.diet,
            allergens=payload.allergens,
            budget=payload.budget,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Signup failed: {e}")


@app.post("/api/auth/login")
def login(payload: LoginRequest):
    result = auth.login_user(payload.email, payload.password)
    if not result:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return result


@app.get("/api/profile")
def get_profile(user: dict = Depends(get_current_user)):
    return user


@app.put("/api/profile")
def update_profile(payload: ProfileUpdateRequest, user: dict = Depends(get_current_user)):
    return auth.update_user_profile(
        user_id=user["id"],
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget=payload.budget,
        address=payload.address,
    )


@app.get("/api/commerce/restaurants")
def api_search_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    diet: Optional[str] = None,
    max_price: Optional[float] = None,
    min_rating: Optional[float] = None,
    max_eta_min: Optional[int] = None,
    user: dict = Depends(get_current_user),
):
    return commerce.search_restaurants(
        user=user,
        city=city,
        cuisine=cuisine,
        diet=diet,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_min=max_eta_min,
    )


@app.get("/api/commerce/restaurants/{restaurant_id}/menu")
def api_get_menu(
    restaurant_id: str,
    spice_level: Optional[str] = None,
    max_price: Optional[float] = None,
    user: dict = Depends(get_current_user),
):
    return commerce.get_menu(
        user=user,
        restaurant_id=restaurant_id,
        spice_level=spice_level,
        max_price=max_price,
    )


@app.get("/api/commerce/cart")
def api_view_cart(user: dict = Depends(get_current_user)):
    return commerce.view_cart(user=user)


@app.post("/api/commerce/cart")
def api_add_to_cart(payload: AddCartRequest, user: dict = Depends(get_current_user)):
    return commerce.add_to_cart(user=user, dish_id=payload.dish_id, quantity=payload.quantity)


@app.post("/api/commerce/orders/preview")
def api_preview_order(user: dict = Depends(get_current_user)):
    return commerce.preview_order(user=user)


@app.post("/api/commerce/orders")
def api_place_order(payload: PlaceOrderRequest, user: dict = Depends(get_current_user)):
    return commerce.place_order(user=user, confirmation_id=payload.confirmation_id)


@app.get("/api/commerce/orders/{order_id}")
def api_track_order(order_id: str, user: dict = Depends(get_current_user)):
    return commerce.track_order(user=user, order_id=order_id)


@app.post("/api/commerce/orders/{order_id}/cancel")
def api_cancel_order(order_id: str, user: dict = Depends(get_current_user)):
    return commerce.cancel_order(user=user, order_id=order_id)


# Mount the Streamable HTTP MCP server at /mcp
app.mount("/mcp", mcp.streamable_http_app())
