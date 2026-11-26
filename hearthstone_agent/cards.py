from __future__ import annotations

import asyncio
import html
import json
import os
import re
import ssl
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Iterable

import certifi


API_ROOT = "https://api.hearthstonejson.com/v1/latest"
ART_ROOT = "https://art.hearthstonejson.com/v1/render/latest"
BLIZZARD_CARD_API = "https://hearthstone.blizzard.com/api/cards"
STANDARD_CACHE_TTL_SECONDS = 6 * 60 * 60

SUPPORTED_LOCALES: dict[str, str] = {
    "deDE": "Deutsch",
    "enGB": "English (United Kingdom)",
    "enUS": "English (United States)",
    "esES": "Español (España)",
    "esMX": "Español (México)",
    "frFR": "Français",
    "itIT": "Italiano",
    "jaJP": "日本語",
    "koKR": "한국어",
    "plPL": "Polski",
    "ptBR": "Português (Brasil)",
    "ruRU": "Русский",
    "thTH": "ไทย",
    "zhCN": "简体中文",
    "zhTW": "繁體中文",
}

_TAG_RE = re.compile(r"<[^>]+>")
_FORMAT_RE = re.compile(r"\[(?:x|c|v)\]|\$|#")
_SPACE_RE = re.compile(r"\s+")


def clean_card_text(value: str | None) -> str:
    if not value:
        return ""
    value = html.unescape(value)
    value = value.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
    value = _TAG_RE.sub("", value)
    value = _FORMAT_RE.sub("", value)
    return _SPACE_RE.sub(" ", value).strip()


def normalize(value: Any) -> str:
    text = unicodedata.normalize("NFKC", clean_card_text(str(value or ""))).casefold()
    return "".join(ch for ch in text if ch.isalnum() or ch.isspace()).strip()


def _field_score(query: str, value: str, *, exact_bonus: float = 0.0) -> float:
    if not value:
        return 0.0
    if query == value:
        return 100.0 + exact_bonus
    substring = 88.0 + exact_bonus if query in value else 0.0
    reverse_substring = 62.0 if value in query and len(value) >= 3 else 0.0
    ratio = SequenceMatcher(None, query, value).ratio() * 72.0

    query_tokens = set(query.split())
    value_tokens = set(value.split())
    overlap = len(query_tokens & value_tokens) / max(len(query_tokens), 1)
    token_score = overlap * 82.0
    return max(substring, reverse_substring, ratio, token_score)


def score_card(card: dict[str, Any], query: str) -> float:
    q = normalize(query)
    if not q:
        return 0.0

    name = normalize(card.get("name"))
    text = normalize(card.get("text"))
    flavor = normalize(card.get("flavor"))
    card_id = normalize(card.get("id"))
    metadata = normalize(
        " ".join(
            str(card.get(key, ""))
            for key in ("cardClass", "type", "rarity", "race", "set")
        )
        + " "
        + " ".join(card.get("mechanics", []))
    )

    scores = [
        _field_score(q, name, exact_bonus=20.0),
        _field_score(q, card_id, exact_bonus=18.0),
        _field_score(q, text, exact_bonus=5.0),
        _field_score(q, flavor),
        _field_score(q, metadata),
    ]

    # Description queries often combine card name fragments and effect words.
    combined = normalize(f"{card.get('name', '')} {card.get('text', '')} {metadata}")
    scores.append(_field_score(q, combined, exact_bonus=3.0))
    return round(max(scores), 2)


def card_view(
    card: dict[str, Any],
    locale: str,
    *,
    score: float | None = None,
    game_format: str | None = None,
) -> dict[str, Any]:
    card_id = str(card.get("id", ""))
    result: dict[str, Any] = {
        "id": card_id,
        "dbfId": card.get("dbfId"),
        "locale": locale,
        "name": clean_card_text(card.get("name")),
        "text": clean_card_text(card.get("text")),
        "flavor": clean_card_text(card.get("flavor")),
        "cost": card.get("cost"),
        "attack": card.get("attack"),
        "health": card.get("health"),
        "durability": card.get("durability"),
        "armor": card.get("armor"),
        "cardClass": card.get("cardClass"),
        "classes": card.get("classes"),
        "type": card.get("type"),
        "rarity": card.get("rarity"),
        "race": card.get("race"),
        "races": card.get("races"),
        "set": card.get("set"),
        "mechanics": card.get("mechanics", []),
        "collectible": card.get("collectible", False),
        "artist": card.get("artist"),
        "image_url": f"{ART_ROOT}/{locale}/512x/{card_id}.png",
        "data_source": f"{API_ROOT}/{locale}/cards.collectible.json",
    }
    if score is not None:
        result["match_score"] = score
    if game_format == "STANDARD":
        result["game_format"] = "STANDARD"
        result["is_standard"] = True
    return {
        key: value
        for key, value in result.items()
        if value is not None and value != "" and value != []
    }


def filter_and_rank_cards(
    cards: Iterable[dict[str, Any]],
    query: str,
    *,
    card_class: str | None = None,
    card_type: str | None = None,
    rarity: str | None = None,
    mana_cost: int | None = None,
    mechanic: str | None = None,
    eligible_dbf_ids: set[int] | None = None,
    limit: int = 8,
) -> list[tuple[float, dict[str, Any]]]:
    filters = {
        "cardClass": card_class,
        "type": card_type,
        "rarity": rarity,
    }
    ranked: list[tuple[float, dict[str, Any]]] = []
    for card in cards:
        if eligible_dbf_ids is not None and card.get("dbfId") not in eligible_dbf_ids:
            continue
        if any(
            expected and str(card.get(field, "")).upper() != expected.upper()
            for field, expected in filters.items()
        ):
            continue
        if mana_cost is not None and card.get("cost") != mana_cost:
            continue
        if mechanic and mechanic.upper() not in {
            str(value).upper() for value in card.get("mechanics", [])
        }:
            continue
        score = score_card(card, query)
        if score >= 18.0:
            ranked.append((score, card))
    ranked.sort(key=lambda item: (-item[0], str(item[1].get("name", ""))))

    # HearthstoneJSON can contain the same functional card in CORE, legacy, and
    # current sets. Suppress exact functional duplicates so candidate lists stay
    # useful while preserving genuinely different cards that share a name.
    deduplicated: list[tuple[float, dict[str, Any]]] = []
    seen: set[tuple[Any, ...]] = set()
    for item in ranked:
        card = item[1]
        fingerprint = (
            normalize(card.get("name")),
            normalize(card.get("text")),
            card.get("cost"),
            card.get("type"),
            card.get("attack"),
            card.get("health"),
            card.get("durability"),
        )
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        deduplicated.append(item)
        if len(deduplicated) >= max(1, min(limit, 20)):
            break
    return deduplicated


@dataclass(slots=True)
class CardRepository:
    cache_dir: Path
    _memory: dict[str, list[dict[str, Any]]] = field(init=False, default_factory=dict)
    _standard_ids: set[int] | None = field(init=False, default=None)
    _standard_info: dict[str, Any] | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        self.cache_dir = Path(self.cache_dir).expanduser()

    def _validate_locale(self, locale: str) -> str:
        if locale not in SUPPORTED_LOCALES:
            supported = ", ".join(SUPPORTED_LOCALES)
            raise ValueError(f"Unsupported locale {locale!r}. Supported locales: {supported}")
        return locale

    def _cache_path(self, locale: str) -> Path:
        return self.cache_dir / f"cards.collectible.{locale}.json"

    def _standard_cache_path(self) -> Path:
        return self.cache_dir / "standard.card_ids.json"

    @staticmethod
    def _normalize_game_format(game_format: str | None) -> str | None:
        if game_format is None or not game_format.strip():
            return None
        normalized = game_format.strip().upper()
        if normalized in {"ALL", "WILD"}:
            return None
        if normalized != "STANDARD":
            raise ValueError("game_format must be STANDARD, WILD, ALL, or omitted")
        return normalized

    @staticmethod
    def _ssl_context() -> ssl.SSLContext:
        """Build a verified CA bundle independent of a broken pyenv/OpenSSL path."""
        context = ssl.create_default_context(cafile=certifi.where())

        # macOS curl commonly uses this bundle, while pyenv may point Python at
        # a Homebrew OpenSSL path that does not exist. Loading both keeps normal
        # public certificates and locally managed/system roots available.
        extra_bundles = [os.getenv("SSL_CERT_FILE"), "/etc/ssl/cert.pem"]
        for bundle in extra_bundles:
            if bundle and Path(bundle).is_file() and Path(bundle) != Path(certifi.where()):
                context.load_verify_locations(cafile=bundle)
        return context

    @staticmethod
    def _download(url: str) -> bytes:
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "hearthstone-card-agent/0.1 (+https://hearthstonejson.com)"},
        )
        try:
            with urllib.request.urlopen(
                request,
                timeout=45,
                context=CardRepository._ssl_context(),
            ) as response:
                return response.read()
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Failed to download HearthstoneJSON data: {exc}") from exc

    async def load(self, locale: str = "enUS", *, refresh: bool = False) -> list[dict[str, Any]]:
        locale = self._validate_locale(locale)
        if not refresh and locale in self._memory:
            return self._memory[locale]

        path = self._cache_path(locale)
        if refresh or not path.exists():
            url = f"{API_ROOT}/{locale}/cards.collectible.json"
            payload = await asyncio.to_thread(self._download, url)
            cards = json.loads(payload)
            if not isinstance(cards, list) or not cards:
                raise RuntimeError(f"Unexpected empty/invalid card dataset from {url}")
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(prefix=f".{locale}.", suffix=".json", dir=self.cache_dir)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(payload)
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        else:
            cards = json.loads(await asyncio.to_thread(path.read_text, encoding="utf-8"))

        self._memory[locale] = cards
        return cards

    async def load_standard_ids(self, *, refresh: bool = False) -> set[int]:
        """Load current Standard membership from Blizzard's official card library."""
        if not refresh and self._standard_ids is not None:
            return self._standard_ids

        path = self._standard_cache_path()
        cached: dict[str, Any] | None = None
        if path.exists():
            try:
                cached = json.loads(await asyncio.to_thread(path.read_text, encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                cached = None

        now = time.time()
        if (
            not refresh
            and cached
            and isinstance(cached.get("card_ids"), list)
            and now - float(cached.get("fetched_at", 0)) < STANDARD_CACHE_TTL_SECONDS
        ):
            self._standard_ids = {int(card_id) for card_id in cached["card_ids"]}
            self._standard_info = cached
            return self._standard_ids

        def page_url(page: int) -> str:
            query = urllib.parse.urlencode(
                {
                    "set": "standard",
                    "locale": "en_US",
                    "page": page,
                    "pageSize": 500,
                }
            )
            return f"{BLIZZARD_CARD_API}?{query}"

        try:
            first = json.loads(await asyncio.to_thread(self._download, page_url(1)))
            page_count = int(first.get("pageCount", 1))
            pages = [first]
            if page_count > 1:
                remaining = await asyncio.gather(
                    *(asyncio.to_thread(self._download, page_url(page)) for page in range(2, page_count + 1))
                )
                pages.extend(json.loads(payload) for payload in remaining)

            ids = {
                int(card["id"])
                for page in pages
                for card in page.get("cards", [])
                if card.get("collectible") and card.get("id") is not None
            }
            expected_count = int(first.get("cardCount", len(ids)))
            if not ids or len(ids) != expected_count:
                raise RuntimeError(
                    f"Official Standard membership was incomplete: expected {expected_count}, got {len(ids)}"
                )
        except Exception:
            # A stale official snapshot is safer than silently treating all Wild
            # cards as Standard when the network is temporarily unavailable.
            if cached and isinstance(cached.get("card_ids"), list):
                self._standard_ids = {int(card_id) for card_id in cached["card_ids"]}
                cached["stale"] = True
                self._standard_info = cached
                return self._standard_ids
            raise

        info = {
            "game_format": "STANDARD",
            "card_count": len(ids),
            "card_ids": sorted(ids),
            "fetched_at": now,
            "source_url": f"{BLIZZARD_CARD_API}?set=standard",
            "stale": False,
        }
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".standard.", suffix=".json", dir=self.cache_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(info, handle, ensure_ascii=False)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

        self._standard_ids = ids
        self._standard_info = info
        return ids

    async def search(
        self,
        query: str,
        locale: str = "enUS",
        *,
        card_class: str | None = None,
        card_type: str | None = None,
        rarity: str | None = None,
        mana_cost: int | None = None,
        mechanic: str | None = None,
        game_format: str | None = None,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        cards = await self.load(locale)
        normalized_format = self._normalize_game_format(game_format)
        eligible_ids = (
            await self.load_standard_ids() if normalized_format == "STANDARD" else None
        )
        ranked = filter_and_rank_cards(
            cards,
            query,
            card_class=card_class,
            card_type=card_type,
            rarity=rarity,
            mana_cost=mana_cost,
            mechanic=mechanic,
            eligible_dbf_ids=eligible_ids,
            limit=limit,
        )
        return [
            card_view(card, locale, score=score, game_format=normalized_format)
            for score, card in ranked
        ]

    async def get(
        self,
        identifier: str,
        locale: str = "enUS",
        game_format: str | None = None,
    ) -> dict[str, Any] | None:
        cards = await self.load(locale)
        normalized_format = self._normalize_game_format(game_format)
        eligible_ids = (
            await self.load_standard_ids() if normalized_format == "STANDARD" else None
        )
        if eligible_ids is not None:
            cards = [card for card in cards if card.get("dbfId") in eligible_ids]
        needle = normalize(identifier)
        for card in cards:
            if needle in {normalize(card.get("id")), normalize(card.get("name")), normalize(card.get("dbfId"))}:
                return card_view(card, locale, game_format=normalized_format)
        matches = filter_and_rank_cards(
            cards,
            identifier,
            eligible_dbf_ids=eligible_ids,
            limit=1,
        )
        if matches and matches[0][0] >= 55.0:
            score, card = matches[0]
            return card_view(card, locale, score=score, game_format=normalized_format)
        return None

    async def standard_info(self, *, refresh: bool = False) -> dict[str, Any]:
        await self.load_standard_ids(refresh=refresh)
        assert self._standard_info is not None
        return {key: value for key, value in self._standard_info.items() if key != "card_ids"}

    async def info(self, locale: str = "enUS") -> dict[str, Any]:
        cards = await self.load(locale)
        path = self._cache_path(locale)
        return {
            "locale": locale,
            "card_count": len(cards),
            "source_url": f"{API_ROOT}/{locale}/cards.collectible.json",
            "cache_path": str(path),
            "cache_updated_at": path.stat().st_mtime if path.exists() else None,
        }

