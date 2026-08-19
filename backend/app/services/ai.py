from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
import uuid
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import cache
from app.core.config import settings
from app.core.errors import NotConfiguredError, UpstreamError
from app.core.log import get_logger
from app.db.session import session_scope
from app.models.enums import AiKind, Platform
from app.models.operations import AiGeneration
from app.platforms.capabilities import manifest_for
from app.services.quota import billing_period

logger = get_logger("ai")

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"
OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
_PROVIDER_ORDER = {
    "gemini": ("gemini", "openrouter"),
    "openrouter": ("openrouter", "gemini"),
}

_EMOJI_RANGES = (
    (0x1F300, 0x1FAFF),
    (0x1F000, 0x1F0FF),
    (0x2600, 0x27BF),
    (0x2B00, 0x2BFF),
    (0xFE00, 0xFE0F),
    (0x1F1E6, 0x1F1FF),
    (0x2190, 0x21FF),
    (0x2300, 0x23FF),
)

_ZERO_WIDTH = "‍​️"

INTENTS = (
    "question_price",
    "question_shipping",
    "question_availability",
    "question_general",
    "complaint",
    "praise",
    "purchase_intent",
    "spam",
    "collaboration",
    "other",
)


def strip_emoji(text: str) -> str:
    cleaned = []
    for character in text:
        code = ord(character)
        if character in _ZERO_WIDTH:
            continue
        if any(low <= code <= high for low, high in _EMOJI_RANGES):
            continue
        if unicodedata.category(character) == "So":
            continue
        cleaned.append(character)
    collapsed = "".join(cleaned)
    collapsed = re.sub(r"[ \t]{2,}", " ", collapsed)
    collapsed = re.sub(r" +\n", "\n", collapsed)
    collapsed = re.sub(r"\n{3,}", "\n\n", collapsed)
    return collapsed.strip()


def enabled() -> bool:
    return settings.ai_enabled


def _prompt_hash(kind: AiKind, payload: dict[str, Any]) -> str:
    canonical = json.dumps({"kind": kind.value, **payload}, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _budget_remaining(session: AsyncSession, workspace_id: uuid.UUID) -> int:
    used = await session.scalar(
        select(
            func.coalesce(
                func.sum(AiGeneration.input_tokens + AiGeneration.output_tokens), 0
            )
        ).where(
            AiGeneration.workspace_id == workspace_id,
            AiGeneration.billing_period == billing_period(),
            AiGeneration.was_cached.is_(False),
        )
    )
    return max(0, settings.ai_monthly_token_budget - int(used or 0))


async def _call_gemini(prompt: str, *, json_mode: bool = False) -> tuple[str, dict[str, int]]:
    if not settings.gemini_api_key:
        raise NotConfiguredError(
            "Gemini is not configured. Add GEMINI_API_KEY to .env and set AI_PROVIDER=gemini."
        )

    body: dict[str, Any] = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.7,
            "maxOutputTokens": settings.ai_max_output_tokens,
        },
    }
    if settings.ai_thinking_budget >= 0:
        body["generationConfig"]["thinkingConfig"] = {
            "thinkingBudget": settings.ai_thinking_budget
        }
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"

    url = f"{GEMINI_ENDPOINT}/{settings.gemini_model}:generateContent"
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                url, params={"key": settings.gemini_api_key}, json=body
            )
    except httpx.HTTPError as exc:
        raise UpstreamError(f"Could not reach the AI provider: {exc}") from exc

    if response.status_code >= 400:
        raise UpstreamError(
            f"AI provider returned HTTP {response.status_code}",
            details={"body": response.text[:500]},
        )

    payload = response.json()
    candidates = payload.get("candidates") or []
    if not candidates:
        raise UpstreamError("AI provider returned no candidates")

    candidate = candidates[0]
    finish = candidate.get("finishReason", "")
    text = "".join(
        part.get("text", "")
        for part in candidate.get("content", {}).get("parts", [])
        if not part.get("thought")
    )
    usage = payload.get("usageMetadata") or {}

    if finish == "MAX_TOKENS" and not text.strip():
        thoughts = int(usage.get("thoughtsTokenCount", 0))
        raise UpstreamError(
            "The AI reply was cut off before it produced any answer. "
            f"{thoughts} of the {settings.ai_max_output_tokens} output tokens went to internal "
            "reasoning. Raise AI_MAX_OUTPUT_TOKENS.",
            code="ai_response_truncated",
            details={"finish_reason": finish, "thinking_tokens": thoughts},
        )
    if finish in {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT"}:
        raise UpstreamError(
            f"The AI provider refused the request ({finish.lower()})",
            code="ai_refused",
            details={"finish_reason": finish},
        )
    if not text.strip():
        raise UpstreamError(
            "The AI provider returned an empty response",
            code="ai_empty_response",
            details={"finish_reason": finish},
        )
    return text, {
        "input_tokens": int(usage.get("promptTokenCount", 0)),
        "output_tokens": int(usage.get("candidatesTokenCount", 0)),
    }


def _strip_reasoning(text: str) -> str:
    without = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    without = re.sub(r"^\s*<think>.*", "", without, flags=re.DOTALL | re.IGNORECASE)
    return without.strip()


async def _call_openrouter(
    prompt: str, *, json_mode: bool = False
) -> tuple[str, dict[str, int]]:
    if not settings.openrouter_key:
        raise NotConfiguredError(
            "OpenRouter is not configured. Add OPENROUTER_KEY to .env and set "
            "AI_PROVIDER=openrouter."
        )

    body: dict[str, Any] = {
        "model": settings.openrouter_model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7,
        "max_tokens": settings.ai_max_output_tokens,
        "reasoning": {"enabled": False},
    }

    try:
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                OPENROUTER_ENDPOINT,
                headers={"Authorization": f"Bearer {settings.openrouter_key}"},
                json=body,
            )
    except httpx.HTTPError as exc:
        raise UpstreamError(f"Could not reach the AI provider: {exc}") from exc

    if response.status_code >= 400:
        raise UpstreamError(
            f"AI provider returned HTTP {response.status_code}",
            details={"body": response.text[:500]},
        )

    payload = response.json()
    if payload.get("error"):
        raise UpstreamError(
            "The AI provider rejected the request",
            code="ai_refused",
            details={"body": str(payload["error"])[:300]},
        )

    choices = payload.get("choices") or []
    if not choices:
        raise UpstreamError("AI provider returned no candidates")

    message = choices[0].get("message") or {}
    text = _strip_reasoning(message.get("content") or "")
    usage = payload.get("usage") or {}

    if not text:
        raise UpstreamError(
            "The AI provider returned an empty response",
            code="ai_empty_response",
            details={"finish_reason": choices[0].get("finish_reason", "")},
        )
    return text, {
        "input_tokens": int(usage.get("prompt_tokens", 0)),
        "output_tokens": int(usage.get("completion_tokens", 0)),
    }


async def _call_model(
    prompt: str, *, json_mode: bool = False
) -> tuple[str, dict[str, int], str, str]:
    order = _PROVIDER_ORDER.get(settings.ai_provider.lower(), ("gemini", "openrouter"))
    last_error: Exception | None = None

    for provider in order:
        if provider == "gemini" and not settings.gemini_api_key:
            continue
        if provider == "openrouter" and not settings.openrouter_key:
            continue
        try:
            if provider == "gemini":
                text, usage = await _call_gemini(prompt, json_mode=json_mode)
                return text, usage, "gemini", settings.gemini_model
            text, usage = await _call_openrouter(prompt, json_mode=json_mode)
            return text, usage, "openrouter", settings.openrouter_model
        except (UpstreamError, NotConfiguredError) as exc:
            last_error = exc
            logger.warning(
                "ai_provider_failed", provider=provider, error=str(exc)[:200]
            )

    if last_error is not None:
        raise last_error
    raise NotConfiguredError(
        "No AI provider is configured. Add GEMINI_API_KEY or OPENROUTER_KEY to .env."
    )


async def _generate(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    kind: AiKind,
    prompt: str,
    cache_payload: dict[str, Any],
    json_mode: bool = False,
) -> dict[str, Any]:
    if not enabled():
        raise NotConfiguredError(
            "AI features are turned off. Set AI_PROVIDER=gemini with GEMINI_API_KEY, "
            "or AI_PROVIDER=openrouter with OPENROUTER_KEY."
        )

    digest = _prompt_hash(kind, cache_payload)
    cache_key = f"ai:{workspace_id}:{digest}"

    cached = await cache.get_json(cache_key)
    if cached is not None:
        await _record(
            workspace_id=workspace_id,
            user_id=user_id,
            kind=kind,
            digest=digest,
            output=cached,
            was_cached=True,
        )
        return cached

    remaining = await _budget_remaining(session, workspace_id)
    if remaining <= 0:
        raise UpstreamError(
            "The monthly AI token budget for this workspace is used up",
            code="ai_budget_exhausted",
        )

    started = time.perf_counter()
    raw, usage, used_provider, used_model = await _call_model(prompt, json_mode=json_mode)
    latency = int((time.perf_counter() - started) * 1000)

    if json_mode:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if match is None:
                raise UpstreamError(
                    "The AI returned something that is not valid JSON",
                    code="ai_invalid_json",
                    details={"preview": raw[:200]},
                ) from None
            try:
                parsed = json.loads(match.group(0))
            except json.JSONDecodeError as exc:
                raise UpstreamError(
                    "The AI returned truncated JSON",
                    code="ai_invalid_json",
                    details={"preview": raw[:200]},
                ) from exc
        output = _scrub(parsed)
    else:
        output = {"text": strip_emoji(raw)}

    await _record(
        workspace_id=workspace_id,
        user_id=user_id,
        kind=kind,
        digest=digest,
        output=output,
        was_cached=False,
        input_tokens=usage["input_tokens"],
        output_tokens=usage["output_tokens"],
        latency_ms=latency,
        provider=used_provider,
        model=used_model,
    )
    if output and any(value not in (None, "", [], {}) for value in output.values()):
        await cache.set_json(cache_key, output, settings.ai_cache_ttl_seconds)
    else:
        logger.warning("ai_empty_output_not_cached", kind=kind.value)
    return output


async def _record(
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    kind: AiKind,
    digest: str,
    output: dict[str, Any],
    was_cached: bool,
    input_tokens: int = 0,
    output_tokens: int = 0,
    latency_ms: int | None = None,
    provider: str | None = None,
    model: str | None = None,
) -> None:
    try:
        async with session_scope() as ledger:
            ledger.add(
                AiGeneration(
                    workspace_id=workspace_id,
                    user_id=user_id,
                    kind=kind,
                    provider=provider or settings.ai_provider,
                    model=model or settings.ai_model,
                    prompt_hash=digest,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    latency_ms=latency_ms,
                    was_cached=was_cached,
                    billing_period=billing_period(),
                    output=output,
                )
            )
    except Exception as exc:
        logger.warning("ai_ledger_write_failed", kind=kind.value, error=str(exc)[:200])


def _scrub(value: Any) -> Any:
    if isinstance(value, str):
        return strip_emoji(value)
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    if isinstance(value, dict):
        return {key: _scrub(item) for key, item in value.items()}
    return value


def _voice_clause(brand_voice: str | None) -> str:
    base = (
        "Write in plain, specific language. Never use emoji, emoticons or decorative symbols. "
        "Do not use exclamation marks. Do not open with a greeting like Hey there."
    )
    return f"{base} Brand voice: {brand_voice}" if brand_voice else base


async def generate_caption(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    brief: str,
    platforms: list[Platform],
    brand_voice: str | None = None,
    tone: str = "professional",
) -> dict[str, str]:
    limits = {
        platform.value: {
            "max_chars": manifest_for(platform).text.max_chars,
            "hashtag_limit": manifest_for(platform).text.hashtag_limit,
            "links_clickable": manifest_for(platform).text.links_clickable,
        }
        for platform in platforms
    }

    prompt = (
        f"You are writing social media copy for a brand.\n"
        f"{_voice_clause(brand_voice)}\n"
        f"Tone: {tone}.\n\n"
        f"Campaign brief: {brief}\n\n"
        f"Write one caption per platform, respecting these limits exactly:\n"
        f"{json.dumps(limits, indent=2)}\n\n"
        f"Where links are not clickable, do not include a bare URL, refer to the profile link "
        f"instead. Respect the hashtag limit, and use zero hashtags where the limit is zero.\n"
        f'Return JSON shaped as {{"platform_name": "caption text"}} and nothing else.'
    )

    output = await _generate(
        session,
        workspace_id=workspace_id,
        user_id=user_id,
        kind=AiKind.CAPTION,
        prompt=prompt,
        cache_payload={
            "brief": brief,
            "platforms": sorted(p.value for p in platforms),
            "tone": tone,
            "voice": brand_voice,
        },
        json_mode=True,
    )
    return {key: str(value) for key, value in output.items() if isinstance(value, str)}


async def rewrite(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    text: str,
    instruction: str,
    platform: Platform | None = None,
    brand_voice: str | None = None,
) -> str:
    limit = manifest_for(platform).text.max_chars if platform else 0
    constraint = f" Keep it under {limit} characters." if limit else ""

    prompt = (
        f"{_voice_clause(brand_voice)}\n\n"
        f"Rewrite the text below. Instruction: {instruction}.{constraint}\n"
        f"Return only the rewritten text, no preamble and no quotes.\n\n"
        f"Text:\n{text}"
    )
    output = await _generate(
        session,
        workspace_id=workspace_id,
        user_id=user_id,
        kind=AiKind.REWRITE,
        prompt=prompt,
        cache_payload={
            "text": text,
            "instruction": instruction,
            "platform": platform.value if platform else None,
        },
    )
    return output.get("text", "")


async def generate_hashtags(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    text: str,
    platform: Platform,
) -> list[str]:
    limit = manifest_for(platform).text.hashtag_limit
    if limit == 0:
        return []

    prompt = (
        f"Suggest at most {limit} relevant hashtags for the post below on "
        f"{manifest_for(platform).label}. Prefer specific niche tags over generic ones. "
        f'Return JSON shaped as {{"hashtags": ["tag", "tag"]}} with no leading hash symbols '
        f"and nothing else.\n\nPost:\n{text}"
    )
    output = await _generate(
        session,
        workspace_id=workspace_id,
        user_id=user_id,
        kind=AiKind.HASHTAGS,
        prompt=prompt,
        cache_payload={"text": text, "platform": platform.value},
        json_mode=True,
    )
    tags = output.get("hashtags") or []
    return [f"#{str(tag).lstrip('#')}" for tag in tags][:limit]


async def generate_alt_text(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    description: str,
) -> str:
    prompt = (
        "Write alt text for a social media image, describing what a sighted person would see. "
        "One sentence, under 125 characters, no emoji, no phrases like image of.\n\n"
        f"Context: {description}"
    )
    output = await _generate(
        session,
        workspace_id=workspace_id,
        user_id=user_id,
        kind=AiKind.ALT_TEXT,
        prompt=prompt,
        cache_payload={"description": description},
    )
    return output.get("text", "")[:200]


async def draft_reply(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    incoming: str,
    tone: str = "helpful",
    brand_voice: str | None = None,
    user_id: uuid.UUID | None = None,
) -> str:
    if not enabled():
        return ""

    prompt = (
        f"{_voice_clause(brand_voice)}\n"
        f"Tone: {tone}.\n\n"
        f"Write a short reply to this message from a customer on social media. "
        f"Two sentences at most. If you cannot answer confidently, say a colleague will follow up. "
        f"Return only the reply.\n\nMessage:\n{incoming}"
    )
    try:
        output = await _generate(
            session,
            workspace_id=workspace_id,
            user_id=user_id,
            kind=AiKind.REPLY_DRAFT,
            prompt=prompt,
            cache_payload={"incoming": incoming, "tone": tone},
        )
    except (NotConfiguredError, UpstreamError) as exc:
        logger.warning("ai_reply_unavailable", error=str(exc))
        return ""
    return output.get("text", "")


async def classify_message(
    session: AsyncSession, *, body: str, context: dict[str, Any] | None = None
) -> dict[str, Any]:
    if not enabled():
        return _heuristic_classify(body)

    workspace_id = (context or {}).get("workspace_id")
    if workspace_id is None:
        return _heuristic_classify(body)

    prompt = (
        f"Classify this social media message.\n"
        f"Allowed intents: {', '.join(INTENTS)}.\n"
        f"Allowed sentiments: positive, neutral, negative.\n"
        f'Return JSON shaped as {{"intent": "...", "sentiment": "...", "confidence": 0.0}} '
        f"and nothing else.\n\nMessage:\n{body}"
    )
    try:
        output = await _generate(
            session,
            workspace_id=workspace_id,
            user_id=None,
            kind=AiKind.CLASSIFY,
            prompt=prompt,
            cache_payload={"body": body},
            json_mode=True,
        )
    except (NotConfiguredError, UpstreamError):
        return _heuristic_classify(body)

    intent = output.get("intent")
    return {
        "intent": intent if intent in INTENTS else "other",
        "sentiment": output.get("sentiment", "unknown"),
        "confidence": float(output.get("confidence", 0) or 0),
    }


def _heuristic_classify(body: str) -> dict[str, Any]:
    text = body.lower()
    rules = [
        ("question_price", ("price", "cost", "how much", "pricing")),
        ("question_shipping", ("ship", "delivery", "deliver", "postage")),
        ("question_availability", ("in stock", "available", "sold out", "restock")),
        ("purchase_intent", ("buy", "order", "purchase", "checkout")),
        ("complaint", ("broken", "refund", "terrible", "worst", "disappointed", "not what")),
        ("praise", ("love", "amazing", "incredible", "great job", "well done")),
        ("collaboration", ("collab", "partnership", "sponsor", "brand deal")),
    ]
    for intent, needles in rules:
        if any(needle in text for needle in needles):
            sentiment = (
                "negative"
                if intent == "complaint"
                else "positive"
                if intent in {"praise", "purchase_intent"}
                else "neutral"
            )
            return {"intent": intent, "sentiment": sentiment, "confidence": 0.4}
    if "?" in body:
        return {"intent": "question_general", "sentiment": "neutral", "confidence": 0.3}
    return {"intent": "other", "sentiment": "neutral", "confidence": 0.2}


async def usage_summary(session: AsyncSession, *, workspace_id: uuid.UUID) -> dict[str, Any]:
    row = (
        await session.execute(
            select(
                func.count(),
                func.coalesce(func.sum(AiGeneration.input_tokens), 0),
                func.coalesce(func.sum(AiGeneration.output_tokens), 0),
                func.coalesce(func.sum(AiGeneration.cost_usd), 0),
                func.count().filter(AiGeneration.was_cached.is_(True)),
            ).where(
                AiGeneration.workspace_id == workspace_id,
                AiGeneration.billing_period == billing_period(),
            )
        )
    ).one()
    calls, input_tokens, output_tokens, cost, cached = row
    total = int(input_tokens) + int(output_tokens)
    return {
        "enabled": enabled(),
        "provider": settings.ai_provider,
        "model": settings.ai_model if enabled() else None,
        "billing_period": billing_period(),
        "calls": int(calls),
        "cached_calls": int(cached),
        "input_tokens": int(input_tokens),
        "output_tokens": int(output_tokens),
        "total_tokens": total,
        "budget_tokens": settings.ai_monthly_token_budget,
        "remaining_tokens": max(0, settings.ai_monthly_token_budget - total),
        "cost_usd": round(float(cost or 0), 4),
    }


def _self_check() -> None:
    assert strip_emoji("Great news") == "Great news"
    assert strip_emoji("Great news 🎉") == "Great news"
    assert strip_emoji("🔥 Hot 🔥 take 🔥") == "Hot  take".replace("  ", " ")
    assert strip_emoji("Coffee ☕ time") == "Coffee time"
    assert strip_emoji("👨‍👩‍👧‍👦 family") == "family"
    assert strip_emoji("Flags 🇪🇸 here") == "Flags here"
    assert strip_emoji("arrows → and ✓") == "arrows and"
    assert "‍" not in strip_emoji("a‍b")
    assert strip_emoji("line\n\n\n\nbreak") == "line\n\nbreak"

    assert strip_emoji("café") == "café", "accented latin must survive"
    assert strip_emoji("日本語") == "日本語", "cjk must survive"
    assert strip_emoji("100% of $5") == "100% of $5", "currency and punctuation must survive"

    nested = _scrub({"a": "hi 🎉", "b": ["x 🔥", {"c": "y ☕"}], "d": 3, "e": True})
    assert nested == {"a": "hi", "b": ["x", {"c": "y"}], "d": 3, "e": True}

    assert _prompt_hash(AiKind.CAPTION, {"a": 1}) == _prompt_hash(AiKind.CAPTION, {"a": 1})
    assert _prompt_hash(AiKind.CAPTION, {"a": 1}) != _prompt_hash(AiKind.REWRITE, {"a": 1})
    assert _prompt_hash(AiKind.CAPTION, {"a": 1, "b": 2}) == _prompt_hash(
        AiKind.CAPTION, {"b": 2, "a": 1}
    ), "key order must not change the cache key"

    assert _strip_reasoning("<think>musing</think>Answer") == "Answer"
    assert _strip_reasoning("<THINK>a" + chr(10) + "b</THINK>  Real  ") == "Real"
    assert _strip_reasoning("no reasoning here") == "no reasoning here"
    assert _strip_reasoning("<think>never closed and swallows the rest") == ""

    assert _PROVIDER_ORDER["gemini"] == ("gemini", "openrouter"), "gemini falls back to openrouter"
    assert _PROVIDER_ORDER["openrouter"] == ("openrouter", "gemini"), "and the reverse"

    assert _heuristic_classify("How much is it?")["intent"] == "question_price"
    assert _heuristic_classify("when will it ship")["intent"] == "question_shipping"
    assert _heuristic_classify("this is broken, I want a refund")["sentiment"] == "negative"
    assert _heuristic_classify("love this")["sentiment"] == "positive"
    assert _heuristic_classify("is this a thing?")["intent"] == "question_general"
    assert _heuristic_classify("just words")["intent"] == "other"

    assert "emoji" in _voice_clause(None)
    assert "Acme voice" in _voice_clause("Acme voice")

    print("ai self-check passed")


if __name__ == "__main__":
    _self_check()
