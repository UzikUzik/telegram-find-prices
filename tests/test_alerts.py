"""
Tests for Keepa-style alerts: alert modes without a target, the 90-day low, back in stock, and stock on the page.
"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import inspect, text

import database
import shop_checker
from models import AlertMode, MatchSource, PriceHistory, Product, ShopLink, User
from shop_checker import ShopPriceChecker, should_notify
from shop_prices import ShopPrice, availability
from tests.fakes import FakeBotClient
from translations import t

URL = "https://www.coolblue.be/nl/product/1/airpods.html"


@pytest.mark.parametrize(("new", "last", "mode", "recent_low", "expected"), [
    (209, 210, AlertMode.DROP, False, True),
    (200, 210, AlertMode.DROP_5, False, False),  # 4.8%
    (199.5, 210, AlertMode.DROP_5, False, True),  # 5%
    (190, 210, AlertMode.DROP_10, False, False),
    (189, 210, AlertMode.DROP_10, False, True),
    (150, 210, AlertMode.LOW, False, False),
    (150, 210, AlertMode.LOW, True, True),
    (220, 210, AlertMode.DROP, True, False),  # a rise never notifies
])
def test_alert_modes(new, last, mode, recent_low, expected):
    assert should_notify(new, last, None, mode, recent_low) is expected


def test_a_target_overrides_the_mode():
    assert not should_notify(240, 300, 200, AlertMode.DROP, True)
    assert should_notify(199, 201, 200, AlertMode.DROP_10)


@pytest.mark.parametrize(("offers", "expected"), [
    ({"@type": "Offer", "availability": "https://schema.org/InStock"}, True),
    ({"@type": "Offer", "availability": "http://schema.org/OutOfStock"}, False),
    ([{"availability": "OutOfStock"}, {"availability": "https://schema.org/LimitedAvailability/"}], True),
    ({"@type": "Offer", "price": 1}, None),
    ({"@type": "Offer", "availability": "https://schema.org/Whatever"}, None),
])
def test_availability(offers, expected):
    assert availability(offers) is expected


def _seed(db_session_factory, mode=AlertMode.DROP, last_price=250.0, available=True, history=()):
    with db_session_factory() as session:
        session.add(User(id=1, user_id=1, username="owner"))
        session.flush()
        session.add(Product(id=7, user_id=1, name="airpods", alert_mode=mode))
        session.flush()
        session.add(ShopLink(id=3, product_id=7, user_id=1, shop="Coolblue", url=URL, last_price=last_price,
                             available=available))
        now = datetime.now(timezone.utc)
        for days_ago, price in history:
            session.add(PriceHistory(product_id=7, user_id=1, price=price, channel="Coolblue", message_text="x",
                                     message_link=URL, source=MatchSource.SHOP,
                                     found_at=(now - timedelta(days=days_ago)).isoformat()))
        session.commit()


async def _check(monkeypatch, db_session_factory, price, available=True):
    async def fetch(url):
        return ShopPrice("Coolblue", url, "AirPods", price, "EUR", available=available)

    monkeypatch.setattr(shop_checker, "fetch_price", fetch)
    bot_client = FakeBotClient()
    await ShopPriceChecker(bot_client, db_session_factory, pause_seconds=(0, 0)).check_all()
    return [text for _, text, _ in bot_client.sent]


async def test_drop_to_a_90_day_low_says_so(monkeypatch, db_session_factory):
    _seed(db_session_factory, history=[(120, 180.0), (95, 260.0), (10, 250.0)])

    [message] = await _check(monkeypatch, db_session_factory, 230.0)

    assert message.endswith("\n" + t("shop_recent_low", "en", days=90))
    assert "-8%" in message


async def test_low_mode_skips_drops_above_the_90_day_low(monkeypatch, db_session_factory):
    _seed(db_session_factory, mode=AlertMode.LOW, history=[(30, 220.0), (10, 250.0)])

    assert await _check(monkeypatch, db_session_factory, 240.0) == []


async def test_low_mode_notifies_a_new_low(monkeypatch, db_session_factory):
    _seed(db_session_factory, mode=AlertMode.LOW, history=[(30, 220.0), (10, 250.0)])

    [message] = await _check(monkeypatch, db_session_factory, 215.0)

    assert t("shop_recent_low", "en", days=90) in message


async def test_back_in_stock_notifies_once(monkeypatch, db_session_factory):
    _seed(db_session_factory, available=False)

    assert await _check(monkeypatch, db_session_factory, 250.0) == [
        t("shop_back_in_stock", "en", product="airpods", shop="Coolblue", price=250.0, url=URL)]
    assert await _check(monkeypatch, db_session_factory, 250.0) == []


async def test_going_out_of_stock_is_recorded_silently(monkeypatch, db_session_factory):
    _seed(db_session_factory)

    assert await _check(monkeypatch, db_session_factory, 250.0, available=False) == []
    with db_session_factory() as session:
        assert session.get(ShopLink, 3).available is False


def test_migration_adds_alert_mode_and_available(fresh_engine):
    with fresh_engine.begin() as conn:
        conn.execute(text("CREATE TABLE products (id INTEGER PRIMARY KEY, user_id INTEGER, name VARCHAR, "
                          "category VARCHAR, asin VARCHAR)"))
        conn.execute(text("INSERT INTO products VALUES (1, 1, 'old', NULL, NULL)"))
        conn.execute(text("CREATE TABLE shop_links (id INTEGER PRIMARY KEY, product_id INTEGER, url VARCHAR)"))

    database.run_migrations()

    assert "available" in [c["name"] for c in inspect(fresh_engine).get_columns("shop_links")]
    with fresh_engine.connect() as conn:
        assert conn.execute(text("SELECT alert_mode FROM products")).scalar() == "drop"
