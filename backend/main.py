"""FastAPI backend serving shared search, auth, cart, checkout, notifications, and voice assistant."""
import secrets
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.pipeline import SharedSearchPipeline
from backend.user_store import UserStore
from backend.voice_assistant import VoiceAssistant
from evaluate import Tools as EvalTools
from my_agent import Agent as StreamingAgent

FRONTEND_DIR = ROOT_DIR / "frontend"
IMAGES_DIR = ROOT_DIR / "images"

app = FastAPI(title="Anticipatory Commerce API", version="4.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_cache_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/images/") or request.url.path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "public, max-age=86400")
    return response


store = UserStore()
pipeline = SharedSearchPipeline(store=store)
store._seed_stock()
voice_assistant = VoiceAssistant(pipeline=pipeline, store=store)
demo_sessions: Dict[str, Dict[str, Any]] = {}


class SearchBody(BaseModel):
    query: str = ""
    source: str = "typed"  # "typed" or "voice"
    use_spelling: bool = True
    limit: int = 24


class AuthRegisterBody(BaseModel):
    username: str
    password: str
    interface_type: str = "normal"  # "normal" or "accessibility"


class AuthLoginBody(BaseModel):
    username: str
    password: str


class CartAddBody(BaseModel):
    product_id: str
    quantity: int = 1


class CartUpdateBody(BaseModel):
    item_id: int
    quantity: int


class VoiceCommandBody(BaseModel):
    transcript: str
    state: Optional[Dict[str, Any]] = None


class RestockBody(BaseModel):
    product_id: str


class AdminStockToggleBody(BaseModel):
    product_id: str
    in_stock: Optional[bool] = None
    quantity: Optional[int] = None


class DemoWordBody(BaseModel):
    session_id: str
    word: str


class DemoFinishBody(BaseModel):
    session_id: str


def _extract_token(authorization: Optional[str], x_auth_token: Optional[str]) -> Optional[str]:
    if isinstance(x_auth_token, str) and x_auth_token.strip():
        return x_auth_token.strip()
    if isinstance(authorization, str) and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    return None


def _optional_user(authorization: Optional[str], x_auth_token: Optional[str]) -> Optional[Dict[str, Any]]:
    token = _extract_token(authorization, x_auth_token)
    return store.get_user_by_token(token)


def _require_user(authorization: Optional[str], x_auth_token: Optional[str]) -> Dict[str, Any]:
    token = _extract_token(authorization, x_auth_token)
    user = store.get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


# ---- Auth endpoints ----
@app.post("/api/auth/register")
def auth_register(body: AuthRegisterBody) -> dict:
    try:
        store.register_user(body.username, body.password, body.interface_type)
        session = store.login_user(body.username, body.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session["redirect_to"] = (
        "/accessibility" if session["user"]["interface_type"] == "accessibility" else "/normal"
    )
    return session


@app.post("/api/auth/login")
def auth_login(body: AuthLoginBody) -> dict:
    try:
        session = store.login_user(body.username, body.password)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    session["redirect_to"] = (
        "/accessibility" if session["user"]["interface_type"] == "accessibility" else "/normal"
    )
    return session


@app.get("/api/auth/me")
def auth_me(
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    return {"user": user}


@app.post("/api/auth/logout")
def auth_logout(
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    token = _extract_token(authorization, x_auth_token)
    store.logout(token)
    return {"ok": True}


# ---- Shared Search / Photo Search / Suggest / Product ----
@app.get("/api/search")
def search_get(
    q: str = Query(default="", description="Search text or voice transcript"),
    source: str = Query(default="typed", description="typed | voice"),
    use_spelling: bool = Query(default=True),
    limit: int = Query(default=24, ge=1, le=100),
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _optional_user(authorization, x_auth_token)
    return pipeline.search(
        query=q,
        source=source,
        use_spelling=use_spelling,
        limit=limit,
        user_id=user["id"] if user else None,
    )


@app.post("/api/search")
def search_post(
    body: SearchBody,
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _optional_user(authorization, x_auth_token)
    return pipeline.search(
        query=body.query,
        source=body.source,
        use_spelling=body.use_spelling,
        limit=body.limit,
        user_id=user["id"] if user else None,
    )


@app.post("/api/photo-search")
def photo_search_endpoint(
    file: UploadFile = File(...),
    limit: int = Query(default=24, ge=1, le=100),
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _optional_user(authorization, x_auth_token)
    raw = file.file.read()
    return pipeline.photo_search(
        raw_bytes=raw,
        filename=file.filename or "",
        content_type=file.content_type or "",
        user_id=user["id"] if user else None,
        limit=limit,
    )


@app.get("/api/suggest")
def suggest(
    q: str = Query(default="", description="Partial search text"),
    limit: int = Query(default=8, ge=1, le=20),
) -> dict:
    return pipeline.suggest(q=q, limit=limit)


@app.get("/api/product/{product_id}")
def get_product(
    product_id: str,
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _optional_user(authorization, x_auth_token)
    item = pipeline.get_product(product_id, user_id=user["id"] if user else None)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Product '{product_id}' not found")
    return item


# ---- Cart & Orders ----
@app.get("/api/cart")
def api_get_cart(
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    return store.get_cart(user["id"])


@app.post("/api/cart/add")
def api_add_to_cart(
    body: CartAddBody,
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    try:
        return store.add_to_cart(user["id"], body.product_id, body.quantity)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/cart/update")
def api_update_cart(
    body: CartUpdateBody,
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    return store.update_cart_item(user["id"], body.item_id, body.quantity)


@app.delete("/api/cart/{item_id}")
def api_remove_cart(
    item_id: int,
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    return store.remove_cart_item(user["id"], item_id)


@app.post("/api/cart/clear")
def api_clear_cart(
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    return store.clear_cart(user["id"])


@app.post("/api/orders/checkout")
def api_checkout(
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    try:
        return store.checkout(user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/orders")
def api_orders(
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    return {"orders": store.list_orders(user["id"])}


# ---- Notifications ----
@app.get("/api/notifications")
def api_notifications(
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    return store.list_notifications(user["id"])


@app.post("/api/notifications/read")
def api_notifications_read(
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    return store.mark_notifications_read(user["id"])


# ---- Restock Subscriptions & Admin/Demo Stock Panel ----
@app.get("/api/restock/subscriptions")
def api_restock_list(
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    subs = store.get_user_subscriptions(user["id"])
    return {"subscriptions": [pid for pid, active in subs.items() if active]}


@app.post("/api/restock/subscribe")
def api_restock_subscribe(
    body: RestockBody,
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    try:
        return store.subscribe_restock(user["id"], body.product_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/restock/unsubscribe")
def api_restock_unsubscribe(
    body: RestockBody,
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    user = _require_user(authorization, x_auth_token)
    return store.unsubscribe_restock(user["id"], body.product_id)


@app.get("/api/admin/stock")
def api_admin_stock(
    limit: int = Query(default=40, ge=1, le=200),
    only_oos: bool = Query(default=False),
) -> dict:
    return {"items": store.list_admin_stock(limit=limit, only_oos=only_oos)}


@app.post("/api/admin/stock/toggle")
def api_admin_stock_toggle(body: AdminStockToggleBody) -> dict:
    if body.in_stock is None:
        curr = store.get_stock_map([body.product_id]).get(body.product_id.strip().upper(), {"in_stock": True})
        target_in_stock = not curr["in_stock"]
    else:
        target_in_stock = body.in_stock
    try:
        return store.set_stock(body.product_id, in_stock=target_in_stock, quantity=body.quantity)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---- Voice Command Endpoint ----
@app.post("/api/voice/command")
def api_voice_command(
    body: VoiceCommandBody,
    authorization: Optional[str] = Header(default=None),
    x_auth_token: Optional[str] = Header(default=None),
) -> dict:
    token = _extract_token(authorization, x_auth_token)
    user = store.get_user_by_token(token)
    return voice_assistant.handle_command(body.transcript, user=user, state=body.state)


# ---- Judge Demo Streaming Endpoints ----
@app.post("/api/demo/start")
def api_demo_start() -> dict:
    sid = f"demo-{secrets.token_hex(6)}"
    tools = EvalTools()
    agent = StreamingAgent(tools)
    agent.start(sid)
    demo_sessions[sid] = {"agent": agent, "tools": tools, "step": 0, "committed_at": None, "committed_id": None}
    return {"session_id": sid}


@app.post("/api/demo/word")
def api_demo_word(body: DemoWordBody) -> dict:
    sess = demo_sessions.get(body.session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Demo session not found. Start a new session.")
    agent = sess["agent"]
    tools = sess["tools"]
    sess["step"] += 1
    out = agent.observe(body.word) or {}
    commit_pid = out.get("commit")
    if commit_pid and not sess["committed_id"]:
        sess["committed_id"] = commit_pid
        sess["committed_at"] = sess["step"]
    elif out.get("commit"):
        sess["committed_id"] = commit_pid
        sess["committed_at"] = sess["step"]

    product_card = pipeline.get_product(commit_pid) if commit_pid else None
    return {
        "session_id": body.session_id,
        "step": sess["step"],
        "word": body.word,
        "filters": out.get("filters") or {},
        "filter_confidences": out.get("filter_confidences") or {},
        "confidence": out.get("confidence", 0.0),
        "searches": tools.searches,
        "commit": commit_pid,
        "committed_at": sess["committed_at"],
        "committed_id": sess["committed_id"],
        "product": product_card,
    }


@app.post("/api/demo/finish")
def api_demo_finish(body: DemoFinishBody) -> dict:
    sess = demo_sessions.get(body.session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Demo session not found.")
    agent = sess["agent"]
    tools = sess["tools"]
    final_id = agent.finish() or sess.get("committed_id")
    product_card = pipeline.get_product(final_id) if final_id else None
    return {
        "session_id": body.session_id,
        "final_product_id": final_id,
        "committed_at": sess["committed_at"],
        "committed_id": sess["committed_id"],
        "searches": tools.searches,
        "wasted_searches": max(0, tools.searches - 1),
        "product": product_card,
    }


if IMAGES_DIR.exists():
    app.mount("/images", StaticFiles(directory=str(IMAGES_DIR)), name="images")

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/")
    @app.get("/login")
    @app.get("/normal")
    @app.get("/accessibility")
    @app.get("/demo")
    def index() -> FileResponse:
        return FileResponse(str(FRONTEND_DIR / "index.html"))
