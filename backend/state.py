from __future__ import annotations

import uuid
from typing import Any, Callable

from . import llm
from .models import AnnualTurn, Choice, CollapsedBranch, Life, LifeCreate, LifeReport, ModelTier


def clamp(value: int, low: int = 0, high: int = 100) -> int:
    return max(low, min(high, value))


def apply_delta(public_state: dict[str, int], hidden_state: dict[str, int], delta: dict[str, int]) -> None:
    for key, value in delta.items():
        if key in public_state:
            public_state[key] = clamp(public_state[key] + value)
        elif key in hidden_state:
            hidden_state[key] = clamp(hidden_state[key] + value)


def initial_states(profile: LifeCreate) -> tuple[dict[str, int], dict[str, int]]:
    public = {
        "health": 76,
        "mental": 62,
        "wealth": 42,
        "education": 8,
        "career": 0,
        "social": 45,
        "family": 50,
        "reputation": 30,
        "creativity": 48,
        "discipline": 44,
        "freedom": 55,
        "regret": 0,
        "risk": 18,
    }
    hidden = {"luck": 50, "loneliness": 35, "ambition": 50, "worldInstability": 36, "deathRisk": 2}

    economy_delta = {
        "poor": {"wealth": -18, "discipline": 5, "risk": 6},
        "ordinary": {"wealth": 0},
        "comfortable": {"wealth": 15, "education": 5, "risk": -2},
        "wealthy": {"wealth": 28, "education": 8, "reputation": 5},
    }[profile.family_economy]
    relationship_delta = {
        "distant": {"family": -18, "loneliness": 12, "mental": -4},
        "average": {"family": 0},
        "warm": {"family": 18, "mental": 8, "loneliness": -8},
        "tense": {"family": -24, "mental": -8, "risk": 4},
    }[profile.family_relationship]
    structure_delta = {
        "original": {},
        "single_father": {"family": -4, "discipline": 3, "loneliness": 4},
        "single_mother": {"family": -3, "social": 2, "loneliness": 3},
        "father_stepmother": {"family": -8, "mental": -2, "risk": 2},
        "mother_stepfather": {"family": -8, "mental": -2, "risk": 2},
        "two_fathers": {"family": 4, "social": -2, "freedom": 3},
        "two_mothers": {"family": 5, "mental": 2, "freedom": 2},
        "orphan": {"family": -22, "mental": -6, "discipline": 7, "loneliness": 14, "risk": 5},
        "guardians": {"family": -6, "social": 3, "loneliness": 5},
    }[profile.family_structure]
    style_delta = {
        "realistic": {},
        "accelerated": {"worldInstability": 8, "education": 4, "risk": 3},
        "turbulent": {"worldInstability": 18, "risk": 8, "mental": -4},
        "gentle": {"worldInstability": -10, "mental": 5, "risk": -3},
    }[profile.world_style]
    difficulty_delta = {
        "easy": {"luck": 12, "deathRisk": -1, "wealth": 6},
        "normal": {},
        "hard": {"luck": -10, "deathRisk": 4, "wealth": -8, "risk": 5},
    }[profile.difficulty]

    for delta in [economy_delta, relationship_delta, structure_delta, style_delta, difficulty_delta]:
        apply_delta(public, hidden, delta)

    for item in profile.talents:
        if item in {"想象力", "艺术", "表达"}:
            public["creativity"] = clamp(public["creativity"] + 8)
        elif item in {"逻辑", "学习"}:
            public["education"] = clamp(public["education"] + 8)
        elif item in {"运动", "耐力"}:
            public["health"] = clamp(public["health"] + 8)
        else:
            public["discipline"] = clamp(public["discipline"] + 4)

    for item in profile.weaknesses:
        if item in {"冲动", "拖延"}:
            public["risk"] = clamp(public["risk"] + 6)
            public["discipline"] = clamp(public["discipline"] - 5)
        elif item in {"孤独", "敏感"}:
            hidden["loneliness"] = clamp(hidden["loneliness"] + 8)
            public["mental"] = clamp(public["mental"] - 4)
        else:
            public["regret"] = clamp(public["regret"] + 2)

    return public, hidden


def create_life(profile: LifeCreate) -> Life:
    public, hidden = initial_states(profile)
    return Life(
        id=str(uuid.uuid4()),
        profile=profile,
        current_year=profile.birth_year,
        age=0,
        is_alive=True,
        public_state=public,
        hidden_state=hidden,
    )


async def generate_turn(
    life: Life,
    history: list[dict[str, Any]],
    model_tier: ModelTier,
    on_chunk: Callable[[str], None] | None = None,
    usage_context: dict[str, str] | None = None,
) -> AnnualTurn:
    generated = await llm.generate_year(life, history, model_tier=model_tier, on_chunk=on_chunk, usage_context=usage_context)
    public = dict(life.public_state)
    hidden = dict(life.hidden_state)
    for news in generated["world_news"]:
        apply_delta(public, hidden, news.get("effect", {}))
    apply_delta(public, hidden, generated["local_change"].get("effect", {}))

    life.public_state = public
    life.hidden_state = hidden

    return AnnualTurn(
        id=str(uuid.uuid4()),
        life_id=life.id,
        year=life.current_year,
        age=life.age,
        public_state=public,
        hidden_state=hidden,
        world_news=generated["world_news"],
        local_change=generated["local_change"],
        personal_event=generated["personal_event"],
        year_journal=generated.get("year_journal"),
        rename_opportunity=llm.detect_rename_opportunity(generated["personal_event"]),
        choices=generated["choices"],
        premonition=death_premonition(life, public, hidden),
    )


def death_premonition(life: Life, public: dict[str, int], hidden: dict[str, int]) -> str | None:
    pressure = death_pressure(life.age, public, hidden)
    if pressure >= 72:
        return "这一年，身体和环境都在发出警告：有些风险已经不再只是统计数字。"
    if public["health"] < 24 and life.age > 45:
        return "体检单上的指标让你第一次认真想象终点。"
    return None


def death_pressure(age: int, public: dict[str, int], hidden: dict[str, int]) -> int:
    age_pressure = max(0, age - 45) + max(0, age - 70) * 2
    health_pressure = max(0, 55 - public.get("health", 50))
    world_pressure = hidden.get("worldInstability", 0) // 4
    base = hidden.get("deathRisk", 0)
    return age_pressure + health_pressure + world_pressure + base


def should_die(life: Life, selected: Choice, public: dict[str, int], hidden: dict[str, int], had_premonition: bool) -> tuple[bool, str | None]:
    dangerous_choice = selected.category == "black_swan" or any(key in selected.estimated_effect for key in ("health", "deathRisk"))
    pressure = death_pressure(life.age, public, hidden) + (selected.risk_level // 6 if dangerous_choice else 0)
    if public["health"] <= 0:
        return True, "长期健康透支后，身体停止为下一年提供余地。"
    if selected.category == "black_swan" and selected.risk_level > 84 and pressure > 82:
        return True, "一次高风险选择遭遇动荡年代，意外和压力共同压垮了余生。"
    if life.age >= 82 and pressure > 92:
        return True, "自然衰老与旧疾在这一年汇合，人生安静地结束。"
    if dangerous_choice and had_premonition and pressure > 86:
        return True, "此前的预兆没有消散，疾病、风险和疲惫最终形成了死亡原因。"
    return False, None


def collapse_unselected(turn: AnnualTurn, selected: Choice) -> list[CollapsedBranch]:
    branches = []
    for choice in turn.choices:
        if choice.id == selected.id:
            continue
        branches.append(
            CollapsedBranch(
                year=turn.year,
                age=turn.age,
                choice=choice,
                brief_report=f"如果当年选择「{choice.title}」，人生可能更偏向{choice.potential_gain}，但也会承担{choice.potential_cost}。这条分支在档案中坍缩为一段未发生的可能。",
            )
        )
    return branches


async def advance_life(life: Life, turn: AnnualTurn, selected: Choice, model_tier: ModelTier, usage_context: dict[str, str] | None = None) -> tuple[Life, AnnualTurn]:
    public = dict(turn.public_state)
    hidden = dict(turn.hidden_state)
    apply_delta(public, hidden, selected.estimated_effect)
    if selected.category == "avoidance":
        hidden["loneliness"] = clamp(hidden["loneliness"] + 3)
    if selected.category == "relationship":
        hidden["loneliness"] = clamp(hidden["loneliness"] - 6)
    if selected.category == "adventure":
        hidden["ambition"] = clamp(hidden["ambition"] + 4)
    risk_increase = public["risk"] // 25 + max(0, 50 - public["health"]) // 20
    recovery = 1 if public["health"] >= 70 and public["risk"] <= 25 else 0
    hidden["deathRisk"] = clamp(hidden["deathRisk"] + risk_increase - recovery)

    died, cause = should_die(life, selected, public, hidden, bool(turn.premonition))
    collapsed = collapse_unselected(turn, selected)
    completed_turn = turn.model_copy(
        update={
            "selected_choice": selected,
            "applied_effect": selected.estimated_effect,
            "collapsed_branches": collapsed,
            "public_state": public,
            "hidden_state": hidden,
        }
    )

    life.public_state = public
    life.hidden_state = hidden
    if died:
        life.is_alive = False
        life.death_year = turn.year
        death_summary = await llm.generate_death_summary(life, completed_turn, selected, cause, model_tier, usage_context=usage_context)
        life.death_cause = death_summary["death_cause"]
        life.epitaph = death_summary["epitaph"]
    else:
        life.current_year += 1
        life.age += 1
    return life, completed_turn


def fallback_epitaph(life: Life) -> str:
    return llm.fallback_death_summary(life, None)["epitaph"]


def build_report(life: Life, turns: list[AnnualTurn]) -> LifeReport:
    collapsed = [branch for turn in turns for branch in turn.collapsed_branches]
    selected_turns = [turn for turn in turns if turn.selected_choice]
    sorted_attrs = sorted(life.public_state.items(), key=lambda item: item[1], reverse=True)
    keywords = [key for key, _ in sorted_attrs[:4]] + life.profile.personality[:2]
    achievements = [
        f"在 {turn.year} 年选择「{turn.selected_choice.title}」，让人生转向{turn.selected_choice.potential_gain}。"
        for turn in selected_turns
        if turn.selected_choice and turn.applied_effect and any(v > 4 for v in turn.applied_effect.values())
    ][:5] or ["完整地走完了一条不可复制的人生路径。"]
    regrets = [
        f"{branch.year} 年未选择「{branch.choice.title}」，留下了一条平行人生的暗线。"
        for branch in collapsed[:5]
    ] or ["遗憾很少被命名，但仍然构成了人生的阴影。"]
    turning_points = [
        f"{turn.year} 年：{turn.personal_event}"
        for turn in selected_turns
        if turn.selected_choice and turn.selected_choice.risk_level >= 50
    ][:6]
    important = [
        f"{turn.year} 年选择「{turn.selected_choice.title}」：{turn.selected_choice.description}"
        for turn in selected_turns[-8:]
        if turn.selected_choice
    ]
    timeline = [
        f"{turn.year} / {turn.age}岁：{turn.personal_event}"
        + (f" 年记：{turn.year_journal}" if turn.year_journal else "")
        + (f" 选择：{turn.selected_choice.title}" if turn.selected_choice else "")
        for turn in turns
    ]
    return LifeReport(
        life_id=life.id,
        birth_year=life.profile.birth_year,
        death_year=life.death_year or life.current_year,
        age_at_death=life.age,
        death_cause=life.death_cause or "人生档案尚未关闭。",
        keywords=keywords,
        achievements=achievements,
        regrets=regrets,
        turning_points=turning_points or timeline[:4],
        most_important_choices=important,
        unchosen_branches=collapsed,
        world_evaluation=f"世界记得一个出生于 {life.profile.birth_place} 的普通人如何在时代新闻与私人选择之间保存自我。",
        epitaph=life.epitaph or fallback_epitaph(life),
        full_timeline=timeline,
    )
