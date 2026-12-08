"""
Tests for shop page tracking: the /track command, the periodic check and its notifications.
"""

import pytest

import bot_commands
import shop_checker
from models import MatchSource, PriceHistory, Product, ShopLink, User
from shop_checker import ShopPriceChecker, should_notify
from shop_prices import ShopPageError, ShopPrice
from tests.fakes import FakeBotClient, button_data, conversation_event, registered_bot
from translations import t

COOLBLUE = "https://www.coolblue.be/nl/product/977265/apple-airpods-pro-3.html"
KREFEL = "https://www.krefel.be/nl/p/33004820-airpods-pro-3"


def _user(db_session_factory, paused=False):
    with db_session_factory() as session:
        session.add(User(id=1, user_id=1, username="owner", paused=paused))
        session.commit()


def _fake_pages(monkeypatch, module, prices):
    """fetch_price answers from `prices` (url -> price, or an exception)."""
    async def fetch(url):
        value = prices[url]
        if isinstance(value, Exception):
            raise value
        shop = "Krëfel" if "krefel" in url else "Coolblue"
        return ShopPrice(shop, url, "Apple AirPods Pro 3", value, "EUR")

    monkeypatch.setattr(module, "fetch_price", fetch)


@pytest.mark.parametrize(("new", "last", "target", "expected"), [
    (200, None, None, False),  # first reading, no target
    (200, 210, None, True),  # drop
    (220, 210, None, False),  # rise
    (210, 210, 250, False),  # unchanged
    (200, None, 250, True),  # first reading already at target
    (240, 260, 250, True),  # reaches target
    (230, 240, 250, True),  # drops further below target
    (245, 240, 250, False),  # rises but stays below target
    (260, 270, 250, False),  # drops but above target
])
def test_should_notify(new, last, target, expected):
    assert should_notify(new, last, target) is expected


async def test_track_new_product(monkeypatch, db_session_factory):
    _fake_pages(monkeypatch, bot_commands, {COOLBLUE: 211.0})
    bot = registered_bot(monkeypatch, db_session_factory)
    event = conversation_event(["200"])

    await bot.bot_client.dispatch(f"/track {COOLBLUE}?utm_source=mail", event)

    assert event.replies == [
        t("track_checking", "en"),
        t("track_ask_price", "en", price=211.0),
        t("track_active", "en", product="apple airpods pro 3", shop="Coolblue", price=211.0, target="≤200.00"),
    ]
    with db_session_factory() as session:
        product = session.query(Product).one()
        link = session.query(ShopLink).one()
        history = session.query(PriceHistory).one()
    assert (product.name, product.target_price) == ("apple airpods pro 3", 200.0)
    assert (link.url, link.shop, link.last_price) == (COOLBLUE, "Coolblue", 211.0)
    assert (history.price, history.channel, history.source) == (211.0, "Coolblue", MatchSource.SHOP)


async def test_track_attaches_to_chosen_product(monkeypatch, db_session_factory):
    _user(db_session_factory)
    with db_session_factory() as session:
        session.add(Product(id=7, user_id=1, name="airpods pro 3", target_price=200.0))
        session.commit()
    _fake_pages(monkeypatch, bot_commands, {KREFEL: 205.0})
    bot = registered_bot(monkeypatch, db_session_factory)
    event = conversation_event(["2"])

    await bot.bot_client.dispatch(f"/track {KREFEL}", event)

    assert event.replies[1] == t("track_pick_product", "en",
                                 items="1. " + t("track_new_product", "en", name="apple airpods pro 3")
                                 + "\n2. airpods pro 3")
    assert event.replies[2] == t("track_active", "en", product="airpods pro 3", shop="Krëfel", price=205.0,
                                 target="≤200.00")
    with db_session_factory() as session:
        assert session.query(Product).count() == 1
        assert session.query(ShopLink).one().product_id == 7


async def test_track_unsupported_link(monkeypatch, db_session_factory):
    bot = registered_bot(monkeypatch, db_session_factory)
    event = conversation_event([])

    await bot.bot_client.dispatch("/track https://www.bol.com/be/nl/p/x/1/", event)

    assert event.replies == [t("track_not_supported", "en", shops=", ".join(bot_commands.SHOPS.values()))]


async def test_track_unreadable_page_saves_nothing(monkeypatch, db_session_factory):
    _fake_pages(monkeypatch, bot_commands, {COOLBLUE: ShopPageError("HTTP 403 (blocked by the shop)")})
    bot = registered_bot(monkeypatch, db_session_factory)
    event = conversation_event([])

    await bot.bot_client.dispatch(f"/track {COOLBLUE}", event)

    assert event.replies[-1] == t("track_page_error", "en", error="HTTP 403 (blocked by the shop)")
    with db_session_factory() as session:
        assert session.query(Product).count() == 0


async def test_list_products_shows_shop_prices_cheapest_first(monkeypatch, db_session_factory):
    _user(db_session_factory)
    with db_session_factory() as session:
        session.add(Product(id=7, user_id=1, name="airpods pro 3"))
        session.flush()
        session.add_all([ShopLink(product_id=7, user_id=1, shop="Coolblue", url=COOLBLUE, last_price=211.0),
                         ShopLink(product_id=7, user_id=1, shop="Krëfel", url=KREFEL, last_price=205.0,
                                  last_error="HTTP 403")])
        session.commit()
    bot = registered_bot(monkeypatch, db_session_factory)
    event = conversation_event([])

    await bot.bot_client.dispatch("/list_products", event)

    assert event.replies == [t("your_products", "en", products="1. airpods pro 3 (any price)\n"
                               f"    205.00 Krëfel{t('shop_link_error', 'en')}\n    211.00 Coolblue")
                             + "\n\n" + t("products_tap", "en")]
    assert event.reply_buttons == [["prod:open:7"]]


def test_channel_commands_off_without_user_client(monkeypatch, db_session_factory):
    monkeypatch.setattr(bot_commands.Config, "ALLOWED_USERS", [1])
    bot = bot_commands.BotCommands(FakeBotClient(), None, db_session_factory)
    bot.bot_client = FakeBotClient()

    bot.register_commands("find_bot")

    assert not set(bot._command_names) & bot_commands.CHANNEL_COMMANDS
    assert "track" in bot._command_names
    assert "watch" not in bot._command_names


def _seed_link(db_session_factory, last_price, target_price=None, paused=False):
    _user(db_session_factory, paused)
    with db_session_factory() as session:
        session.add(Product(id=7, user_id=1, name="airpods pro 3", target_price=target_price))
        session.flush()
        session.add(ShopLink(id=3, product_id=7, user_id=1, shop="Coolblue", url=COOLBLUE, last_price=last_price))
        session.commit()


async def test_check_price_drop_notifies_and_records(monkeypatch, db_session_factory):
    _seed_link(db_session_factory, last_price=211.0)
    _fake_pages(monkeypatch, shop_checker, {COOLBLUE: 199.0})
    bot_client = FakeBotClient()

    await ShopPriceChecker(bot_client, db_session_factory, pause_seconds=(0, 0)).check_all()

    [(uid, text, buttons)] = bot_client.sent
    assert (uid, text) == (1, t("shop_price_drop", "en", product="airpods pro 3", shop="Coolblue", price=199.0,
                                old_price=211.0, url=COOLBLUE, percent=6))
    assert button_data(buttons) == ["prod:chart:7", "prod:card:7"]
    with db_session_factory() as session:
        assert session.get(ShopLink, 3).last_price == 199.0
        assert [h.price for h in session.query(PriceHistory)] == [199.0]


async def test_check_unchanged_price_is_silent(monkeypatch, db_session_factory):
    _seed_link(db_session_factory, last_price=211.0, target_price=250.0)
    _fake_pages(monkeypatch, shop_checker, {COOLBLUE: 211.0})
    bot_client = FakeBotClient()

    await ShopPriceChecker(bot_client, db_session_factory).check_all()

    assert bot_client.sent == []
    with db_session_factory() as session:
        assert session.query(PriceHistory).count() == 0
        assert session.get(ShopLink, 3).last_checked_at is not None


async def test_check_paused_user_records_without_notifying(monkeypatch, db_session_factory):
    _seed_link(db_session_factory, last_price=211.0, paused=True)
    _fake_pages(monkeypatch, shop_checker, {COOLBLUE: 150.0})
    bot_client = FakeBotClient()

    await ShopPriceChecker(bot_client, db_session_factory).check_all()

    assert bot_client.sent == []
    with db_session_factory() as session:
        assert session.query(PriceHistory).count() == 1


async def test_check_failure_keeps_price_and_stores_error(monkeypatch, db_session_factory):
    _seed_link(db_session_factory, last_price=211.0)
    _fake_pages(monkeypatch, shop_checker, {COOLBLUE: ShopPageError("HTTP 403 (blocked by the shop)")})
    bot_client = FakeBotClient()

    await ShopPriceChecker(bot_client, db_session_factory).check_all()

    with db_session_factory() as session:
        link = session.get(ShopLink, 3)
    assert (link.last_price, link.last_error) == (211.0, "HTTP 403 (blocked by the shop)")
    assert bot_client.sent == []


def test_unwatch_removes_shop_links(db_session_factory):
    _seed_link(db_session_factory, last_price=211.0)
    with db_session_factory() as session:
        session.delete(session.get(Product, 7))
        session.commit()
        assert session.query(ShopLink).count() == 0

