"""
Tests for price charts and statistics: the cheapest price across shops, its stats, the PNG and /chart.
"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

import bot_commands
from models import MatchSource, PriceHistory, Product, ShopLink, User
from price_chart import (
    PricePoint,
    cheapest_steps,
    load_series,
    price_stats,
    render_chart,
)
from tests.fakes import conversation_event, registered_bot
from translations import t

DAY0 = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
URL = "https://www.coolblue.be/nl/product/1/x.html"


def day(n: float) -> datetime:
    return DAY0 + timedelta(days=n)


SERIES = {
    "Coolblue": [(day(0), 250.0), (day(2), 230.0), (day(4), 240.0)],
    "Alternate": [(day(1), 245.0), (day(3), 220.0)],
}


def test_cheapest_steps_holds_each_shops_price_until_it_changes():
    assert cheapest_steps(SERIES) == [
        PricePoint(250.0, "Coolblue", day(0)),
        PricePoint(245.0, "Alternate", day(1)),
        PricePoint(230.0, "Coolblue", day(2)),
        PricePoint(220.0, "Alternate", day(3)),
    ]  # Coolblue rising to 240 on day 4 leaves Alternate the cheapest: no new step


def test_price_stats():
    stats = price_stats(SERIES, day(5))

    assert stats.since == day(0)
    assert stats.now == PricePoint(220.0, "Alternate", day(3))
    assert stats.lowest == PricePoint(220.0, "Alternate", day(3))
    assert stats.highest == PricePoint(250.0, "Coolblue", day(0))
    # Time-weighted: 250, 245, 230 one day each, 220 for two days
    assert stats.average == pytest.approx((250 + 245 + 230 + 220 * 2) / 5)
    assert stats.lowest_recent


def test_price_stats_without_prices():
    assert price_stats({}, day(0)) is None


def test_a_single_price_is_not_a_low():
    stats = price_stats({"Coolblue": [(day(0), 250.0)]}, day(3))

    assert stats.average == 250.0
    assert stats.lowest == stats.highest == stats.now
    assert not stats.lowest_recent


def test_lowest_recent_looks_back_90_days_only():
    # 150 long ago, then 300 from day 10 (in force when the window starts), now 200
    series = {"Coolblue": [(day(0), 150.0), (day(10), 300.0), (day(200), 200.0)]}

    assert price_stats(series, day(201)).lowest_recent
    assert price_stats(series, day(201)).lowest.price == 150.0
    assert not price_stats({"Coolblue": [(day(150), 180.0), (day(200), 200.0)]}, day(201)).lowest_recent


def test_render_chart_is_a_png():
    png = render_chart("Apple AirPods Pro 3", SERIES, day(5), target_price=225.0, tz=ZoneInfo("Europe/Brussels"))

    assert png.startswith(b"\x89PNG\r\n\x1a\n")


def _product_with_prices(db_session_factory, prices):
    with db_session_factory() as session:
        session.add(User(id=1, user_id=1, username="owner"))
        session.flush()
        product = Product(user_id=1, name="apple airpods pro 3", target_price=200.0)
        session.add(product)
        session.flush()
        session.add(ShopLink(product_id=product.id, user_id=1, shop="Coolblue", url=URL, last_price=prices[-1]))
        for i, price in enumerate(prices):
            session.add(PriceHistory(product_id=product.id, user_id=1, price=price, channel="Coolblue",
                                     message_text="x", message_link=URL, source=MatchSource.SHOP,
                                     found_at=day(i).isoformat()))
        # A channel match is not a shop price
        session.add(PriceHistory(product_id=product.id, user_id=1, price=99.0, channel="deals", message_text="x",
                                 source=MatchSource.REALTIME, found_at=day(0).isoformat()))
        session.commit()
        return product.id


def test_load_series_reads_shop_prices_only(db_session_factory):
    product_id = _product_with_prices(db_session_factory, [250.0, 230.0])

    assert load_series(db_session_factory, product_id) == {"Coolblue": [(day(0), 250.0), (day(1), 230.0)]}


def _photo_replies(event):
    event.photos = []

    async def respond(text, file=None):
        (event.photos if file else event.replies).append((text, file.getvalue() if file else None))

    event.respond = respond


async def test_chart_command_sends_the_chart_with_stats(monkeypatch, db_session_factory):
    _product_with_prices(db_session_factory, [250.0, 230.0])
    monkeypatch.setattr(bot_commands.Config, "TIMEZONE", "Europe/Brussels")
    bot = registered_bot(monkeypatch, db_session_factory)
    event = conversation_event([])
    _photo_replies(event)

    await bot.bot_client.dispatch("/chart", event)

    [(caption, png)] = event.photos
    assert png.startswith(b"\x89PNG")
    assert caption.splitlines() == [
        "apple airpods pro 3",
        "Tracked since 1 Dec 2026. Cheapest price across shops:",
        t("chart_now", "en", price=230.0, shop="Coolblue"),
        t("chart_lowest", "en", price=230.0, shop="Coolblue", date="2 Dec 2026"),
        t("chart_highest", "en", price=250.0, shop="Coolblue", date="1 Dec 2026"),
        caption.splitlines()[5],  # Average: depends on the time now
        t("chart_target", "en", price=200.0),
        t("chart_lowest_recent", "en", days=90),
    ]


async def test_chart_command_without_shop_pages(monkeypatch, db_session_factory):
    with db_session_factory() as session:
        session.add(User(id=1, user_id=1, username="owner"))
        session.flush()
        session.add(Product(user_id=1, name="watched only"))
        session.commit()
    bot = registered_bot(monkeypatch, db_session_factory)
    event = conversation_event([])

    await bot.bot_client.dispatch("/chart", event)

    assert event.replies == [t("chart_no_products", "en")]
