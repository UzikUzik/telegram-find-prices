"""
Periodic shop price check: reads every ShopLink's page, records price changes and notifies its user.
"""

import asyncio
import logging
import random
from datetime import datetime, timezone

from sqlalchemy.orm import sessionmaker
from telethon import TelegramClient

from models import AlertMode, MatchSource, PriceHistory, Product, ShopLink, User
from price_chart import RECENT_DAYS, load_series, price_stats
from product_cards import notification_buttons
from shop_prices import ShopPageError, ShopPrice, fetch_price
from translations import DEFAULT_LANGUAGE, t

log = logging.getLogger(__name__)


_MIN_DROP = {AlertMode.DROP_5: 0.05, AlertMode.DROP_10: 0.10}


def should_notify(new_price: float, last_price: float | None, target_price: float | None,
                  mode: str = AlertMode.DROP, recent_low: bool = False) -> bool:
    """A changed price is worth a notification when it reaches the target, or, without a target, when it drops as
    the product's alert mode asks: by any amount, by 5 or 10%, or to the lowest price of the last 90 days."""
    if last_price is not None and new_price == last_price:
        return False
    if target_price is not None:
        # Once at or below target, notify again only when it drops further
        return new_price <= target_price and (last_price is None or new_price < last_price or last_price > target_price)
    if last_price is None or new_price >= last_price:
        return False
    if mode == AlertMode.LOW:
        return recent_low
    return (last_price - new_price) / last_price >= _MIN_DROP.get(mode, 0.0) - 1e-9


class ShopPriceChecker:
    """Checks every shop link every `interval_minutes`, one page at a time with a short random pause between pages."""

    def __init__(self, bot_client: TelegramClient, db_session_factory: sessionmaker, interval_minutes: int = 180,
                 pause_seconds: tuple[float, float] = (5, 15)):
        self.bot_client = bot_client
        self._session_factory = db_session_factory
        self.interval_minutes = interval_minutes
        self.pause_seconds = pause_seconds
        self._task = None

    def start(self):
        self._task = asyncio.ensure_future(self._loop())
        log.info("Shop price checker started (every %d minutes)", self.interval_minutes)

    async def _loop(self):
        while True:
            try:
                await self.check_all()
            except Exception:
                log.exception("Shop price check failed")
            await asyncio.sleep(self.interval_minutes * 60)

    async def check_all(self) -> None:
        with self._session_factory() as session:
            link_ids = [row.id for row in session.query(ShopLink.id).all()]
        for i, link_id in enumerate(link_ids):
            if i:
                await asyncio.sleep(random.uniform(*self.pause_seconds))
            await self.check_link(link_id)

    async def check_link(self, link_id: int) -> ShopPrice | None:
        """Check one link now; returns what the page shows, or None when it could not be read."""
        with self._session_factory() as session:
            link = session.get(ShopLink, link_id)
            if link is None:
                return None
            url = link.url
        now = datetime.now(timezone.utc).isoformat()
        try:
            found = await fetch_price(url)
        except ShopPageError as e:
            log.warning("Shop link %s (%s): %s", link_id, url, e)
            with self._session_factory() as session:
                if link := session.get(ShopLink, link_id):
                    link.last_checked_at, link.last_error = now, str(e)
                    session.commit()
            return None
        await self.record(link_id, found, now)
        return found

    async def record(self, link_id: int, found: ShopPrice, now: str) -> None:
        """Store the price read for a link; a changed price goes to the history and may notify the user."""
        with self._session_factory() as session:
            link = session.get(ShopLink, link_id)
            product = session.get(Product, link.product_id) if link else None
            if link is None or product is None:
                return
            last_price, was_available = link.last_price, link.available
            link.last_price, link.last_checked_at, link.last_error = found.price, now, None
            link.available = found.available
            if found.price != last_price:
                session.add(PriceHistory(
                    product_id=product.id, user_id=link.user_id, price=found.price, channel=link.shop,
                    message_text=found.name or product.name, message_link=link.url, source=MatchSource.SHOP,
                ))
            session.commit()
            dropped = last_price is not None and found.price < last_price
            recent_low = dropped and self._recent_low(product.id, found.price)
            notify = should_notify(found.price, last_price, product.target_price, product.alert_mode, recent_low)
            back_in_stock = was_available is False and found.available is True
            user = session.get(User, link.user_id) if notify or back_in_stock else None
            if user is None or user.paused:
                return
            lang = user.lang_code or DEFAULT_LANGUAGE
            fields = dict(product=product.name, shop=link.shop, price=found.price, old_price=last_price or 0.0,
                          url=link.url, percent=round(100 * (1 - found.price / last_price)) if dropped else 0)
            if back_in_stock:
                text = t("shop_back_in_stock", lang, **fields)
            else:
                text = t("shop_price_drop" if dropped else "shop_price_target", lang, **fields)
            if recent_low and (notify or back_in_stock):
                text += "\n" + t("shop_recent_low", lang, days=RECENT_DAYS)
            uid, product_id = user.user_id, product.id
        try:
            await self.bot_client.send_message(uid, text, link_preview=False,
                                               buttons=notification_buttons(product_id, lang))
            log.info("Shop price notification sent to user_id=%s (link %s, %.2f)", uid, link_id, found.price)
        except Exception as e:
            log.error("Error sending shop price notification to %s: %s", uid, e)

    def _recent_low(self, product_id: int, price: float) -> bool:
        """Whether a shop's new price makes the product's cheapest price the lowest of the last RECENT_DAYS."""
        stats = price_stats(load_series(self._session_factory, product_id), datetime.now(timezone.utc))
        return stats is not None and stats.lowest_recent and stats.now.price == price
