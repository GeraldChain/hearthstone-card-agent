from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from .cards import SUPPORTED_LOCALES, CardRepository


mcp = FastMCP(
    "hearthstone-json",
    instructions=(
        "Search and retrieve localized collectible Hearthstone card data from "
        "HearthstoneJSON. Prefer the user's locale and return image URLs."
    ),
)

cache_dir = Path(
    os.getenv("HS_CARD_CACHE_DIR", str(Path.home() / ".cache" / "hearthstone-card-agent"))
).expanduser()
repository = CardRepository(cache_dir)


@mcp.tool()
def list_supported_locales() -> dict[str, Any]:
    """List the Hearthstone locales supported by the card data and image APIs."""
    return {
        "default": "enUS",
        "locales": [
            {"code": code, "language": language}
            for code, language in SUPPORTED_LOCALES.items()
        ],
    }


@mcp.tool()
async def search_cards(
    query: str,
    locale: str = "enUS",
    card_class: str | None = None,
    card_type: str | None = None,
    rarity: str | None = None,
    mana_cost: int | None = None,
    mechanic: str | None = None,
    game_format: str | None = None,
    limit: int = 8,
) -> dict[str, Any]:
    """Fuzzy-search collectible cards by localized name, rules text/effect, flavor text, ID, mechanic, class, type, rarity, race, or set.

    Args:
        query: A card name, a distinctive rules-text phrase, or a natural-language card description.
        locale: Hearthstone locale such as zhCN, zhTW, enUS, jaJP, or koKR.
        card_class: Optional enum filter such as MAGE, WARRIOR, DRUID, or NEUTRAL.
        card_type: Optional enum filter such as MINION, SPELL, WEAPON, HERO, or LOCATION.
        rarity: Optional enum filter such as COMMON, RARE, EPIC, or LEGENDARY.
        mana_cost: Optional exact mana-cost filter.
        mechanic: Optional exact mechanic enum filter such as CHARGE, TAUNT, RUSH, BATTLECRY, or DEATHRATTLE.
        game_format: Use STANDARD for the current Standard card pool. Use WILD/ALL or omit for all collectible cards.
        limit: Maximum number of candidates, between 1 and 20.
    """
    if not query.strip():
        raise ValueError("query must not be empty")
    results = await repository.search(
        query,
        locale,
        card_class=card_class,
        card_type=card_type,
        rarity=rarity,
        mana_cost=mana_cost,
        mechanic=mechanic,
        game_format=game_format,
        limit=limit,
    )
    return {
        "query": query,
        "locale": locale,
        "game_format": game_format.upper() if game_format else "ALL",
        "count": len(results),
        "cards": results,
    }


@mcp.tool()
async def get_card(
    identifier: str,
    locale: str = "enUS",
    game_format: str | None = None,
) -> dict[str, Any]:
    """Get one localized collectible card by ID/name, optionally restricted to current Standard."""
    card = await repository.get(identifier, locale, game_format=game_format)
    return {
        "found": card is not None,
        "card": card,
        "identifier": identifier,
        "locale": locale,
        "game_format": game_format.upper() if game_format else "ALL",
    }


@mcp.tool()
async def get_card_dataset_info(locale: str = "enUS") -> dict[str, Any]:
    """Return the current localized dataset source, card count, and local cache information."""
    return await repository.info(locale)


@mcp.tool()
async def get_current_standard_info(refresh: bool = False) -> dict[str, Any]:
    """Return current Standard card-pool membership metadata from Blizzard's official card library."""
    return await repository.standard_info(refresh=refresh)


@mcp.tool()
async def refresh_card_data(locale: str = "enUS") -> dict[str, Any]:
    """Download the latest collectible-card dataset for one locale and replace its local cache."""
    cards = await repository.load(locale, refresh=True)
    return {
        "ok": True,
        "locale": locale,
        "card_count": len(cards),
        "message": "The localized collectible-card cache was refreshed.",
    }


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

