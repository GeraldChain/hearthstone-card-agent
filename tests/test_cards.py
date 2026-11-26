import ssl

from hearthstone_agent.cards import (
    CardRepository,
    card_view,
    clean_card_text,
    filter_and_rank_cards,
    score_card,
)


CARDS = [
    {
        "id": "EX1_116",
        "dbfId": 559,
        "name": "Leeroy Jenkins",
        "text": "<b>Charge</b>. <b>Battlecry:</b> Summon two 1/1 Whelps for your opponent.",
        "cost": 5,
        "attack": 6,
        "health": 2,
        "cardClass": "NEUTRAL",
        "type": "MINION",
        "rarity": "LEGENDARY",
        "collectible": True,
        "mechanics": ["BATTLECRY", "CHARGE"],
    },
    {
        "id": "CS2_029",
        "name": "Fireball",
        "text": "Deal $6 damage.",
        "cost": 4,
        "cardClass": "MAGE",
        "type": "SPELL",
        "rarity": "FREE",
        "collectible": True,
    },
]


def test_clean_card_text_removes_markup() -> None:
    assert clean_card_text("<b>Charge</b>.<br>Deal $6 damage.") == "Charge. Deal 6 damage."


def test_exact_name_is_best_match() -> None:
    ranked = filter_and_rank_cards(CARDS, "Fireball")
    assert ranked[0][1]["id"] == "CS2_029"
    assert ranked[0][0] >= 100


def test_effect_description_can_match() -> None:
    assert score_card(CARDS[0], "summon two whelps") > score_card(CARDS[1], "summon two whelps")


def test_filters_are_applied() -> None:
    ranked = filter_and_rank_cards(CARDS, "damage", card_class="MAGE", mana_cost=4)
    assert [card["id"] for _, card in ranked] == ["CS2_029"]


def test_mechanic_and_format_membership_are_hard_filters() -> None:
    ranked = filter_and_rank_cards(
        CARDS,
        "charge",
        mechanic="CHARGE",
        eligible_dbf_ids={559},
    )
    assert [card["id"] for _, card in ranked] == ["EX1_116"]


def test_card_view_contains_localized_image() -> None:
    view = card_view(CARDS[0], "zhCN")
    assert view["image_url"].endswith("/zhCN/512x/EX1_116.png")
    assert view["text"].startswith("Charge")


def test_card_view_cleans_html_entities_from_names() -> None:
    card = {**CARDS[0], "name": "&#xA0;Leeroy Jenkins"}
    assert card_view(card, "enUS")["name"] == "Leeroy Jenkins"


def test_download_context_keeps_certificate_verification_enabled() -> None:
    context = CardRepository._ssl_context()
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True

