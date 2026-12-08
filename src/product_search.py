"""
Add a product by name: search the shops, list every result with its price, and track the ticked ones together as
one product with one target price.

Buttons: "search" asks for a name, "sel:<n>" ticks or unticks the sender's n-th result, "trk" tracks the ticked
ones. A user's last search is kept in memory until their next one (lost on restart: they search again).
"""

import html
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.orm import sessionmaker
from telethon import Button, events

from command_context import CommandContext
from models import MatchSource, PriceHistory, Product, ShopLink
from price_parser import parse_target_price
from product_cards import Gate, card_buttons, target_label
from prompts import SKIP_KEYWORDS, conversation
from shop_prices import ShopPageError, fetch_price
from shop_search import SEARCHES, SearchResult, is_accessory, relevance, search
from translations import t

log = logging.getLogger(__name__)

BUTTON_PATTERN = re.compile(rb"^(?:search|sel:(\d+)|trk)$")


@dataclass
class Search:
    query: str
    results: list[SearchResult]
    ticked: set[int] = field(default_factory=set)


def preselected(query: str, results: list[SearchResult]) -> set[int]:
    """The results ticked at first: every one matching all the query's words. The user unticks other variants."""
    return {i for i, r in enumerate(results) if relevance(query, r.name) == 1 and not is_accessory(query, r.name)}


def results_text(found: Search, lang: str, failed: list[str]) -> str:
    lines = [t("search_results", lang, query=html.escape(found.query))]
    for i, result in enumerate(found.results, 1):
        price = f"€{result.price:.2f}" if result.price is not None else "€?"
        lines.append(f"{i}. <b>{price}</b> {html.escape(result.shop)}: "
                     f'<a href="{html.escape(result.url, quote=True)}">{html.escape(result.name)}</a>')
    if failed:
        lines.append(t("search_failed_shops", lang, shops=", ".join(failed)))
    return "\n".join(lines)


def results_buttons(found: Search, lang: str) -> list[list[Button]]:
    buttons = []
    for i, result in enumerate(found.results):
        mark = "✅" if i in found.ticked else "⬜"
        price = f" · €{result.price:.2f}" if result.price is not None else ""
        buttons.append(Button.inline(f"{mark} {i + 1}{price} · {result.shop}", f"sel:{i}".encode()))
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows.append([Button.inline(t("search_track_ticked", lang, count=len(found.ticked)), b"trk")])
    return rows


class ProductSearch:
    """/add and its buttons. `gate` authorizes a button's presser (None: refused)."""

    def __init__(self, bot_client, db_session_factory: sessionmaker, gate: Gate):
        self.bot_client = bot_client
        self._session_factory = db_session_factory
        self._gate = gate
        self._searches: dict[int, Search] = {}

    def register(self) -> None:
        self.bot_client.on(events.CallbackQuery(pattern=BUTTON_PATTERN))(self.on_press)

    async def search(self, event, ctx: CommandContext, query: str) -> None:
        """Search the product name in the shops and list the results, the matching ones ticked."""
        await event.respond(t("search_searching", ctx.lang, query=query, shops=", ".join(SEARCHES)))
        results, failed = await search(query)
        log.info("Search from user_id=%s: %d results, failed: %s", ctx.user_id, len(results), failed or "none")
        if not results:
            note = "\n" + t("search_failed_shops", ctx.lang, shops=", ".join(failed)) if failed else ""
            await event.respond(t("search_none", ctx.lang, query=query) + note)
            return
        found = Search(" ".join(query.split()), results, preselected(query, results))
        self._searches[ctx.user_id] = found
        await event.respond(results_text(found, ctx.lang, failed), buttons=results_buttons(found, ctx.lang),
                            parse_mode="html", link_preview=False)

    async def on_press(self, event) -> None:
        ctx = await self._gate(event)
        if ctx is None:
            return
        if event.data == b"search":
            await event.answer()
            async with conversation(event, ctx, "/add") as ask:
                query = await ask.text("add_ask_name")
            if query:
                await self.search(event, ctx, query)
            return
        found = self._searches.get(ctx.user_id)
        index = BUTTON_PATTERN.match(event.data).group(1)
        if found is None or (index is not None and int(index) >= len(found.results)):
            await event.answer(t("search_expired", ctx.lang))
            return
        if index is not None:
            found.ticked ^= {int(index)}
            await event.answer()
            await event.edit(buttons=results_buttons(found, ctx.lang))
            return
        if not found.ticked:
            await event.answer(t("search_none_ticked", ctx.lang), alert=True)
            return
        await event.answer()
        del self._searches[ctx.user_id]
        await event.edit(buttons=None)
        await self._track(event, ctx, found.query, [found.results[i] for i in sorted(found.ticked)])

    async def _track(self, event, ctx: CommandContext, query: str, picked: list[SearchResult]) -> None:
        """Read every picked page, ask one target price, and track them all as one product named after the query."""
        await event.respond(t("track_checking", ctx.lang))
        prices, failed = [], []
        for result in picked:
            try:
                prices.append(await fetch_price(result.url))
            except ShopPageError as e:
                log.warning("/add %s from user_id=%s: %s", result.url, ctx.user_id, e)
                failed.append(result.shop)
        if not prices:
            await event.respond(t("track_page_error", ctx.lang, error=", ".join(failed)))
            return
        cheapest = min(prices, key=lambda p: p.price)
        async with conversation(event, ctx, "/add") as ask:
            answer = await ask.text("add_ask_price", price=cheapest.price, shop=cheapest.shop)
        if answer is None:
            return
        target = None
        if answer.lower() not in SKIP_KEYWORDS:
            target = parse_target_price(answer)
            if target is None:
                await event.respond(t("watch_invalid_price", ctx.lang))
                return

        name = query.lower()
        now = datetime.now(timezone.utc).isoformat()
        with self._session_factory() as session:
            product = session.query(Product).filter_by(user_id=ctx.user_id, name=name).first()
            if product is None:
                product = Product(user_id=ctx.user_id, name=name)
                session.add(product)
                session.flush()
            product.target_price = target
            known = {link.url for link in session.query(ShopLink).filter_by(product_id=product.id)}
            for found in prices:
                if found.url in known:
                    continue
                known.add(found.url)
                session.add(ShopLink(product_id=product.id, user_id=ctx.user_id, shop=found.shop, url=found.url,
                                     last_price=found.price, last_checked_at=now, available=found.available))
                session.add(PriceHistory(product_id=product.id, user_id=ctx.user_id, price=found.price,
                                         channel=found.shop, message_text=found.name or name, message_link=found.url,
                                         source=MatchSource.SHOP))
            session.commit()
            product_id, target = product.id, product.target_price

        log.info("/add '%s': %d links -> product %s from user_id=%s", name, len(prices), product_id, ctx.user_id)
        shops = ", ".join(f"{p.shop} €{p.price:.2f}" for p in sorted(prices, key=lambda p: p.price))
        text = t("add_active", ctx.lang, product=name, count=len(prices), shops=shops,
                 target=target_label(target, ctx.lang))
        if failed:
            text += "\n" + t("add_failed_pages", ctx.lang, shops=", ".join(failed))
        await event.respond(text, buttons=card_buttons(product_id, ctx.lang, True, target is not None))
