from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Query, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, StreamingResponse

from . import captcha as captcha_mod, email_service, llm, store
from .model_config import DEFAULT_MODEL_TIER, HIGH_TIER_DAILY_LIMIT, MODEL_TIERS, ModelTier, is_quota_model_tier, normalize_model_tier, visible_model_tiers
from .models import (
    AdminLifeSummary,
    AdminLifeUpdate,
    AdminModelConfig,
    AdminModelConfigUpdate,
    AdminModelUsageSummary,
    AdminUser,
    AdminUserCreate,
    AdminUserUpdate,
    AnnualTurn,
    AuthResponse,
    BindEmailRequest,
    CaptchaResponse,
    Choice,
    ChoiceSubmit,
    CustomChoiceCommit,
    CustomChoicePreview,
    CustomChoiceRequest,
    DeliveredFutureLetter,
    Life,
    LifeCreate,
    LifeReport,
    LifeShareInfo,
    LifeSnapshot,
    LifeSummary,
    MeStats,
    ModelTierRequest,
    ModelTierStatus,
    PublicAnnualTurn,
    PublicLife,
    PublicLifeSnapshot,
    PublicTimelineResponse,
    RenameRequest,
    RenameResult,
    ResendActivation,
    SealedFutureLetterNotice,
    SiteSettingsResponse,
    SiteSettingsUpdate,
    TimelineResponse,
    UpdateUsernameRequest,
    UserLogin,
    UserProfile,
    UserRegister,
    RoomCreate,
    RoomMemberInfo,
    RoomMode,
    RoomReadyPayload,
    RoomState,
    RoomStatus,
)
from .state import advance_life, build_report, create_life, generate_turn

SESSION_COOKIE = "altlife_session"
SESSION_DAYS = 30
PASSWORD_ITERATIONS = 210_000
SHARE_PATH_PREFIX = "/share"
_COOKIE_SECURE = os.environ.get("ALTLIFE_COOKIE_INSECURE", "").lower() not in ("1", "true")
_last_session_cleanup = 0.0
_life_locks: dict[str, asyncio.Lock] = {}


class _RoomManager:
    def __init__(self) -> None:
        self._connections: dict[str, list[WebSocket]] = {}

    async def connect(self, room_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.setdefault(room_id, []).append(ws)

    def disconnect(self, room_id: str, ws: WebSocket) -> None:
        conns = self._connections.get(room_id, [])
        if ws in conns:
            conns.remove(ws)

    async def broadcast(self, room_id: str, event: dict) -> None:
        conns = self._connections.get(room_id, [])
        dead: list[WebSocket] = []
        for ws in list(conns):
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(room_id, ws)


_room_manager = _RoomManager()

app = FastAPI(title="AltLife API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:5174",
        "http://localhost:5174",
        "http://103.205.254.65:14719",
        "http://altlife.top:14719",
        "http://www.altlife.top:14719",
        "https://altlife.top:14719",
        "https://www.altlife.top:14719",
        "http://tauri.localhost",
        "https://tauri.localhost",
        "tauri://localhost",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup() -> None:
    store.init_db()


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots_txt() -> str:
    return "User-agent: *\nAllow: /\n\nUser-agent: GPTBot\nDisallow: /\n"


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def user_profile(user: dict) -> UserProfile:
    return UserProfile(
        id=user["id"],
        username=user["username"],
        email=user.get("email"),
        created_at=user["created_at"],
        is_admin=bool(user.get("is_admin")),
        beta_enabled=bool(user.get("beta_enabled")),
        is_banned=bool(user.get("is_banned")),
        is_active=bool(user.get("is_active", 1)),
        is_guest=bool(user.get("is_guest", 0)),
    )


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt, digest = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(candidate.hex(), digest)
    except (ValueError, TypeError):
        return False


def set_session_cookie(response: Response, user_id: str) -> str:
    session_id = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + timedelta(days=SESSION_DAYS)
    store.save_session(session_id, user_id, expires_at.isoformat())
    response.set_cookie(
        SESSION_COOKIE,
        session_id,
        max_age=SESSION_DAYS * 24 * 60 * 60,
        httponly=True,
        samesite="lax",
        secure=_COOKIE_SECURE,
    )
    return session_id


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    return token if scheme.lower() == "bearer" and token else None


def _migrate_guest(session_id: str | None, real_user_id: str) -> None:
    if not session_id:
        return
    guest = store.get_session_user(session_id, now_iso())
    if not guest or not bool(guest.get("is_guest", 0)):
        return
    if guest["id"] == real_user_id:
        return
    store.reassign_lives(guest["id"], real_user_id)
    store.delete_guest_user(guest["id"])


def _build_room_state(room: dict) -> RoomState:
    raw_members = store.get_room_members(room["id"])
    members: list[RoomMemberInfo] = []
    for m in raw_members:
        life_summary: dict | None = None
        if m.get("life_id"):
            life_data = store.get_life(m["life_id"])
            if life_data:
                life_summary = life_data
        members.append(RoomMemberInfo(
            user_id=m["user_id"],
            username=m["username"],
            life_id=m.get("life_id"),
            character_name=m.get("character_name"),
            is_ready=bool(m.get("is_ready")),
            current_year=life_summary["current_year"] if life_summary else None,
            age=life_summary["age"] if life_summary else None,
            is_alive=life_summary["is_alive"] if life_summary else None,
            public_state=life_summary["public_state"] if life_summary else None,
        ))
    life_create_data: LifeCreate | None = None
    if room.get("life_create_data"):
        try:
            life_create_data = LifeCreate.model_validate_json(room["life_create_data"])
        except Exception:
            pass
    return RoomState(
        id=room["id"],
        creator_id=room["creator_id"],
        mode=RoomMode(room["mode"]),
        status=RoomStatus(room["status"]),
        invite_token=room["invite_token"],
        life_create_data=life_create_data,
        members=members,
        created_at=room["created_at"],
    )


async def _broadcast_life_update(life_id: str, user_id: str) -> None:
    room = store.get_user_active_room(user_id)
    if not room:
        return
    room_state = _build_room_state(room)
    await _room_manager.broadcast(room["id"], {"type": "room_update", "payload": room_state.model_dump()})


def require_user(
    altlife_session: str | None = Cookie(default=None),
    authorization: str | None = Header(default=None),
) -> dict:
    session_id = altlife_session
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token:
            session_id = token
    if not session_id:
        raise HTTPException(status_code=401, detail="Not authenticated")
    global _last_session_cleanup
    now = time.monotonic()
    if now - _last_session_cleanup > 300:
        _last_session_cleanup = now
        store.delete_expired_sessions(now_iso())
    user = store.get_session_user(session_id, now_iso())
    if not user:
        raise HTTPException(status_code=401, detail="Session expired")
    if bool(user.get("is_banned")):
        store.delete_session(session_id)
        raise HTTPException(status_code=403, detail="User is banned")
    return user


def require_admin(user: dict = Depends(require_user)) -> dict:
    if not bool(user.get("is_admin")):
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


def load_life_or_404(life_id: str) -> Life:
    data = store.get_life(life_id)
    if not data:
        raise HTTPException(status_code=404, detail="Life not found")
    return Life.model_validate(data)


def load_life_for_user(life_id: str, user: dict) -> Life:
    life = load_life_or_404(life_id)
    if store.get_life_owner(life_id) != user["id"]:
        raise HTTPException(status_code=403, detail="Life does not belong to current user")
    return life


def load_turns(life_id: str) -> list[AnnualTurn]:
    return [AnnualTurn.model_validate(item) for item in store.list_turns(life_id)]


def life_snapshot(life: Life) -> LifeSnapshot:
    latest = store.latest_turn(life.id)
    return LifeSnapshot(life=life, current_turn=AnnualTurn.model_validate(latest) if latest else None)


def share_info(share: dict) -> LifeShareInfo:
    return LifeShareInfo(
        token=share["token"],
        share_path=f"{SHARE_PATH_PREFIX}/{share['token']}",
        created_at=share["created_at"],
        is_active=share.get("revoked_at") is None,
    )


def today_key() -> str:
    return datetime.now(UTC).date().isoformat()


def _user_is_activated(user: dict) -> bool:
    return bool(user.get("is_active", 1)) and bool(user.get("email"))


def model_tier_status(user: dict, effective_tier: ModelTier | None = None) -> ModelTierStatus:
    beta_enabled = bool(user.get("beta_enabled"))
    enabled_tiers = [item["tier"] for item in store.list_model_configs(visible_model_tiers(beta_enabled)) if item.get("enabled")]
    if not _user_is_activated(user):
        enabled_tiers = [t for t in enabled_tiers if t == "low"]
    selected = normalize_model_tier(store.get_model_preference(user["id"]), beta_enabled=beta_enabled)
    if selected not in enabled_tiers:
        selected = DEFAULT_MODEL_TIER if DEFAULT_MODEL_TIER in enabled_tiers else (enabled_tiers[0] if enabled_tiers else DEFAULT_MODEL_TIER)
        store.set_model_preference(user["id"], selected)
    high_daily_limit_value = user.get("high_daily_limit")
    high_daily_limit = HIGH_TIER_DAILY_LIMIT if high_daily_limit_value is None else int(high_daily_limit_value)
    used = store.get_high_model_usage(user["id"], today_key())
    remaining = max(0, high_daily_limit - used)
    if is_quota_model_tier(selected) and remaining <= 0:
        selected = DEFAULT_MODEL_TIER
        store.set_model_preference(user["id"], selected)
    return ModelTierStatus(
        selected_tier=selected,
        effective_tier=effective_tier or selected,
        available_tiers=enabled_tiers,
        beta_enabled=beta_enabled,
        high_daily_limit=high_daily_limit,
        high_remaining=remaining,
        high_exhausted=remaining <= 0,
    )


def admin_model_config(config: dict) -> AdminModelConfig:
    return AdminModelConfig(
        tier=config["tier"],
        enabled=bool(config.get("enabled")),
        has_api_key=bool(config.get("api_key")),
        base_url=config.get("base_url"),
        model=config.get("model"),
        input_cost_per_million=float(config.get("input_cost_per_million") or 0),
        output_cost_per_million=float(config.get("output_cost_per_million") or 0),
        updated_at=config.get("updated_at"),
    )


def usage_context(user: dict, request_type: str, life_id: str | None = None) -> dict[str, str]:
    ctx: dict[str, str] = {"user_id": user["id"], "request_type": request_type}
    if life_id:
        ctx["life_id"] = life_id
    return ctx


def consume_model_tier(user: dict) -> ModelTier:
    beta_enabled = bool(user.get("beta_enabled"))
    enabled_tiers = [item["tier"] for item in store.list_model_configs(visible_model_tiers(beta_enabled)) if item.get("enabled")]
    if not _user_is_activated(user):
        enabled_tiers = [t for t in enabled_tiers if t == "low"]
    selected = normalize_model_tier(store.get_model_preference(user["id"]), beta_enabled=beta_enabled)
    if selected not in enabled_tiers:
        selected = DEFAULT_MODEL_TIER if DEFAULT_MODEL_TIER in enabled_tiers else (enabled_tiers[0] if enabled_tiers else DEFAULT_MODEL_TIER)
        store.set_model_preference(user["id"], selected)
    if not is_quota_model_tier(selected):
        return selected
    high_daily_limit_value = user.get("high_daily_limit")
    high_daily_limit = HIGH_TIER_DAILY_LIMIT if high_daily_limit_value is None else int(high_daily_limit_value)
    new_used, incremented = store.increment_high_model_usage_if_under(user["id"], today_key(), high_daily_limit)
    if not incremented:
        store.set_model_preference(user["id"], DEFAULT_MODEL_TIER)
        return DEFAULT_MODEL_TIER
    if new_used >= high_daily_limit:
        store.set_model_preference(user["id"], DEFAULT_MODEL_TIER)
    return selected


def public_life(life: Life) -> PublicLife:
    return PublicLife.model_validate(life.model_dump(exclude={"hidden_state"}))


def public_turn(turn: AnnualTurn) -> PublicAnnualTurn:
    return PublicAnnualTurn.model_validate(turn.model_dump(exclude={"life_id", "hidden_state"}))


def public_snapshot(life: Life) -> PublicLifeSnapshot:
    latest = store.latest_turn(life.id)
    return PublicLifeSnapshot(
        life=public_life(life),
        current_turn=public_turn(AnnualTurn.model_validate(latest)) if latest else None,
    )


def public_timeline(life: Life) -> PublicTimelineResponse:
    turns = load_turns(life.id)
    return PublicTimelineResponse(
        life=public_life(life),
        turns=[public_turn(turn) for turn in turns],
        collapsed_branches=[branch for turn in turns for branch in turn.collapsed_branches],
    )


def future_letter_delivery_age(age: int) -> int | None:
    return {
        14: 18,
        17: 25,
        18: 25,
        29: 40,
        30: 40,
        40: 55,
        55: 70,
    }.get(age)


def sealed_letter_notice(letter: dict) -> SealedFutureLetterNotice:
    return SealedFutureLetterNotice.model_validate(letter)


def delivered_letter(letter: dict) -> DeliveredFutureLetter:
    return DeliveredFutureLetter.model_validate(letter)


def snapshot_with_letters(
    life: Life,
    current_turn: AnnualTurn | None,
    new_letter_notice: SealedFutureLetterNotice | None = None,
) -> LifeSnapshot:
    due = store.list_due_letters(life.id, life.current_year)
    delivered = [delivered_letter(letter) for letter in due]
    store.mark_letters_delivered([letter.id for letter in delivered])
    return LifeSnapshot(
        life=life,
        current_turn=current_turn,
        due_letters=delivered,
        new_letter_notice=new_letter_notice,
    )


def latest_turn_or_404(life_id: str) -> AnnualTurn:
    latest = store.latest_turn(life_id)
    if not latest:
        raise HTTPException(status_code=404, detail="Current turn not found")
    return AnnualTurn.model_validate(latest)


async def maybe_create_future_letter(
    life: Life,
    completed_turn: AnnualTurn,
    user: dict,
    model_tier: ModelTier,
) -> SealedFutureLetterNotice | None:
    deliver_age = future_letter_delivery_age(completed_turn.age)
    if deliver_age is None or not life.is_alive:
        return None
    deliver_year = life.profile.birth_year + deliver_age
    existing = store.find_future_letter(life.id, completed_turn.year, deliver_year)
    if existing:
        return sealed_letter_notice(existing)
    generated = await llm.generate_future_letter(life, completed_turn, deliver_age, model_tier, usage_context=usage_context(user, "future_letter", life.id))
    saved = store.create_future_letter(
        {
            "id": str(uuid.uuid4()),
            "life_id": life.id,
            "created_turn_id": completed_turn.id,
            "created_year": completed_turn.year,
            "created_age": completed_turn.age,
            "deliver_year": generated["deliver_year"],
            "deliver_age": generated["deliver_age"],
            "title": generated["title"],
            "teaser": generated["teaser"],
            "sealed_body": generated["sealed_body"],
            "created_at": now_iso(),
        },
        user["id"],
    )
    return sealed_letter_notice(saved) if saved else None


def load_shared_life(token: str) -> Life:
    share = store.get_share_by_token(token)
    if not share:
        raise HTTPException(status_code=404, detail="Share link not found")
    life = load_life_or_404(share["life_id"])
    store.touch_life_share(token)
    return life


def stream_event(kind: str, payload: object) -> str:
    return json.dumps({"type": kind, "payload": payload}, ensure_ascii=False) + "\n"


async def stream_snapshot(producer) -> AsyncIterator[str]:
    queue: asyncio.Queue[tuple[str, object] | None] = asyncio.Queue()

    def on_chunk(text: str) -> None:
        queue.put_nowait(("chunk", text))

    async def run() -> None:
        try:
            result = await producer(on_chunk)
            await queue.put(("final", result.model_dump()))
        except Exception as exc:
            await queue.put(("error", str(exc)))
        finally:
            await queue.put(None)

    task = asyncio.create_task(run())
    yield stream_event("status", "正在整理人生档案...")
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            kind, payload = item
            yield stream_event(kind, payload)
    finally:
        # Shield the producer so it runs to completion even when the
        # client disconnects mid-stream.  Without this, Starlette tears
        # down the generator on disconnect and the CancelledError
        # propagates into the task, leaving the DB half-committed
        # (choice saved to timeline but life state / next turn not
        # persisted).
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            # shield() re-raises CancelledError in *us* while keeping
            # the inner task alive.  Swallow it and let the task finish
            # in the background.
            pass


def streaming_response(producer) -> StreamingResponse:
    return StreamingResponse(stream_snapshot(producer), media_type="application/x-ndjson")


async def create_snapshot(profile: LifeCreate, user: dict, on_chunk=None) -> LifeSnapshot:
    life = create_life(profile)
    model_tier = consume_model_tier(user)
    turn = await generate_turn(life, [], model_tier=model_tier, on_chunk=on_chunk, usage_context=usage_context(user, "year_generation", life.id))
    store.save_life(life.model_dump(), user_id=user["id"])
    store.save_turn(turn.model_dump())
    return snapshot_with_letters(life, turn)


async def submit_choice_snapshot(life_id: str, body: ChoiceSubmit, user: dict, on_chunk=None) -> LifeSnapshot:
    lock = _life_locks.setdefault(life_id, asyncio.Lock())
    async with lock:
        life = load_life_for_user(life_id, user)
        if not life.is_alive:
            raise HTTPException(status_code=409, detail="Life already ended")
        latest_data = store.latest_turn(life_id)
        if not latest_data:
            raise HTTPException(status_code=404, detail="Current turn not found")
        turn = AnnualTurn.model_validate(latest_data)
        if turn.selected_choice:
            raise HTTPException(status_code=409, detail="Choice already submitted for this turn")
        selected = next((choice for choice in turn.choices if choice.id == body.choice_id), None)
        if not selected:
            raise HTTPException(status_code=400, detail="Choice not found")
        model_tier = consume_model_tier(user)
        life, completed_turn = await advance_life(life, turn, selected, model_tier, usage_context=usage_context(user, "death_summary", life_id))
        store.save_turn(completed_turn.model_dump())
        new_letter_notice = await maybe_create_future_letter(life, completed_turn, user, model_tier)
        if life.is_alive:
            next_turn = await generate_turn(
                life,
                [item.model_dump() for item in load_turns(life_id)],
                model_tier=model_tier,
                on_chunk=on_chunk,
                usage_context=usage_context(user, "year_generation", life_id),
            )
            store.save_turn(next_turn.model_dump())
        else:
            next_turn = completed_turn
            report = build_report(life, load_turns(life_id))
            store.save_report(life_id, report.model_dump())
        store.save_life(life.model_dump())
        asyncio.create_task(_broadcast_life_update(life_id, user["id"]))
        return snapshot_with_letters(life, next_turn, new_letter_notice)


async def commit_custom_choice_snapshot(life_id: str, body: CustomChoiceCommit, user: dict, on_chunk=None) -> LifeSnapshot:
    lock = _life_locks.setdefault(life_id, asyncio.Lock())
    async with lock:
        life = load_life_for_user(life_id, user)
        if not life.is_alive:
            raise HTTPException(status_code=409, detail="Life already ended")
        turn = latest_turn_or_404(life_id)
        custom = Choice.model_validate(body.choice.model_dump() | {"id": "CUSTOM"})
        turn.choices.append(custom)
        if body.choice.requires and any(word in body.choice.requires for word in ["改名", "名字", "姓名", "外号", "霸凌"]):
            turn.rename_opportunity = llm.detect_rename_opportunity(body.choice.requires, "custom")
        model_tier = consume_model_tier(user)
        life, completed_turn = await advance_life(life, turn, custom, model_tier, usage_context=usage_context(user, "death_summary", life_id))
        store.save_turn(completed_turn.model_dump())
        new_letter_notice = await maybe_create_future_letter(life, completed_turn, user, model_tier)
        if life.is_alive:
            next_turn = await generate_turn(
                life,
                [item.model_dump() for item in load_turns(life_id)],
                model_tier=model_tier,
                on_chunk=on_chunk,
                usage_context=usage_context(user, "year_generation", life_id),
            )
            store.save_turn(next_turn.model_dump())
        else:
            next_turn = completed_turn
            report = build_report(life, load_turns(life_id))
            store.save_report(life_id, report.model_dump())
        store.save_life(life.model_dump())
        asyncio.create_task(_broadcast_life_update(life_id, user["id"]))
        return snapshot_with_letters(life, next_turn, new_letter_notice)


async def rename_life_snapshot(life_id: str, body: RenameRequest, user: dict) -> RenameResult:
    life = load_life_for_user(life_id, user)
    if not life.is_alive:
        raise HTTPException(status_code=409, detail="Life already ended")
    if life.rename_count >= 3:
        current_turn = latest_turn_or_404(life_id)
        return RenameResult(
            approved=False,
            reason="你已经完成了三次改名，这一年还能触发事件，但不能再继续改名了。",
            snapshot=snapshot_with_letters(life, current_turn),
        )
    turn = latest_turn_or_404(life_id)
    opportunity = turn.rename_opportunity
    if not opportunity:
        opportunity = llm.detect_rename_opportunity(body.new_name, "bad_name")
    if not opportunity:
        raise HTTPException(status_code=400, detail="Current turn does not allow renaming")
    model_tier = consume_model_tier(user)
    approval = await llm.approve_rename(life, body.new_name, opportunity, model_tier, usage_context=usage_context(user, "rename_approval", life_id))
    if approval.get("approved"):
        life.profile = life.profile.model_copy(update={"name": body.new_name})
        life.rename_count += 1
        store.save_life(life.model_dump())
    current_turn = latest_turn_or_404(life_id)
    snapshot = snapshot_with_letters(life, current_turn)
    return RenameResult(approved=bool(approval.get("approved")), reason=str(approval.get("reason") or "这次改名没有通过。"), snapshot=snapshot)


@app.get("/api/auth/captcha", response_model=CaptchaResponse)
def get_captcha() -> CaptchaResponse:
    captcha_id, image = captcha_mod.generate_captcha()
    return CaptchaResponse(captcha_id=captcha_id, image=image)


@app.post("/api/auth/guest", response_model=AuthResponse)
def guest_login(response: Response) -> AuthResponse:
    rand = secrets.token_urlsafe(8)
    user_dict = {
        "id": secrets.token_urlsafe(16),
        "username": f"guest_{rand}",
        "password_hash": secrets.token_urlsafe(32),
        "email": None,
        "is_active": True,
        "is_guest": True,
    }
    store.create_user(user_dict)
    saved = store.get_user(user_dict["id"])
    if not saved:
        raise HTTPException(status_code=500, detail="Guest creation failed")
    session_token = set_session_cookie(response, saved["id"])
    return AuthResponse(user=user_profile(saved), session_token=session_token)


@app.post("/api/auth/register", response_model=AuthResponse)
def register(
    body: UserRegister,
    response: Response,
    altlife_session: str | None = Cookie(default=None),
    authorization: str | None = Header(default=None),
) -> AuthResponse:
    config = email_service.get_email_config()
    if not store.verify_captcha(body.captcha_id, body.captcha_answer, now_iso()):
        raise HTTPException(status_code=400, detail="验证码错误或已过期")
    email = body.email.strip().lower()
    allowed_domains = [d.strip() for d in config.get("allowed_email_domains", "qq.com,gmail.com").split(",") if d.strip()]
    if allowed_domains:
        domain = email.rsplit("@", 1)[-1] if "@" in email else ""
        if domain not in allowed_domains:
            raise HTTPException(status_code=400, detail=f"仅支持以下邮箱：{', '.join(allowed_domains)}")
    if store.get_user_by_email(email):
        raise HTTPException(status_code=409, detail="该邮箱已被注册")
    username = body.username.strip().lower()
    if store.get_user_by_username(username):
        raise HTTPException(status_code=409, detail="用户名已存在")
    activation_required = config.get("activation_required", "true").lower() in ("1", "true", "yes")
    user_dict = {
        "id": secrets.token_urlsafe(16),
        "username": username,
        "password_hash": hash_password(body.password),
        "email": email,
        "is_active": not activation_required,
        "is_guest": False,
    }
    try:
        store.create_user(user_dict)
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="用户名已存在") from None
    saved = store.get_user(user_dict["id"])
    if not saved:
        raise HTTPException(status_code=500, detail="User creation failed")
    if activation_required:
        _send_activation(saved, config)
    _migrate_guest(altlife_session or _bearer(authorization), saved["id"])
    session_token = set_session_cookie(response, saved["id"])
    return AuthResponse(user=user_profile(saved), session_token=session_token, activation_required=activation_required)


def _send_activation(user: dict, config: dict[str, str]) -> None:
    token = secrets.token_urlsafe(32)
    expires_at = (datetime.now(UTC) + timedelta(hours=24)).isoformat()
    store.delete_activation_tokens_for_user(user["id"])
    store.create_activation_token(token, user["id"], expires_at)
    base_url = config.get("site_base_url", "https://altlife.top:14719").rstrip("/")
    activation_url = f"{base_url}/api/auth/activate/{token}"
    email_service.send_activation_email(user["email"], user["username"], activation_url)


@app.get("/api/auth/activate/{token}", response_model=None)
def activate_account(token: str) -> RedirectResponse | HTMLResponse:
    row = store.get_activation_token(token, now_iso())
    if not row:
        return HTMLResponse(_activation_error_html(), status_code=400)
    store.set_user_active(row["user_id"])
    store.delete_activation_tokens_for_user(row["user_id"])
    config = email_service.get_email_config()
    base_url = config.get("site_base_url", "https://altlife.top:14719").rstrip("/")
    return RedirectResponse(f"{base_url}?activated=1", status_code=302)


def _activation_error_html() -> str:
    return """\
<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>AltLife - 激活失败</title></head>
<body style="margin:0;padding:60px 20px;background:#111315;font-family:Georgia,'Noto Serif SC',serif;color:#d9cdae;text-align:center;">
<h1 style="color:#f2ead8;letter-spacing:2px;">AltLife</h1>
<p style="font-size:16px;color:#a89b84;margin:24px 0;">激活链接无效或已过期。</p>
<p style="font-size:14px;color:#6b6156;">请返回网站重新发送激活邮件。</p>
</body></html>"""


@app.post("/api/auth/resend-activation")
def resend_activation(body: ResendActivation) -> dict[str, bool]:
    email = body.email.strip().lower()
    user = store.get_user_by_email(email)
    if user and not bool(user.get("is_active", 1)):
        config = email_service.get_email_config()
        _send_activation(user, config)
    return {"ok": True}


@app.post("/api/auth/login", response_model=AuthResponse)
def login(
    body: UserLogin,
    response: Response,
    altlife_session: str | None = Cookie(default=None),
    authorization: str | None = Header(default=None),
) -> AuthResponse:
    identifier = body.identifier.strip().lower()
    if "@" in identifier:
        user = store.get_user_by_email(identifier)
    else:
        user = store.get_user_by_username(identifier)
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="用户名/邮箱或密码错误")
    if bool(user.get("is_banned")):
        raise HTTPException(status_code=403, detail="User is banned")
    _migrate_guest(altlife_session or _bearer(authorization), user["id"])
    session_token = set_session_cookie(response, user["id"])
    return AuthResponse(user=user_profile(user), session_token=session_token)


@app.post("/api/auth/logout")
def logout(
    response: Response,
    altlife_session: str | None = Cookie(default=None),
    authorization: str | None = Header(default=None),
) -> dict[str, bool]:
    session_id = altlife_session
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token:
            session_id = token
    if session_id:
        store.delete_session(session_id)
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@app.get("/api/auth/me", response_model=AuthResponse)
def me(user: dict = Depends(require_user)) -> AuthResponse:
    return AuthResponse(user=user_profile(user))


@app.post("/api/me/bind-email", response_model=AuthResponse)
def bind_email(body: BindEmailRequest, user: dict = Depends(require_user)) -> AuthResponse:
    config = email_service.get_email_config()
    if not store.verify_captcha(body.captcha_id, body.captcha_answer, now_iso()):
        raise HTTPException(status_code=400, detail="验证码错误或已过期")
    email = body.email.strip().lower()
    allowed_domains = [d.strip() for d in config.get("allowed_email_domains", "qq.com,gmail.com").split(",") if d.strip()]
    if allowed_domains:
        domain = email.rsplit("@", 1)[-1] if "@" in email else ""
        if domain not in allowed_domains:
            raise HTTPException(status_code=400, detail=f"仅支持以下邮箱：{', '.join(allowed_domains)}")
    existing = store.get_user_by_email(email)
    if existing and existing["id"] != user["id"]:
        raise HTTPException(status_code=409, detail="该邮箱已被其他账户使用")
    is_change = bool(user.get("email")) and user.get("email", "").lower() != email
    store.set_user_email(user["id"], email)
    if is_change:
        store.set_user_inactive(user["id"])
        _send_activation(store.get_user(user["id"]) or user, config)
    updated = store.get_user(user["id"])
    return AuthResponse(user=user_profile(updated or user))


@app.get("/api/me/stats", response_model=MeStats)
def me_stats(user: dict = Depends(require_user)) -> MeStats:
    lives_count = store.count_user_lives(user["id"])
    high_daily_limit_value = user.get("high_daily_limit")
    high_daily_limit = HIGH_TIER_DAILY_LIMIT if high_daily_limit_value is None else int(high_daily_limit_value)
    high_used_today = store.get_high_model_usage(user["id"], today_key())
    return MeStats(
        lives_count=lives_count,
        high_used_today=high_used_today,
        high_daily_limit=high_daily_limit,
        created_at=user["created_at"],
        is_active=bool(user.get("is_active", 1)),
        email=user.get("email"),
    )


@app.patch("/api/me/username", response_model=AuthResponse)
def update_username(body: UpdateUsernameRequest, user: dict = Depends(require_user)) -> AuthResponse:
    new_username = body.username.strip().lower()
    if store.get_user_by_username(new_username):
        raise HTTPException(status_code=409, detail="用户名已存在")
    try:
        store.set_user_username(user["id"], new_username)
    except Exception:
        raise HTTPException(status_code=409, detail="用户名已存在") from None
    updated = store.get_user(user["id"])
    return AuthResponse(user=user_profile(updated or user))


@app.get("/api/me/lives", response_model=list[LifeSummary])
def my_lives(user: dict = Depends(require_user)) -> list[LifeSummary]:
    return [LifeSummary.model_validate(item) for item in store.list_life_summaries(user["id"])]


@app.get("/api/admin/users", response_model=list[AdminUser])
def admin_users(_: dict = Depends(require_admin)) -> list[AdminUser]:
    return [AdminUser.model_validate(item) for item in store.list_admin_users(today_key())]


@app.get("/api/admin/lives", response_model=list[AdminLifeSummary])
def admin_lives(user_id: str | None = None, include_archived: bool = True, _: dict = Depends(require_admin)) -> list[AdminLifeSummary]:
    if user_id and not store.get_user(user_id):
        raise HTTPException(status_code=404, detail="User not found")
    return [AdminLifeSummary.model_validate(item) for item in store.list_admin_life_summaries(user_id, include_archived)]


@app.get("/api/admin/lives/{life_id}", response_model=LifeSnapshot)
def get_admin_life(life_id: str, _: dict = Depends(require_admin)) -> LifeSnapshot:
    return life_snapshot(load_life_or_404(life_id))


@app.patch("/api/admin/lives/{life_id}", response_model=LifeSnapshot)
def update_admin_life(life_id: str, body: AdminLifeUpdate, _: dict = Depends(require_admin)) -> LifeSnapshot:
    life = load_life_or_404(life_id)
    updates = body.model_dump(exclude_unset=True)
    if "public_state" in updates:
        updates["public_state"] = {key: int(value) for key, value in updates["public_state"].items()}
    if "hidden_state" in updates:
        updates["hidden_state"] = {key: int(value) for key, value in updates["hidden_state"].items()}
    life = life.model_copy(update=updates)
    store.save_life(life.model_dump())
    # Sync state edits into the latest pending turn so advance_life won't
    # revert them — advance_life reads turn.public_state / turn.hidden_state,
    # not life.public_state / life.hidden_state.
    turn_updates = {}
    if "public_state" in updates:
        turn_updates["public_state"] = updates["public_state"]
    if "hidden_state" in updates:
        turn_updates["hidden_state"] = updates["hidden_state"]
    if turn_updates:
        latest = store.latest_turn(life_id)
        if latest and not latest.get("selected_choice"):
            latest.update(turn_updates)
            store.save_turn(latest)
    return life_snapshot(life)


@app.post("/api/admin/lives/{life_id}/revive", response_model=LifeSnapshot)
def revive_admin_life(life_id: str, _: dict = Depends(require_admin)) -> LifeSnapshot:
    life = load_life_or_404(life_id)
    life = life.model_copy(update={"is_alive": True, "death_year": None, "death_cause": None, "epitaph": None})
    store.save_life(life.model_dump())
    store.delete_report(life_id)
    return life_snapshot(life)


@app.post("/api/admin/lives/{life_id}/archive", response_model=AdminLifeSummary)
def archive_admin_life(life_id: str, _: dict = Depends(require_admin)) -> AdminLifeSummary:
    if not store.set_life_archived(life_id, True):
        raise HTTPException(status_code=404, detail="Life not found")
    summary = store.admin_life_summary(life_id)
    if not summary:
        raise HTTPException(status_code=404, detail="Life not found")
    return AdminLifeSummary.model_validate(summary)


@app.post("/api/admin/lives/{life_id}/unarchive", response_model=AdminLifeSummary)
def unarchive_admin_life(life_id: str, _: dict = Depends(require_admin)) -> AdminLifeSummary:
    if not store.set_life_archived(life_id, False):
        raise HTTPException(status_code=404, detail="Life not found")
    summary = store.admin_life_summary(life_id)
    if not summary:
        raise HTTPException(status_code=404, detail="Life not found")
    return AdminLifeSummary.model_validate(summary)


@app.delete("/api/admin/lives/{life_id}")
def delete_admin_life(life_id: str, _: dict = Depends(require_admin)) -> dict[str, bool]:
    if not store.delete_life(life_id):
        raise HTTPException(status_code=404, detail="Life not found")
    return {"ok": True}


@app.post("/api/admin/users", response_model=AdminUser)
def create_admin_user(body: AdminUserCreate, _: dict = Depends(require_admin)) -> AdminUser:
    username = body.username.strip().lower()
    if store.get_user_by_username(username):
        raise HTTPException(status_code=409, detail="Username already exists")
    try:
        created = store.admin_create_user(
            {
                "id": secrets.token_urlsafe(16),
                "username": username,
                "password_hash": hash_password(body.password),
                "is_admin": body.is_admin,
                "beta_enabled": body.beta_enabled,
                "is_banned": body.is_banned,
                "high_daily_limit": HIGH_TIER_DAILY_LIMIT,
            },
            today_key(),
        )
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="Username already exists") from None
    if not created:
        raise HTTPException(status_code=500, detail="User creation failed")
    return AdminUser.model_validate(created)


@app.patch("/api/admin/users/{user_id}", response_model=AdminUser)
def update_admin_user(user_id: str, body: AdminUserUpdate, admin: dict = Depends(require_admin)) -> AdminUser:
    if not store.get_user(user_id):
        raise HTTPException(status_code=404, detail="User not found")
    updates: dict[str, object] = {}
    if body.username is not None:
        username = body.username.strip().lower()
        existing = store.get_user_by_username(username)
        if existing and existing["id"] != user_id:
            raise HTTPException(status_code=409, detail="Username already exists")
        updates["username"] = username
    if body.password is not None:
        updates["password_hash"] = hash_password(body.password)
    if body.is_admin is not None:
        if user_id == admin["id"] and not body.is_admin:
            raise HTTPException(status_code=400, detail="Cannot remove your own admin access")
        if not body.is_admin and store.admin_count_users(is_admin=True) <= 1 and bool(store.get_user(user_id).get("is_admin")):
            raise HTTPException(status_code=400, detail="Cannot remove the last admin")
        updates["is_admin"] = body.is_admin
    if body.beta_enabled is not None:
        updates["beta_enabled"] = body.beta_enabled
    if body.is_banned is not None:
        if user_id == admin["id"] and body.is_banned:
            raise HTTPException(status_code=400, detail="Cannot ban yourself")
        updates["is_banned"] = body.is_banned
    if body.high_daily_limit is not None:
        updates["high_daily_limit"] = body.high_daily_limit
    if body.high_used_today is not None:
        updates["high_used_today"] = body.high_used_today
    updated = store.admin_update_user(user_id, updates, today_key())
    if not updated:
        raise HTTPException(status_code=404, detail="User not found")
    return AdminUser.model_validate(updated)


@app.delete("/api/admin/users/{user_id}")
def delete_admin_user(user_id: str, admin: dict = Depends(require_admin)) -> dict[str, bool]:
    target = store.get_user(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if user_id == admin["id"]:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")
    if bool(target.get("is_admin")) and store.admin_count_users(is_admin=True) <= 1:
        raise HTTPException(status_code=400, detail="Cannot delete the last admin")
    deleted = store.admin_delete_user(user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="User not found")
    return {"ok": True}


@app.get("/api/admin/models", response_model=list[AdminModelConfig])
def admin_models(_: dict = Depends(require_admin)) -> list[AdminModelConfig]:
    return [admin_model_config(item) for item in store.list_model_configs(MODEL_TIERS)]


@app.get("/api/admin/models/usage", response_model=AdminModelUsageSummary)
def admin_model_usage(_: dict = Depends(require_admin)) -> AdminModelUsageSummary:
    return AdminModelUsageSummary.model_validate(store.get_model_usage_summary())


@app.get("/api/admin/request-logs")
def admin_request_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    user_id: str | None = Query(default=None),
    life_id: str | None = Query(default=None),
    model: str | None = Query(default=None),
    request_type: str | None = Query(default=None),
    _: dict = Depends(require_admin),
) -> dict:
    return store.list_request_logs(
        page=page,
        page_size=page_size,
        user_id=user_id,
        life_id=life_id,
        model=model,
        request_type=request_type,
    )


@app.patch("/api/admin/models/{tier}", response_model=AdminModelConfig)
def update_admin_model(tier: ModelTier, body: AdminModelConfigUpdate, _: dict = Depends(require_admin)) -> AdminModelConfig:
    updates = body.model_dump(exclude_unset=True)
    for key in ("api_key", "base_url", "model"):
        if key in updates and isinstance(updates[key], str):
            value = updates[key].strip()
            updates[key] = value or None
    updated = store.upsert_model_config(tier, updates)
    return admin_model_config(updated)


@app.get("/api/admin/settings", response_model=SiteSettingsResponse)
def admin_get_settings(_: dict = Depends(require_admin)) -> SiteSettingsResponse:
    config = email_service.get_email_config()
    return SiteSettingsResponse(
        allowed_email_domains=config.get("allowed_email_domains", "qq.com,gmail.com"),
        activation_required=config.get("activation_required", "true"),
        email_from=config.get("email_from", "register@altlife.top"),
        email_from_name=config.get("email_from_name", "AltLife"),
        site_base_url=config.get("site_base_url", "https://altlife.top"),
    )


@app.patch("/api/admin/settings", response_model=SiteSettingsResponse)
def admin_update_settings(body: SiteSettingsUpdate, _: dict = Depends(require_admin)) -> SiteSettingsResponse:
    updates = body.model_dump(exclude_unset=True)
    for key in list(updates):
        if isinstance(updates[key], str):
            updates[key] = updates[key].strip()
    if updates:
        store.set_site_settings(updates)
    return admin_get_settings(_)


@app.get("/api/me/model-tier", response_model=ModelTierStatus)
def get_model_tier(user: dict = Depends(require_user)) -> ModelTierStatus:
    return model_tier_status(user)


@app.put("/api/me/model-tier", response_model=ModelTierStatus)
def set_model_tier(body: ModelTierRequest, user: dict = Depends(require_user)) -> ModelTierStatus:
    tier = normalize_model_tier(body.tier, beta_enabled=bool(user.get("beta_enabled")))
    high_daily_limit_value = user.get("high_daily_limit")
    high_daily_limit = HIGH_TIER_DAILY_LIMIT if high_daily_limit_value is None else int(high_daily_limit_value)
    if is_quota_model_tier(tier) and store.get_high_model_usage(user["id"], today_key()) >= high_daily_limit:
        tier = DEFAULT_MODEL_TIER
    store.set_model_preference(user["id"], tier)
    return model_tier_status(user)


@app.get("/api/me/lives/{life_id}/share", response_model=LifeShareInfo | None)
def get_share(life_id: str, user: dict = Depends(require_user)) -> LifeShareInfo | None:
    load_life_for_user(life_id, user)
    share = store.get_life_share(user["id"], life_id)
    return share_info(share) if share else None


@app.post("/api/me/lives/{life_id}/share", response_model=LifeShareInfo)
def create_share(life_id: str, user: dict = Depends(require_user)) -> LifeShareInfo:
    load_life_for_user(life_id, user)
    share = store.create_life_share(secrets.token_urlsafe(24), user["id"], life_id)
    return share_info(share)


@app.delete("/api/me/lives/{life_id}/share")
def revoke_share(life_id: str, user: dict = Depends(require_user)) -> dict[str, bool]:
    load_life_for_user(life_id, user)
    store.revoke_life_share(user["id"], life_id)
    return {"ok": True}


@app.get("/api/share/{token}", response_model=PublicLifeSnapshot)
def get_shared_life(token: str) -> PublicLifeSnapshot:
    return public_snapshot(load_shared_life(token))


@app.get("/api/share/{token}/timeline", response_model=PublicTimelineResponse)
def get_shared_timeline(token: str) -> PublicTimelineResponse:
    return public_timeline(load_shared_life(token))


@app.get("/api/share/{token}/report", response_model=LifeReport)
def get_shared_report(token: str) -> LifeReport:
    life = load_shared_life(token)
    existing = store.get_report(life.id)
    if existing:
        return LifeReport.model_validate(existing)
    if life.is_alive:
        raise HTTPException(status_code=409, detail="Life is still alive")
    result = build_report(life, load_turns(life.id))
    store.save_report(life.id, result.model_dump())
    return result


@app.post("/api/lives", response_model=LifeSnapshot)
async def create(profile: LifeCreate, user: dict = Depends(require_user)) -> LifeSnapshot:
    return await create_snapshot(profile, user)


@app.post("/api/lives/stream")
async def create_stream(profile: LifeCreate, user: dict = Depends(require_user)) -> StreamingResponse:
    return streaming_response(lambda on_chunk: create_snapshot(profile, user, on_chunk=on_chunk))


@app.get("/api/lives/{life_id}", response_model=LifeSnapshot)
def get_life(life_id: str, user: dict = Depends(require_user)) -> LifeSnapshot:
    life = load_life_for_user(life_id, user)
    latest = store.latest_turn(life_id)
    return snapshot_with_letters(life, AnnualTurn.model_validate(latest) if latest else None)


@app.post("/api/lives/{life_id}/choices", response_model=LifeSnapshot)
async def submit_choice(life_id: str, body: ChoiceSubmit, user: dict = Depends(require_user)) -> LifeSnapshot:
    return await submit_choice_snapshot(life_id, body, user)


@app.post("/api/lives/{life_id}/choices/stream")
async def submit_choice_stream(life_id: str, body: ChoiceSubmit, user: dict = Depends(require_user)) -> StreamingResponse:
    return streaming_response(lambda on_chunk: submit_choice_snapshot(life_id, body, user, on_chunk=on_chunk))


@app.post("/api/lives/{life_id}/custom-choice", response_model=CustomChoicePreview)
async def custom_choice(life_id: str, body: CustomChoiceRequest, user: dict = Depends(require_user)) -> CustomChoicePreview:
    life = load_life_for_user(life_id, user)
    model_tier = consume_model_tier(user)
    result = await llm.parse_custom_choice(life, body.text, model_tier=model_tier, usage_context=usage_context(user, "custom_choice_parse", life_id))
    preview = CustomChoicePreview.model_validate(result)
    if preview.rename_opportunity:
        turn = latest_turn_or_404(life_id)
        turn.rename_opportunity = preview.rename_opportunity
        store.save_turn(turn.model_dump())
    return preview


@app.post("/api/lives/{life_id}/rename", response_model=RenameResult)
async def rename_life(life_id: str, body: RenameRequest, user: dict = Depends(require_user)) -> RenameResult:
    return await rename_life_snapshot(life_id, body, user)


@app.post("/api/lives/{life_id}/custom-choice/commit", response_model=LifeSnapshot)
async def commit_custom_choice(life_id: str, body: CustomChoiceCommit, user: dict = Depends(require_user)) -> LifeSnapshot:
    return await commit_custom_choice_snapshot(life_id, body, user)


@app.post("/api/lives/{life_id}/custom-choice/commit/stream")
async def commit_custom_choice_stream(life_id: str, body: CustomChoiceCommit, user: dict = Depends(require_user)) -> StreamingResponse:
    return streaming_response(lambda on_chunk: commit_custom_choice_snapshot(life_id, body, user, on_chunk=on_chunk))


@app.get("/api/lives/{life_id}/timeline", response_model=TimelineResponse)
def timeline(life_id: str, user: dict = Depends(require_user)) -> TimelineResponse:
    life = load_life_for_user(life_id, user)
    turns = load_turns(life_id)
    branches = [branch for turn in turns for branch in turn.collapsed_branches]
    return TimelineResponse(life=life, turns=turns, collapsed_branches=branches)


@app.get("/api/lives/{life_id}/report", response_model=LifeReport)
def report(life_id: str, user: dict = Depends(require_user)) -> LifeReport:
    life = load_life_for_user(life_id, user)
    existing = store.get_report(life_id)
    if existing:
        return LifeReport.model_validate(existing)
    if life.is_alive:
        raise HTTPException(status_code=409, detail="Life is still alive")
    result = build_report(life, load_turns(life_id))
    store.save_report(life_id, result.model_dump())
    return result


# ── Room Routes ────────────────────────────────────────────────────────────


@app.post("/api/rooms", response_model=RoomState)
def create_room(body: RoomCreate, user: dict = Depends(require_user)) -> RoomState:
    if bool(user.get("is_guest")):
        raise HTTPException(status_code=403, detail="联机对战需要登录")
    room_id = str(uuid.uuid4())
    invite_token = secrets.token_urlsafe(12)
    created_at = now_iso()
    store.create_room(
        room_id=room_id,
        creator_id=user["id"],
        mode=body.mode.value,
        life_create_data_json=body.life_create.model_dump_json(),
        invite_token=invite_token,
        created_at=created_at,
    )
    room = store.get_room(room_id)
    return _build_room_state(room)


@app.get("/api/rooms/active", response_model=RoomState | None)
def get_active_room(user: dict = Depends(require_user)) -> RoomState | None:
    room = store.get_user_active_room(user["id"])
    return _build_room_state(room) if room else None


@app.get("/api/rooms/{room_id}", response_model=RoomState)
def get_room(room_id: str, user: dict = Depends(require_user)) -> RoomState:
    room = store.get_room(room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    return _build_room_state(room)


@app.post("/api/rooms/join/{invite_token}", response_model=RoomState)
async def join_room(invite_token: str, user: dict = Depends(require_user)) -> RoomState:
    if bool(user.get("is_guest")):
        raise HTTPException(status_code=403, detail="联机对战需要登录")
    room = store.get_room_by_invite(invite_token)
    if not room:
        raise HTTPException(status_code=404, detail="邀请链接无效")
    if room["status"] != "waiting":
        raise HTTPException(status_code=409, detail="对局已开始或已结束")
    members = store.get_room_members(room["id"])
    if len(members) >= 2:
        raise HTTPException(status_code=409, detail="对局已满员")
    if any(m["user_id"] == user["id"] for m in members):
        return _build_room_state(room)
    store.add_room_member(room["id"], user["id"], now_iso())
    updated = store.get_room(room["id"])
    state = _build_room_state(updated)
    await _room_manager.broadcast(room["id"], {"type": "room_update", "payload": state.model_dump()})
    return state


@app.post("/api/rooms/{room_id}/ready", response_model=RoomState)
async def set_room_ready(room_id: str, body: RoomReadyPayload, user: dict = Depends(require_user)) -> RoomState:
    room = store.get_room(room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    if room["status"] != "waiting":
        raise HTTPException(status_code=409, detail="对局已开始")
    members = store.get_room_members(room_id)
    if not any(m["user_id"] == user["id"] for m in members):
        raise HTTPException(status_code=403, detail="Not a member of this room")
    override_json = body.life_create_override.model_dump_json() if body.life_create_override else None
    store.set_room_member_ready(room_id, user["id"], None, body.character_name, override_json)
    members = store.get_room_members(room_id)
    if len(members) == 2 and all(bool(m["is_ready"]) for m in members):
        await _start_room(room, members)
    updated = store.get_room(room_id)
    state = _build_room_state(updated)
    await _room_manager.broadcast(room_id, {"type": "room_update", "payload": state.model_dump()})
    return state


@app.post("/api/rooms/{room_id}/leave", response_model=dict)
async def leave_room(room_id: str, user: dict = Depends(require_user)) -> dict:
    room = store.get_room(room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    if room["status"] != "waiting":
        # Game in progress or finished — close the whole room
        store.set_room_status(room_id, "finished")
    else:
        # Still waiting — remove just this member so the room stays open
        store.remove_room_member(room_id, user["id"])
        remaining = store.get_room_members(room_id)
        if not remaining:
            store.set_room_status(room_id, "finished")
    updated = store.get_room(room_id)
    state = _build_room_state(updated)
    await _room_manager.broadcast(room_id, {"type": "room_update", "payload": state.model_dump()})
    return {"ok": True}


async def _start_room(room: dict, members: list[dict]) -> None:
    room_id = room["id"]
    mode = room["mode"]
    base_life_create: LifeCreate | None = None
    if room.get("life_create_data"):
        try:
            base_life_create = LifeCreate.model_validate_json(room["life_create_data"])
        except Exception:
            pass

    for m in members:
        user_data = store.get_user(m["user_id"])
        if not user_data:
            continue
        character_name = m.get("character_name") or (user_data.get("username") or "玩家")
        if mode == "identical" and base_life_create:
            lc = base_life_create.model_copy(update={"name": character_name})
        elif mode == "same_world" and base_life_create:
            # Each member may have submitted their own character override
            member_override: LifeCreate | None = None
            if m.get("life_create_override_json"):
                try:
                    member_override = LifeCreate.model_validate_json(m["life_create_override_json"])
                except Exception:
                    pass
            if member_override:
                # Keep shared world params (world_style, difficulty, birth_place, birth_year) from base
                lc = member_override.model_copy(update={
                    "name": character_name,
                    "world_style": base_life_create.world_style,
                    "difficulty": base_life_create.difficulty,
                    "birth_place": base_life_create.birth_place,
                    "birth_year": base_life_create.birth_year,
                })
            else:
                lc = base_life_create.model_copy(update={"name": character_name})
        else:
            lc = LifeCreate(
                name=character_name,
                birth_year=2000,
                birth_place="未知",
                gender="unspecified",
                family_structure="original",
                family_economy="ordinary",
                family_relationship="average",
                personality=["普通"],
                talents=["无特别才能"],
                weaknesses=["无特别弱点"],
                world_style="realistic",
                difficulty="normal",
            )

        life = create_life(lc)
        model_tier = "low"
        turn = await generate_turn(
            life, [], model_tier=model_tier, on_chunk=None,
            usage_context={"user_id": m["user_id"], "request_type": "year_generation"},
        )
        store.save_life(life.model_dump(), user_id=m["user_id"])
        store.save_turn(turn.model_dump())
        store.set_room_member_life(room_id, m["user_id"], life.id)

    store.set_room_status(room_id, "in_progress")


@app.websocket("/api/rooms/{room_id}/ws")
async def room_ws(
    room_id: str,
    websocket: WebSocket,
    token: str | None = Query(default=None),
    altlife_session: str | None = Cookie(default=None),
) -> None:
    session_id = token or altlife_session
    user: dict | None = None
    if session_id:
        user = store.get_session_user(session_id, now_iso())
    if not user:
        await websocket.close(code=4001)
        return
    room = store.get_room(room_id)
    if not room:
        await websocket.close(code=4004)
        return
    members = store.get_room_members(room_id)
    if not any(m["user_id"] == user["id"] for m in members):
        await websocket.close(code=4003)
        return

    await _room_manager.connect(room_id, websocket)
    try:
        state = _build_room_state(room)
        await websocket.send_json({"type": "room_update", "payload": state.model_dump()})
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=30)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping"})
            except WebSocketDisconnect:
                break
    finally:
        _room_manager.disconnect(room_id, websocket)
