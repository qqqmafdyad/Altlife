from __future__ import annotations

import json
import os
import random
import time
import uuid
from typing import Any, Callable

from . import store
from .model_config import ModelTier, get_model_config, is_quota_model_tier
from .models import Choice, Life, LocalChange, NewsItem, RenameOpportunity

NEWS_POOL = {
    "technology": ["新型自动化工具进入民用市场", "远程协作平台改变了学习和工作", "廉价智能设备开始普及"],
    "economy": ["全球经济进入缓慢复苏期", "就业市场竞争加剧", "本地创业潮带动小型机会"],
    "war": ["边境冲突牵动国际局势", "区域紧张推高了生活成本", "和平谈判释放谨慎乐观信号"],
    "disease": ["季节性传染病让公共卫生承压", "心理健康议题进入公共讨论", "社区医疗资源扩容"],
    "policy": ["教育补贴政策开始试点", "住房与就业政策出现调整", "地方政府推动技能培训"],
    "culture": ["独立创作平台吸引年轻人", "复古文化重新流行", "公共讨论更重视个人选择"],
    "disaster": ["极端天气造成短期供应波动", "城市更新项目提升基础设施", "自然灾害促使社区互助升温"],
    "education": ["在线教育价格下降", "职业教育获得更多认可", "升学压力继续提前化"],
}

CATEGORY_EFFECTS = {
    "technology": {"education": 2, "creativity": 1, "freedom": 1},
    "economy": {"wealth": -1, "career": 1, "risk": 1},
    "war": {"mental": -2, "risk": 2, "worldInstability": 3},
    "disease": {"health": -2, "mental": -1, "deathRisk": 1},
    "policy": {"education": 1, "career": 1, "reputation": 1},
    "culture": {"creativity": 2, "social": 1, "freedom": 1},
    "disaster": {"health": -1, "wealth": -1, "risk": 2},
    "education": {"education": 2, "discipline": 1},
}

CHOICE_TEMPLATES = [
    ("stable", "稳住节奏", "把注意力放在眼前可控的小事上，积累一点可靠的秩序。", "纪律和稳定上升", "自由和新鲜感下降", {"discipline": 5, "mental": 2, "freedom": -2, "regret": -1}, 18),
    ("adventure", "追逐机会", "接受一个不确定但有吸引力的机会，让生活偏离原来的轨道。", "事业、财富或创造力可能提升", "健康和风险承压", {"career": 5, "wealth": 3, "creativity": 2, "risk": 6, "health": -2}, 55),
    ("avoidance", "暂时逃开", "把困难推迟一年，换来喘息，但问题不会凭空消失。", "精神压力短期下降", "遗憾和风险累积", {"mental": 4, "regret": 5, "discipline": -4, "risk": 2}, 38),
    ("relationship", "靠近某个人", "把时间交给一段关系、家庭或朋友，尝试修补一种连接。", "社交和家庭改善", "个人自由被压缩", {"social": 5, "family": 4, "mental": 2, "freedom": -3}, 26),
    ("self", "向内重塑", "学习、创作或训练某种能力，把一年变成自我更新的档案页。", "教育、创造力和纪律提升", "财富增长较慢", {"education": 4, "creativity": 4, "discipline": 3, "wealth": -2}, 24),
    ("black_swan", "押注黑天鹅", "选择一条几乎没人理解的岔路，它可能成为传奇，也可能留下伤口。", "大幅改变人生轨迹", "高风险且代价不可预测", {"freedom": 8, "creativity": 6, "wealth": 4, "risk": 12, "mental": -4}, 78),
]

YEAR_SCHEMA_HINT = {
    "world_news": [
        {
            "id": "N2031-1",
            "category": "technology|economy|war|disease|policy|culture|disaster|education",
            "title": "string",
            "summary": "string",
            "effect": {"education": 1, "risk": -1},
        }
    ],
    "local_change": {"title": "string", "description": "string", "effect": {"career": 1}},
    "personal_event": "string",
    "year_journal": "第一人称中文年记，2-4句，像当年的自己写下这一年发生了什么。",
    "choices": [
        {
            "id": "C1",
            "category": "stable|adventure|avoidance|relationship|self|black_swan",
            "title": "string",
            "description": "string",
            "potential_gain": "string",
            "potential_cost": "string",
            "estimated_effect": {"mental": 2, "risk": 3},
            "risk_level": 35,
            "requires": None,
        }
    ],
}

CUSTOM_SCHEMA_HINT = {
    "accepted": True,
    "reason": "string",
    "choice": {
        "id": "CUSTOM",
        "category": "stable|adventure|avoidance|relationship|self|black_swan",
        "title": "string",
        "description": "string",
        "potential_gain": "string",
        "potential_cost": "string",
        "estimated_effect": {"freedom": 2, "risk": 3},
        "risk_level": 40,
        "requires": "string or null",
    },
}

FUTURE_LETTER_SCHEMA_HINT = {
    "title": "string",
    "teaser": "不透露正文的短提示",
    "sealed_body": "第一人称中文信件正文，写给未来的自己",
}

DEATH_SUMMARY_SCHEMA_HINT = {
    "death_cause": "一到两句中文死亡原因，必须基于最终年份、身体状态、风险和已选择事件",
    "epitaph": "一句短中文墓志铭或人生语录，不超过24个字",
}

RENAME_APPROVAL_SCHEMA_HINT = {
    "approved": True,
    "reason": "父母或监护人批准/拒绝这次改名的一句中文理由",
}

NAME_EVENT_KEYWORDS = ("名字", "姓名", "改名", "外号", "绰号", "起名", "被笑", "嘲笑", "霸凌", "难听", "怪名")


def _seed(life: Life, salt: str) -> random.Random:
    key = f"{life.id}:{life.current_year}:{life.age}:{salt}"
    return random.Random(key)


def fallback_year(life: Life, history: list[dict[str, Any]]) -> dict[str, Any]:
    rng = _seed(life, "year")
    categories = rng.sample(list(NEWS_POOL.keys()), k=rng.randint(1, 3))
    news = []
    for index, category in enumerate(categories, start=1):
        title = rng.choice(NEWS_POOL[category])
        news.append(
            NewsItem(
                id=f"N{life.current_year}-{index}",
                category=category,  # type: ignore[arg-type]
                title=title,
                summary=_news_summary(category, life),
                effect=CATEGORY_EFFECTS[category],
            ).model_dump()
        )

    local_effect = _local_effect(life)
    local_change = {
        "title": _local_title(life),
        "description": _local_description(life),
        "effect": local_effect,
    }

    choices = []
    for index, template in enumerate(CHOICE_TEMPLATES, start=1):
        category, title, description, gain, cost, effect, risk = template
        adjusted = dict(effect)
        if life.age < 12:
            adjusted["education"] = adjusted.get("education", 0) + 2
            adjusted["family"] = adjusted.get("family", 0) + 1
        if life.age > 55:
            adjusted["health"] = adjusted.get("health", 0) - 2
            adjusted["regret"] = adjusted.get("regret", 0) - 1
        choices.append(
            Choice(
                id=f"C{index}",
                category=category,  # type: ignore[arg-type]
                title=title,
                description=description,
                potential_gain=gain,
                potential_cost=cost,
                estimated_effect=adjusted,
                risk_level=min(100, risk + max(0, life.hidden_state.get("worldInstability", 0) - 50) // 3),
            ).model_dump()
        )

    rng.shuffle(choices)
    return {
        "world_news": news,
        "local_change": local_change,
        "personal_event": _personal_event(life, history),
        "year_journal": _year_journal(life, history),
        "choices": choices[: rng.randint(4, 6)],
    }


def _year_journal(life: Life, history: list[dict[str, Any]]) -> str:
    previous = history[-1].get("selected_choice", {}).get("title") if history else None
    if life.age < 7:
        return f"今年我还说不清 {life.profile.birth_place} 对我意味着什么，只记得家里的声音和大人的表情会改变一天的天气。很多事还不是选择，但它们已经在塑造我。"
    if life.age < 18:
        detail = f"，也常想起上一年的“{previous}”" if previous else ""
        return f"这一年我在成绩、朋友和家人的期待之间来回摆动{detail}。我开始意识到，长大不是突然发生的，而是每天都把一点自由和一点害怕塞进口袋里。"
    if life.age < 30:
        return "这一年我更清楚地感觉到，世界不会替我解释我的身份。我一边寻找收入、关系和方向，一边学着承认有些选择真的会留下痕迹。"
    if life.age < 55:
        return "这一年生活变得更像一张责任清单，名字、账单和承诺都压在同一页上。我仍然想保留一点自己的声音，但也知道很多人正在依靠我。"
    return "这一年我开始更认真地听身体和回忆说话。很多旧事不再尖锐，却会在安静的时候回来，提醒我这一生究竟把什么留在了手里。"


def _news_summary(category: str, life: Life) -> str:
    if category in {"economy", "policy", "education"}:
        return f"{life.profile.birth_place} 的家庭开始重新计算机会成本，年轻人的路径变得更依赖选择。"
    if category in {"war", "disease", "disaster"}:
        return "不确定感渗入日常生活，人们更谨慎地安排健康、迁移和储蓄。"
    return "新的公共话题改变了人们对成功、自由和关系的想象。"


def _local_title(life: Life) -> str:
    if life.age < 7:
        return "家庭气候塑形"
    if life.age < 18:
        return "学校与同辈压力增加"
    if life.age < 30:
        return "城市机会与身份焦虑并存"
    if life.age < 55:
        return "责任网络逐渐变重"
    return "身体提醒生活开始收束"


def _local_description(life: Life) -> str:
    return f"在 {life.profile.birth_place}，今年的环境让你的选择更像一份被盖章的档案：留下痕迹，也关闭别的可能。"


def _local_effect(life: Life) -> dict[str, int]:
    if life.age < 18:
        return {"education": 2, "family": 1, "freedom": -1}
    if life.age < 35:
        return {"career": 1, "social": 1, "mental": -1}
    if life.age < 60:
        return {"family": 1, "discipline": 1, "freedom": -1}
    return {"health": -2, "regret": -1, "mental": 1}


def _personal_event(life: Life, history: list[dict[str, Any]]) -> str:
    if life.age == 0:
        return f"你出生在 {life.profile.birth_place}，家庭的经济状况与亲密程度成为人生最早的底色。"
    if life.age < 7:
        return "你开始从大人的语气里学习世界的边界，也第一次意识到被偏爱或被忽视的差别。"
    if life.age < 18:
        return "成绩、朋友和家庭期待同时挤进你的日程，一些微小选择开始改变自我叙事。"
    if life.age < 30:
        return "你在身份、收入和亲密关系之间摇摆，开始为自己的选择承担真实后果。"
    if life.age < 50:
        return "生活把更多人放进你的责任清单，也把一些年轻时的岔路悄悄合上。"
    if life.age < 70:
        return "你开始衡量哪些东西值得继续追，哪些东西只能作为遗憾被保存。"
    return "时间变得更安静，身体、记忆和关系成为每一年最重要的新闻。"


def _openai_client(tier: ModelTier):
    import httpx
    from openai import AsyncOpenAI

    config = get_model_config(tier)
    proxy_url = os.getenv("ALTLIFE_PROXY_URL")
    return AsyncOpenAI(
        api_key=config.api_key,
        base_url=config.base_url,
        http_client=httpx.AsyncClient(trust_env=False, proxy=proxy_url),
    )


def _parse_json_object(text: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _usage_tokens(usage: Any) -> tuple[int, int, int] | None:
    if not usage:
        return None
    if isinstance(usage, dict):
        input_tokens = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        output_tokens = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
        total_tokens = int(usage.get("total_tokens") or input_tokens + output_tokens)
    else:
        input_tokens = int(getattr(usage, "prompt_tokens", None) or getattr(usage, "input_tokens", None) or 0)
        output_tokens = int(getattr(usage, "completion_tokens", None) or getattr(usage, "output_tokens", None) or 0)
        total_tokens = int(getattr(usage, "total_tokens", None) or input_tokens + output_tokens)
    if total_tokens <= 0:
        return None
    return input_tokens, output_tokens, total_tokens


def _record_usage(tier: ModelTier, model: str, usage_context: dict[str, str] | None, usage: Any,
                  duration_ms: int | None = None, ttfb_ms: int | None = None) -> None:
    tokens = _usage_tokens(usage)
    if not usage_context or tokens is None:
        return
    input_tokens, output_tokens, total_tokens = tokens
    store.record_model_usage_event(
        {
            "id": str(uuid.uuid4()),
            "user_id": usage_context["user_id"],
            "tier": tier,
            "model": model,
            "request_type": usage_context.get("request_type") or "unknown",
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
            "life_id": usage_context.get("life_id"),
            "duration_ms": duration_ms,
            "ttfb_ms": ttfb_ms,
        }
    )


async def _create_stream(client: Any, request_options: dict[str, Any], include_usage: bool) -> Any:
    options = dict(request_options)
    if include_usage:
        options["stream_options"] = {"include_usage": True}
    return await client.chat.completions.create(**options)


async def _stream_chat_json(
    tier: ModelTier,
    messages: list[dict[str, str]],
    max_tokens: int,
    on_chunk: Callable[[str], None] | None = None,
    usage_context: dict[str, str] | None = None,
) -> dict[str, Any]:
    config = get_model_config(tier)
    request_options: dict[str, Any] = {
        "model": config.model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.8,
        "stream": True,
        "response_format": {"type": "json_object"},
    }
    async with _openai_client(tier) as client:
        try:
            stream = await _create_stream(client, request_options, include_usage=True)
        except Exception:
            stream = await _create_stream(client, request_options, include_usage=False)
        chunks: list[str] = []
        usage: Any = None
        t_start = time.monotonic()
        t_first: float | None = None
        async for event in stream:
            event_usage = getattr(event, "usage", None)
            if event_usage:
                usage = event_usage
            if not event.choices:
                continue
            delta = event.choices[0].delta.content
            if not delta:
                continue
            if t_first is None:
                t_first = time.monotonic()
            chunks.append(delta)
            if on_chunk:
                on_chunk(delta)
    t_end = time.monotonic()
    duration_ms = int((t_end - t_start) * 1000)
    ttfb_ms = int((t_first - t_start) * 1000) if t_first is not None else None
    _record_usage(tier, config.model, usage_context, usage, duration_ms=duration_ms, ttfb_ms=ttfb_ms)
    raw = "".join(chunks)
    if not raw.strip():
        raise ValueError("LLM returned empty response")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"LLM returned invalid JSON: {raw[:200]}") from exc


def retry_tiers(model_tier: ModelTier) -> list[ModelTier]:
    if is_quota_model_tier(model_tier):
        return ["mid", "mid", "mid"]
    return [model_tier, model_tier, model_tier]


async def _chat_json_with_retries(
    model_tier: ModelTier,
    messages: list[dict[str, str]],
    max_tokens: int,
    on_chunk: Callable[[str], None] | None = None,
    usage_context: dict[str, str] | None = None,
) -> dict[str, Any]:
    last_error: Exception | None = None
    for tier in retry_tiers(model_tier):
        if not get_model_config(tier).configured:
            continue
        try:
            return await _stream_chat_json(tier, messages, max_tokens, on_chunk=on_chunk, usage_context=usage_context)
        except Exception as exc:
            last_error = exc
    if last_error:
        raise last_error
    raise RuntimeError("No configured model tier available")


def _custom_choice_messages(life: Life, text: str) -> list[dict[str, str]]:
    payload = {
        "life": life.model_dump(),
        "custom_choice_text": text,
        "required_schema": CUSTOM_SCHEMA_HINT,
        "rules": [
            "Reject choices that do not match age, resources, health, family situation, or social environment.",
            "If accepted, return a normalized choice with id CUSTOM.",
            "Use small estimated_effect values and a realistic risk_level.",
            "Use Chinese text.",
        ],
    }
    return [
        {"role": "system", "content": _system_prompt()},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def _normalize_year(data: dict[str, Any]) -> dict[str, Any]:
    news = [NewsItem.model_validate(item).model_dump() for item in data["world_news"]]
    local_change = LocalChange.model_validate(data["local_change"]).model_dump()
    choices = [Choice.model_validate(item).model_dump() for item in data["choices"]]
    if not 1 <= len(news) <= 3 or not 4 <= len(choices) <= 6:
        raise ValueError("LLM output count is outside the expected range")
    return {
        "world_news": news,
        "local_change": local_change,
        "personal_event": str(data["personal_event"]),
        "year_journal": str(data.get("year_journal") or "").strip() or None,
        "choices": choices,
    }


def _system_prompt() -> str:
    return """
你是 AltLife / 平行人生模拟器的叙事引擎。只输出合法 JSON，不要 Markdown。
应用程序掌握数值状态、死亡判定、年份推进和最终报告；你只负责叙事、新闻和选择候选。
所有数值 effect 必须小而具体，通常在 -8 到 +8 之间；risk_level 是 0 到 100。
选择必须有真实代价，不允许全是正收益。不要让角色无预兆随机死亡。
""".strip()


def detect_rename_opportunity(text: str, trigger: str = "bad_name") -> RenameOpportunity | None:
    if any(keyword in text for keyword in NAME_EVENT_KEYWORDS):
        return RenameOpportunity(reason="这一年的事件让名字成为压力来源，你可以尝试申请改名。", trigger=trigger)  # type: ignore[arg-type]
    return None


async def approve_rename(life: Life, new_name: str, opportunity: RenameOpportunity, model_tier: ModelTier, usage_context: dict[str, str] | None = None) -> dict[str, Any]:
    if life.age >= 18:
        return {"approved": True, "reason": "你已经成年，可以自己决定如何命名自己。"}
    if get_model_config(model_tier).configured:
        try:
            payload = {
                "life": life.model_dump(),
                "new_name": new_name,
                "rename_opportunity": opportunity.model_dump(),
                "required_schema": RENAME_APPROVAL_SCHEMA_HINT,
                "rules": [
                    "Decide as the character's parents or guardians before age 18.",
                    "Approve if the new name is plausible, respectful, and helps reduce harm from the name-related event.",
                    "Reject names that are insulting, impossible in the family context, overly impulsive, or unsafe for a minor.",
                    "Use Chinese text.",
                ],
            }
            result = await _chat_json_with_retries(
                model_tier,
                [
                    {"role": "system", "content": _system_prompt()},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                max_tokens=500,
                usage_context=usage_context,
            )
            return {
                "approved": bool(result.get("approved")),
                "reason": str(result.get("reason") or "家人暂时无法接受这个改名方案。")[:160],
            }
        except Exception:
            pass
    if any(word in new_name for word in ["死", "恨", "仇", "坏", "滚"]):
        return {"approved": False, "reason": "家人觉得这个名字带着太强的伤害意味，暂时没有同意。"}
    return {"approved": True, "reason": "家人看见这次名字带来的压力，同意给你一个重新命名自己的机会。"}


async def generate_year(
    life: Life,
    history: list[dict[str, Any]],
    model_tier: ModelTier,
    on_chunk: Callable[[str], None] | None = None,
    usage_context: dict[str, str] | None = None,
) -> dict[str, Any]:
    if not get_model_config(model_tier).configured:
        if on_chunk:
            on_chunk("使用本地生成器创建年度档案...")
        return fallback_year(life, history)
    try:
        rules = [
            "Generate 1-3 world_news items.",
            "Generate one local_change, one personal_event, and one year_journal.",
            "year_journal must be first-person Chinese, 2-4 sentences, summarizing what happened this year without mentioning stat changes.",
            "Generate 4-6 choices covering stable, adventure, avoidance, relationship, self, black_swan where appropriate.",
            "Choice ids must be C1, C2, C3...",
            "Use Chinese narrative text.",
        ]
        payload = {
            "life": life.model_dump(),
            "recent_history": history[-5:],
            "required_schema": YEAR_SCHEMA_HINT,
            "rules": rules,
        }
        result = await _chat_json_with_retries(
            model_tier,
            [
                {"role": "system", "content": _system_prompt()},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            max_tokens=2600,
            on_chunk=on_chunk,
            usage_context=usage_context,
        )
        return _normalize_year(result)
    except Exception:
        return fallback_year(life, history)


async def generate_future_letter(life: Life, turn: Any, deliver_age: int, model_tier: ModelTier, usage_context: dict[str, str] | None = None) -> dict[str, Any]:
    deliver_year = life.profile.birth_year + deliver_age
    if get_model_config(model_tier).configured:
        try:
            payload = {
                "life": life.model_dump(),
                "created_turn": turn.model_dump(),
                "deliver_age": deliver_age,
                "deliver_year": deliver_year,
                "required_schema": FUTURE_LETTER_SCHEMA_HINT,
                "rules": [
                    "Write from the current self to the future self in first-person Chinese.",
                    "Ground the letter in this year's personal_event, year_journal, selected_choice, and emotional state.",
                    "Do not reveal future events; this is a sealed letter, not prophecy.",
                    "teaser must be safe to show before delivery and must not spoil sealed_body.",
                ],
            }
            result = await _chat_json_with_retries(
                model_tier,
                [
                    {"role": "system", "content": _system_prompt()},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                max_tokens=1100,
                usage_context=usage_context,
            )
            return _normalize_future_letter(result, deliver_age, deliver_year)
        except Exception:
            pass
    return fallback_future_letter(life, turn, deliver_age, deliver_year)


async def generate_death_summary(life: Life, turn: Any, selected: Choice, fallback_cause: str | None, model_tier: ModelTier, usage_context: dict[str, str] | None = None) -> dict[str, str]:
    if get_model_config(model_tier).configured:
        try:
            payload = {
                "life": life.model_dump(),
                "final_turn": turn.model_dump(),
                "selected_choice": selected.model_dump(),
                "fallback_cause": fallback_cause,
                "required_schema": DEATH_SUMMARY_SCHEMA_HINT,
                "rules": [
                    "Generate only the textual death summary, not the death decision.",
                    "death_cause must be plausible from health, risk, age, premonition, personal_event, and selected_choice.",
                    "Do not claim death from poverty, career failure, loneliness, reputation, education, or money alone.",
                    "epitaph must be poetic, concise, and specific to this life; avoid generic stat labels.",
                    "Use Chinese text.",
                ],
            }
            result = await _chat_json_with_retries(
                model_tier,
                [
                    {"role": "system", "content": _system_prompt()},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                max_tokens=800,
                usage_context=usage_context,
            )
            return _normalize_death_summary(result, life, fallback_cause)
        except Exception:
            pass
    return fallback_death_summary(life, fallback_cause)


def fallback_future_letter(life: Life, turn: Any, deliver_age: int, deliver_year: int) -> dict[str, Any]:
    selected = f"，也记得自己选择了“{turn.selected_choice.title}”" if getattr(turn, "selected_choice", None) else ""
    body = (
        f"写给 {deliver_age} 岁的我：\n\n"
        f"今年我 {turn.age} 岁，{turn.personal_event}{selected}。"
        f"我还不知道你会变成什么样，只希望你看到这封信时，还能认出此刻的我。"
        f"如果这些年让你很累，请别急着否定我当年的笨拙；那也是我能拿出来的勇气。"
    )
    return {
        "title": f"写给 {deliver_age} 岁的我",
        "teaser": "一封来自旧年份的密封信，里面保存着当时还说不出口的话。",
        "sealed_body": body,
        "deliver_age": deliver_age,
        "deliver_year": deliver_year,
    }


def _normalize_future_letter(data: dict[str, Any], deliver_age: int, deliver_year: int) -> dict[str, Any]:
    title = str(data.get("title") or f"写给 {deliver_age} 岁的我").strip()[:80]
    teaser = str(data.get("teaser") or "一封密封的未来信。很短，却不能提前拆开。").strip()[:160]
    sealed_body = str(data.get("sealed_body") or "").strip()
    if not sealed_body:
        raise ValueError("Future letter body is empty")
    return {
        "title": title,
        "teaser": teaser,
        "sealed_body": sealed_body,
        "deliver_age": deliver_age,
        "deliver_year": deliver_year,
    }


def fallback_death_summary(life: Life, fallback_cause: str | None) -> dict[str, str]:
    non_risk_keys = [key for key in life.public_state if key != "risk"]
    strongest = max(non_risk_keys, key=lambda key: life.public_state.get(key, 0)) if non_risk_keys else "health"
    labels = {
        "health": "曾认真活在身体里",
        "mental": "在风暴中保留了内心的房间",
        "wealth": "把匮乏与富足都写进账本",
        "education": "终身向世界提问",
        "career": "把时代的机会刻进履历",
        "social": "在他人心里留下回声",
        "family": "一生都绕着亲情的光影行走",
        "reputation": "名字曾被世界轻声提起",
        "creativity": "把未说出口的世界变成作品",
        "discipline": "用秩序抵抗无常",
        "freedom": "不断寻找属于自己的出口",
        "regret": "带着遗憾，也带着真实",
    }
    return {
        "death_cause": fallback_cause or "身体、风险与时间在这一年同时抵达了终点。",
        "epitaph": labels.get(strongest, "来过、选择过、也失去过"),
    }


def _normalize_death_summary(data: dict[str, Any], life: Life, fallback_cause: str | None) -> dict[str, str]:
    fallback = fallback_death_summary(life, fallback_cause)
    death_cause = str(data.get("death_cause") or fallback["death_cause"]).strip()
    epitaph = str(data.get("epitaph") or fallback["epitaph"]).strip()
    if not death_cause:
        death_cause = fallback["death_cause"]
    if not epitaph:
        epitaph = fallback["epitaph"]
    return {
        "death_cause": death_cause[:220],
        "epitaph": epitaph[:48],
    }


async def parse_custom_choice(life: Life, text: str, model_tier: ModelTier, usage_context: dict[str, str] | None = None) -> dict[str, Any]:
    if get_model_config(model_tier).configured:
        try:
            result = await _chat_json_with_retries(model_tier, _custom_choice_messages(life, text), max_tokens=1200, usage_context=usage_context)
            if not result.get("accepted"):
                return {"accepted": False, "reason": result.get("reason", "这个选择暂时不可执行。"), "choice": None, "rename_opportunity": detect_rename_opportunity(text, "custom")}
            choice = Choice.model_validate(result["choice"])
            return {"accepted": True, "reason": result.get("reason", "这个选择与当前阶段基本相容。"), "choice": choice.model_dump(), "rename_opportunity": detect_rename_opportunity(text, "custom")}
        except Exception:
            pass

    lowered = text.lower()
    if life.age < 12 and any(word in lowered for word in ["创业", "结婚", "买房", "工作"]):
        return {"accepted": False, "reason": "这个选择不符合当前年龄能掌握的资源。", "choice": None, "rename_opportunity": detect_rename_opportunity(text, "custom")}
    risk = 45
    effect = {"freedom": 3, "creativity": 2, "risk": 3, "mental": -1}
    category = "self"
    if any(word in text for word in ["辞职", "远方", "创业", "冒险"]):
        category = "adventure"
        risk = 66
        effect.update({"career": 4, "wealth": -3, "risk": 8})
    elif any(word in text for word in ["朋友", "家人", "恋人", "关系"]):
        category = "relationship"
        risk = 28
        effect.update({"social": 5, "family": 3, "freedom": -2})
    choice = Choice(
        id="CUSTOM",
        category=category,  # type: ignore[arg-type]
        title=text[:18],
        description=f"你决定：{text}",
        potential_gain="这条路更贴近你的主观意愿，可能打开非标准分支。",
        potential_cost="缺少外部验证，代价会更依赖当前资源和时代环境。",
        estimated_effect=effect,
        risk_level=risk,
        requires="由自定义选择解析生成",
    )
    return {"accepted": True, "reason": "这个选择与当前阶段基本相容。", "choice": choice.model_dump(), "rename_opportunity": detect_rename_opportunity(text, "custom")}
