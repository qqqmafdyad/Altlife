from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

ModelTier = Literal["low", "mid", "high", "diffusion", "ultra", "router"]

PublicKey = Literal[
    "health",
    "mental",
    "wealth",
    "education",
    "career",
    "social",
    "family",
    "reputation",
    "creativity",
    "discipline",
    "freedom",
    "regret",
    "risk",
]

HiddenKey = Literal["luck", "loneliness", "ambition", "worldInstability", "deathRisk"]
ChoiceCategory = Literal["stable", "adventure", "avoidance", "relationship", "self", "black_swan"]
NewsCategory = Literal["technology", "economy", "war", "disease", "policy", "culture", "disaster", "education"]

PUBLIC_KEYS: list[str] = [
    "health",
    "mental",
    "wealth",
    "education",
    "career",
    "social",
    "family",
    "reputation",
    "creativity",
    "discipline",
    "freedom",
    "regret",
    "risk",
]
HIDDEN_KEYS: list[str] = ["luck", "loneliness", "ambition", "worldInstability", "deathRisk"]


class LifeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    birth_year: int = Field(ge=1900, le=2050)
    birth_place: str = Field(min_length=1, max_length=80)
    gender: Literal["female", "male", "nonbinary", "fluid", "unspecified"] = "unspecified"
    family_structure: Literal["original", "single_father", "single_mother", "father_stepmother", "mother_stepfather", "two_fathers", "two_mothers", "orphan", "guardians"] = "original"
    family_economy: Literal["poor", "ordinary", "comfortable", "wealthy"]
    family_relationship: Literal["distant", "average", "warm", "tense"]
    personality: list[str] = Field(min_length=1, max_length=4)
    talents: list[str] = Field(min_length=1, max_length=4)
    weaknesses: list[str] = Field(min_length=1, max_length=4)
    world_style: Literal["realistic", "accelerated", "turbulent", "gentle"]
    difficulty: Literal["easy", "normal", "hard"]


class UserRegister(BaseModel):
    username: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_\-一-鿿]+$")
    password: str = Field(min_length=8, max_length=128)
    email: str = Field(min_length=5, max_length=254)
    captcha_id: str = Field(min_length=1, max_length=64)
    captcha_answer: str = Field(min_length=1, max_length=16)


class UserLogin(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class UserProfile(BaseModel):
    id: str
    username: str
    email: str | None = None
    created_at: str
    is_admin: bool = False
    beta_enabled: bool = False
    is_banned: bool = False
    is_active: bool = True
    is_guest: bool = False


class AuthResponse(BaseModel):
    user: UserProfile
    session_token: str | None = None
    activation_required: bool = False


class BindEmailRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    captcha_id: str = Field(min_length=1, max_length=64)
    captcha_answer: str = Field(min_length=1, max_length=16)


class UpdateUsernameRequest(BaseModel):
    username: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_\-一-鿿]+$")


class MeStats(BaseModel):
    lives_count: int = 0
    high_used_today: int = 0
    high_daily_limit: int = 0
    created_at: str
    is_active: bool = True
    email: str | None = None


class CaptchaResponse(BaseModel):
    captcha_id: str
    image: str


class ResendActivation(BaseModel):
    email: str = Field(min_length=5, max_length=254)


class SiteSettingsResponse(BaseModel):
    allowed_email_domains: str = "qq.com,gmail.com"
    activation_required: str = "true"
    email_from: str = "register@altlife.top"
    email_from_name: str = "AltLife"
    site_base_url: str = "https://altlife.top:14719"


class SiteSettingsUpdate(BaseModel):
    allowed_email_domains: str | None = None
    activation_required: str | None = None
    email_from: str | None = None
    email_from_name: str | None = None
    site_base_url: str | None = None


class AdminUser(BaseModel):
    id: str
    username: str
    created_at: str
    is_admin: bool = False
    beta_enabled: bool = False
    is_banned: bool = False
    is_guest: bool = False
    lives_count: int = 0
    high_daily_limit: int
    high_used_today: int


class AdminUserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_\-一-鿿]+$")
    password: str = Field(min_length=8, max_length=128)
    is_admin: bool = False
    beta_enabled: bool = False
    is_banned: bool = False


class AdminUserUpdate(BaseModel):
    username: str | None = Field(default=None, min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_\-一-鿿]+$")
    password: str | None = Field(default=None, min_length=8, max_length=128)
    is_admin: bool | None = None
    beta_enabled: bool | None = None
    is_banned: bool | None = None
    high_daily_limit: int | None = Field(default=None, ge=0, le=10000)
    high_used_today: int | None = Field(default=None, ge=0, le=10000)


class ModelTierRequest(BaseModel):
    tier: ModelTier


class ModelTierStatus(BaseModel):
    selected_tier: ModelTier
    effective_tier: ModelTier
    available_tiers: list[ModelTier]
    beta_enabled: bool = False
    high_daily_limit: int
    high_remaining: int
    high_exhausted: bool


class AdminModelConfig(BaseModel):
    tier: ModelTier
    enabled: bool = True
    has_api_key: bool = False
    base_url: str | None = None
    model: str | None = None
    input_cost_per_million: float = 0
    output_cost_per_million: float = 0
    updated_at: str | None = None


class AdminModelConfigUpdate(BaseModel):
    enabled: bool | None = None
    api_key: str | None = Field(default=None, max_length=4000)
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=160)
    input_cost_per_million: float | None = Field(default=None, ge=0, le=100000)
    output_cost_per_million: float | None = Field(default=None, ge=0, le=100000)


class AdminModelUsageTotals(BaseModel):
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost: float = 0


class AdminModelUsageByModel(AdminModelUsageTotals):
    tier: ModelTier
    model: str


class AdminModelUsageByUser(AdminModelUsageTotals):
    user_id: str
    username: str | None = None


class AdminModelUsageSummary(BaseModel):
    total: AdminModelUsageTotals
    by_model: list[AdminModelUsageByModel]
    by_user: list[AdminModelUsageByUser]


class LifeShareInfo(BaseModel):
    token: str
    share_path: str
    created_at: str
    is_active: bool


class LifeSummary(BaseModel):
    id: str
    name: str
    birth_year: int
    current_year: int
    age: int
    is_alive: bool
    created_at: str


class AdminLifeSummary(BaseModel):
    id: str
    name: str
    user_id: str | None = None
    username: str | None = None
    birth_year: int
    current_year: int
    age: int
    is_alive: bool
    archived_at: str | None = None
    created_at: str


class AdminLifeUpdate(BaseModel):
    current_year: int | None = Field(default=None, ge=1900, le=2200)
    age: int | None = Field(default=None, ge=0, le=200)
    is_alive: bool | None = None
    public_state: dict[str, int] | None = None
    hidden_state: dict[str, int] | None = None
    rename_count: int | None = Field(default=None, ge=0, le=99)
    death_year: int | None = Field(default=None, ge=1900, le=2200)
    death_cause: str | None = Field(default=None, max_length=300)
    epitaph: str | None = Field(default=None, max_length=300)


class NewsItem(BaseModel):
    id: str
    category: NewsCategory
    title: str
    summary: str
    effect: dict[str, int] = Field(default_factory=dict)


class LocalChange(BaseModel):
    title: str
    description: str
    effect: dict[str, int] = Field(default_factory=dict)


class Choice(BaseModel):
    id: str
    category: ChoiceCategory
    title: str
    description: str
    potential_gain: str
    potential_cost: str
    estimated_effect: dict[str, int]
    risk_level: int = Field(ge=0, le=100)
    requires: str | None = None


class CollapsedBranch(BaseModel):
    year: int
    age: int
    choice: Choice
    brief_report: str


class RenameOpportunity(BaseModel):
    reason: str = Field(min_length=1, max_length=180)
    trigger: Literal["bad_name", "identity", "custom"] = "bad_name"


class AnnualTurn(BaseModel):
    id: str
    life_id: str
    year: int
    age: int
    public_state: dict[str, int]
    hidden_state: dict[str, int]
    world_news: list[NewsItem]
    local_change: LocalChange
    personal_event: str
    year_journal: str | None = None
    rename_opportunity: RenameOpportunity | None = None
    choices: list[Choice]
    selected_choice: Choice | None = None
    applied_effect: dict[str, int] = Field(default_factory=dict)
    collapsed_branches: list[CollapsedBranch] = Field(default_factory=list)
    premonition: str | None = None


class Life(BaseModel):
    id: str
    profile: LifeCreate
    current_year: int
    age: int
    is_alive: bool
    public_state: dict[str, int]
    hidden_state: dict[str, int]
    rename_count: int = 0
    death_year: int | None = None
    death_cause: str | None = None
    epitaph: str | None = None


class FutureLetter(BaseModel):
    id: str
    life_id: str
    created_turn_id: str
    created_year: int
    created_age: int
    deliver_year: int
    deliver_age: int
    title: str
    teaser: str
    sealed_body: str
    is_delivered: bool = False
    created_at: str
    delivered_at: str | None = None


class SealedFutureLetterNotice(BaseModel):
    id: str
    created_year: int
    created_age: int
    deliver_year: int
    deliver_age: int
    title: str
    teaser: str


class DeliveredFutureLetter(BaseModel):
    id: str
    created_year: int
    created_age: int
    deliver_year: int
    deliver_age: int
    title: str
    teaser: str
    sealed_body: str
    delivered_at: str | None = None


class LifeSnapshot(BaseModel):
    life: Life
    current_turn: AnnualTurn | None = None
    due_letters: list[DeliveredFutureLetter] = Field(default_factory=list)
    new_letter_notice: SealedFutureLetterNotice | None = None


class PublicAnnualTurn(BaseModel):
    id: str
    year: int
    age: int
    public_state: dict[str, int]
    world_news: list[NewsItem]
    local_change: LocalChange
    personal_event: str
    year_journal: str | None = None
    rename_opportunity: RenameOpportunity | None = None
    choices: list[Choice]
    selected_choice: Choice | None = None
    applied_effect: dict[str, int] = Field(default_factory=dict)
    collapsed_branches: list[CollapsedBranch] = Field(default_factory=list)
    premonition: str | None = None


class PublicLife(BaseModel):
    id: str
    profile: LifeCreate
    current_year: int
    age: int
    is_alive: bool
    public_state: dict[str, int]
    rename_count: int = 0
    death_year: int | None = None
    death_cause: str | None = None
    epitaph: str | None = None


class PublicLifeSnapshot(BaseModel):
    life: PublicLife
    current_turn: PublicAnnualTurn | None = None


class PublicTimelineResponse(BaseModel):
    life: PublicLife
    turns: list[PublicAnnualTurn]
    collapsed_branches: list[CollapsedBranch]


class ChoiceSubmit(BaseModel):
    choice_id: str


class CustomChoiceRequest(BaseModel):
    text: str = Field(min_length=2, max_length=300)


class CustomChoicePreview(BaseModel):
    accepted: bool
    reason: str
    choice: Choice | None = None
    rename_opportunity: RenameOpportunity | None = None


class CustomChoiceCommit(BaseModel):
    choice: Choice


class RenameRequest(BaseModel):
    new_name: str = Field(min_length=1, max_length=32)


class RenameResult(BaseModel):
    approved: bool
    reason: str
    snapshot: LifeSnapshot


class TimelineResponse(BaseModel):
    life: Life
    turns: list[AnnualTurn]
    collapsed_branches: list[CollapsedBranch]


class LifeReport(BaseModel):
    life_id: str
    birth_year: int
    death_year: int
    age_at_death: int
    death_cause: str
    keywords: list[str]
    achievements: list[str]
    regrets: list[str]
    turning_points: list[str]
    most_important_choices: list[str]
    unchosen_branches: list[CollapsedBranch]
    world_evaluation: str
    epitaph: str
    full_timeline: list[str]


# ── Room ──────────────────────────────────────────────────────────────────


class RoomMode(str, Enum):
    identical = "identical"
    same_world = "same_world"


class RoomStatus(str, Enum):
    waiting = "waiting"
    in_progress = "in_progress"
    finished = "finished"


class RoomCreate(BaseModel):
    mode: RoomMode
    life_create: LifeCreate


class RoomReadyPayload(BaseModel):
    character_name: str = Field(min_length=1, max_length=32)
    life_create_override: LifeCreate | None = None


class RoomMemberInfo(BaseModel):
    user_id: str
    username: str
    life_id: str | None = None
    character_name: str | None = None
    is_ready: bool = False
    current_year: int | None = None
    age: int | None = None
    is_alive: bool | None = None
    public_state: dict | None = None


class RoomState(BaseModel):
    id: str
    creator_id: str
    mode: RoomMode
    status: RoomStatus
    invite_token: str
    life_create_data: LifeCreate | None = None
    members: list[RoomMemberInfo]
    created_at: str
