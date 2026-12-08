"""
Tests for the product buttons: the list, a product's card and its Chart, Check now, Set target and Remove buttons.
"""

from datetime import datetime, timedelta, timezone

import shop_checker
from models import MatchSource, PriceHistory, Product, ShopLink, User
from product_cards import card_text
from shop_prices import ShopPrice
from tests.fakes import button_event, conversation_event, registered_bot
from translations import t

COOLBLUE = "https://www.coolblue.be/nl/product/1/airpods.html"
ALTERNATE = "https://www.alternate.be/Apple/AirPods/html/product/2"
NOW = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)


def _seed(db_session_factory, target=None):
    with db_session_factory() as session:
        session.add_all([User(id=1, user_id=1, username="owner"), User(id=2, user_id=2, username="other")])
        session.flush()
        session.add_all([Product(id=7, user_id=1, name="airpods <pro> 3", target_price=target),
                         Product(id=8, user_id=2, name="someone else's")])
        session.flush()
        checked = (NOW - timedelta(hours=2)).isoformat()
        session.add_all([
            ShopLink(id=3, product_id=7, user_id=1, shop="Coolblue", url=COOLBLUE, last_price=229.0,
                     last_checked_at=checked),
            ShopLink(id=4, product_id=7, user_id=1, shop="Alternate", url=ALTERNATE, last_price=219.0,
                     last_checked_at=checked, last_error="HTTP 500"),
            PriceHistory(product_id=7, user_id=1, price=229.0, channel="Coolblue", message_text="x",
                         message_link=COOLBLUE, source=MatchSource.SHOP),
        ])
        session.commit()


def test_card_text_lists_shops_cheapest_first(db_session_factory):
    _seed(db_session_factory, target=200.0)
    with db_session_factory() as session:
        product = session.get(Product, 7)
        links = session.query(ShopLink).filter_by(product_id=7).all()

    assert card_text(product, links, "en", NOW).splitlines() == [
        "<b>airpods &lt;pro&gt; 3</b>",
        t("card_target", "en", price=200.0),
        "",
        f'<a href="{ALTERNATE}">Alternate</a>: €219.00 ⭐ ⚠️{t("shop_link_error", "en")}',
        f'<a href="{COOLBLUE}">Coolblue</a>: €229.00',
        "",
        t("card_checked", "en", ago=t("hours_ago", "en", n=2)),
    ]


async def test_start_offers_add_by_name_and_my_products(monkeypatch, db_session_factory):
    bot = registered_bot(monkeypatch, db_session_factory)
    event = conversation_event([])

    await bot.bot_client.dispatch("/start", event)

    assert event.reply_buttons == [["search", "prod:list"]]


async def test_open_shows_the_card_in_place(monkeypatch, db_session_factory):
    _seed(db_session_factory)
    bot = registered_bot(monkeypatch, db_session_factory)
    event = button_event("prod:open:7", user_id=1)

    await bot.bot_client.press(event)

    [(text, buttons)] = event.edits
    assert text.startswith("<b>airpods &lt;pro&gt; 3</b>\n"
                           + t("card_no_target", "en", mode=t("alert_mode_drop", "en")))
    assert buttons == ["prod:chart:7", "prod:check:7", "prod:target:7", "prod:alerts:7", "prod:del:7", "prod:list"]


async def test_card_from_an_alert_is_a_new_message(monkeypatch, db_session_factory):
    _seed(db_session_factory)
    bot = registered_bot(monkeypatch, db_session_factory)
    event = button_event("prod:card:7", user_id=1)

    await bot.bot_client.press(event)

    assert event.edits == []
    assert event.reply_buttons == [["prod:chart:7", "prod:check:7", "prod:target:7", "prod:alerts:7", "prod:del:7",
                                    "prod:list"]]


async def test_back_shows_the_list(monkeypatch, db_session_factory):
    _seed(db_session_factory)
    bot = registered_bot(monkeypatch, db_session_factory)
    event = button_event("prod:list", user_id=1)

    await bot.bot_client.press(event)

    [(text, buttons)] = event.edits
    assert text.startswith(t("your_products", "en", products="1. airpods <pro> 3"))
    assert buttons == ["prod:open:7"]


async def test_someone_elses_product_is_refused(monkeypatch, db_session_factory):
    _seed(db_session_factory)
    bot = registered_bot(monkeypatch, db_session_factory)
    event = button_event("prod:delok:8", user_id=1)

    await bot.bot_client.press(event)

    assert event.answers == [t("product_gone", "en")]
    with db_session_factory() as session:
        assert session.get(Product, 8) is not None


async def test_unauthorized_presser_is_refused_and_not_stored(monkeypatch, db_session_factory):
    _seed(db_session_factory)
    bot = registered_bot(monkeypatch, db_session_factory)
    event = button_event("prod:open:7", user_id=99)

    await bot.bot_client.press(event)

    assert event.answers == [t("not_authorized", "en")]
    assert event.edits == event.replies == []
    with db_session_factory() as session:
        assert session.get(User, 99) is None


async def test_chart_button_sends_the_chart(monkeypatch, db_session_factory):
    _seed(db_session_factory)
    bot = registered_bot(monkeypatch, db_session_factory)
    event = button_event("prod:chart:7", user_id=1)
    photos = []

    async def respond(text, file=None, **_):
        photos.append(file.getvalue()[:4])

    event.respond = respond

    await bot.bot_client.press(event)

    assert event.answers == [t("chart_drawing", "en")]
    assert photos == [b"\x89PNG"]


async def test_check_now_reads_every_shop_and_refreshes_the_card(monkeypatch, db_session_factory):
    _seed(db_session_factory)

    async def fetch(url):
        return ShopPrice("Coolblue" if url == COOLBLUE else "Alternate", url, "AirPods", 199.0, "EUR")

    monkeypatch.setattr(shop_checker, "fetch_price", fetch)
    bot = registered_bot(monkeypatch, db_session_factory)
    event = button_event("prod:check:7", user_id=1)

    await bot.bot_client.press(event)

    with db_session_factory() as session:
        assert {link.last_price for link in session.query(ShopLink)} == {199.0}
        assert session.get(ShopLink, 4).last_error is None
    [(text, _)] = event.edits
    assert "€199.00" in text


async def test_set_target(monkeypatch, db_session_factory):
    _seed(db_session_factory)
    bot = registered_bot(monkeypatch, db_session_factory)
    event = button_event("prod:target:7", answers=["199,90"], user_id=1)

    await bot.bot_client.press(event)

    assert event.replies[0] == t("target_ask", "en")
    assert event.replies[1].splitlines()[1] == t("card_target", "en", price=199.9)
    with db_session_factory() as session:
        assert session.get(Product, 7).target_price == 199.9


async def test_skip_clears_the_target(monkeypatch, db_session_factory):
    _seed(db_session_factory, target=200.0)
    bot = registered_bot(monkeypatch, db_session_factory)

    await bot.bot_client.press(button_event("prod:target:7", answers=["/skip"], user_id=1))

    with db_session_factory() as session:
        assert session.get(Product, 7).target_price is None


async def test_invalid_target_changes_nothing(monkeypatch, db_session_factory):
    _seed(db_session_factory, target=200.0)
    bot = registered_bot(monkeypatch, db_session_factory)
    event = button_event("prod:target:7", answers=["cheap"], user_id=1)

    await bot.bot_client.press(event)

    assert event.replies[-1] == t("watch_invalid_price", "en")
    with db_session_factory() as session:
        assert session.get(Product, 7).target_price == 200.0


async def test_remove_asks_then_deletes(monkeypatch, db_session_factory):
    _seed(db_session_factory)
    bot = registered_bot(monkeypatch, db_session_factory)
    ask = button_event("prod:del:7", user_id=1)

    await bot.bot_client.press(ask)

    assert ask.edits == [(t("remove_confirm", "en", product="airpods <pro> 3"), ["prod:delok:7", "prod:open:7"])]
    with db_session_factory() as session:
        assert session.get(Product, 7) is not None

    confirm = button_event("prod:delok:7", user_id=1)
    await bot.bot_client.press(confirm)

    assert confirm.edits == [(t("unwatched", "en", product="airpods <pro> 3"), ["prod:list"])]
    with db_session_factory() as session:
        assert session.get(Product, 7) is None
        assert session.query(ShopLink).count() == 0


async def test_card_with_a_target_has_no_alert_modes(monkeypatch, db_session_factory):
    _seed(db_session_factory, target=200.0)
    bot = registered_bot(monkeypatch, db_session_factory)
    event = button_event("prod:open:7", user_id=1)

    await bot.bot_client.press(event)

    assert "prod:alerts:7" not in event.edits[0][1]


async def test_alerts_button_cycles_the_alert_mode(monkeypatch, db_session_factory):
    _seed(db_session_factory)
    bot = registered_bot(monkeypatch, db_session_factory)
    modes = []
    for _ in range(4):
        event = button_event("prod:alerts:7", user_id=1)
        await bot.bot_client.press(event)
        with db_session_factory() as session:
            modes.append(session.get(Product, 7).alert_mode)

    assert modes == ["drop5", "drop10", "low", "drop"]
    assert event.answers == [t("alert_mode_drop", "en")]
    assert t("card_no_target", "en", mode=t("alert_mode_drop", "en")) in event.edits[0][0]


def test_card_shows_out_of_stock(db_session_factory):
    _seed(db_session_factory)
    with db_session_factory() as session:
        session.get(ShopLink, 3).available = False
        session.commit()
        product = session.get(Product, 7)
        links = session.query(ShopLink).filter_by(product_id=7).all()

    assert f'Coolblue</a>: €229.00{t("card_out_of_stock", "en")}' in card_text(product, links, "en", NOW)
