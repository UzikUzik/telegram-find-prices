"""
Inline-button UI for tracked products: the product list as buttons, and a card per product with its shop prices
and buttons to see the chart, check now, set the target price or remove it.

Button data is "prod:<action>[:<product id>]". Every press is authorized like a command, and a product is only
shown or changed for the user who owns it.
"""

import html
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy.orm import sessionmaker
from telethon import Button, events

from command_context import CommandContext
from models import AlertMode, Product, ShopLink
from price_parser import parse_target_price
from prompts import SKIP_KEYWORDS, conversation
from translations import t

log = logging.getLogger(__name__)


class Action(StrEnum):
    LIST = "list"
    OPEN = "open"  # The card in place of the pressed list
    CARD = "card"  # The card as a new message: under an alert, which stays readable
    CHART = "chart"
    CHECK = "check"
    TARGET = "target"
    ALERTS = "alerts"  # Next alert mode, in place
    REMOVE = "del"
    REMOVE_CONFIRMED = "delok"


BUTTON_PATTERN = re.compile(rf"^prod:({'|'.join(Action)})(?::(\d+))?$".encode())

_MAX_LABEL = 40


def data(action: Action, product_id: int | None = None) -> bytes:
    return f"prod:{action}".encode() + (f":{product_id}".encode() if product_id is not None else b"")


def product_list_buttons(products: list[Product]) -> list[list[Button]]:
    """One button per product, opening its card."""
    return [[Button.inline(_short(p.name), data(Action.OPEN, p.id))] for p in products]


def card_buttons(product_id: int, lang: str, has_links: bool, has_target: bool = False) -> list[list[Button]]:
    rows = []
    if has_links:
        rows.append([Button.inline(t("button_chart", lang), data(Action.CHART, product_id)),
                     Button.inline(t("button_check", lang), data(Action.CHECK, product_id))])
    rows.append([Button.inline(t("button_target", lang), data(Action.TARGET, product_id))]
                + ([] if has_target else [Button.inline(t("button_alerts", lang), data(Action.ALERTS, product_id))]))
    rows.append([Button.inline(t("button_remove", lang), data(Action.REMOVE, product_id))])
    rows.append([Button.inline(t("button_back", lang), data(Action.LIST))])
    return rows


def notification_buttons(product_id: int, lang: str) -> list[list[Button]]:
    """Under a price alert: the chart and the product's card."""
    return [[Button.inline(t("button_chart", lang), data(Action.CHART, product_id)),
             Button.inline(t("button_open", lang), data(Action.CARD, product_id))]]


def target_label(target_price: float | None, lang: str) -> str:
    return f"≤{target_price:.2f}" if target_price else t("any_price", lang)


def list_text(products: list[Product], links: list[ShopLink], lang: str) -> str:
    lines = []
    for i, p in enumerate(products, 1):
        lines.append(f"{i}. {p.name} ({target_label(p.target_price, lang)})")
        own = sorted((link for link in links if link.product_id == p.id),
                     key=lambda link: (link.last_price is None, link.last_price or 0))
        for link in own:
            price = f"{link.last_price:.2f}" if link.last_price is not None else t("no_price", lang)
            error = t("shop_link_error", lang) if link.last_error else ""
            lines.append(f"    {price} {link.shop}{error}")
    return t("your_products", lang, products="\n".join(lines)) + "\n\n" + t("products_tap", lang)


def _short(name: str) -> str:
    return name if len(name) <= _MAX_LABEL else name[:_MAX_LABEL - 1] + "…"


def _ago(value: str | None, now: datetime, lang: str) -> str:
    if not value:
        return t("never", lang)
    at = datetime.fromisoformat(value)
    minutes = int((now - (at if at.tzinfo else at.replace(tzinfo=timezone.utc))).total_seconds() // 60)
    if minutes < 60:
        return t("minutes_ago", lang, n=max(minutes, 0))
    if minutes < 48 * 60:
        return t("hours_ago", lang, n=minutes // 60)
    return t("days_ago", lang, n=minutes // (24 * 60))


def card_text(product: Product, links: list[ShopLink], lang: str, now: datetime) -> str:
    """The product's card, in HTML: target, then each shop's last price, cheapest first, linked to its page."""
    target = (t("card_target", lang, price=product.target_price) if product.target_price is not None
              else t("card_no_target", lang, mode=t(f"alert_mode_{product.alert_mode or AlertMode.DROP}", lang)))
    lines = [f"<b>{html.escape(product.name)}</b>", target, ""]
    priced = sorted(links, key=lambda link: (link.last_price is None, link.last_price or 0, link.shop))
    for i, link in enumerate(priced):
        shop = f'<a href="{html.escape(link.url, quote=True)}">{html.escape(link.shop)}</a>'
        price = f"€{link.last_price:.2f}" if link.last_price is not None else t("no_price", lang)
        mark = " ⭐" if i == 0 and link.last_price is not None and len(priced) > 1 else ""
        error = " ⚠️" + t("shop_link_error", lang) if link.last_error else ""
        stock = t("card_out_of_stock", lang) if link.available is False else ""
        lines.append(f"{shop}: {price}{mark}{html.escape(stock + error)}")
    if links:
        last = max((link.last_checked_at for link in links if link.last_checked_at), default=None)
        lines += ["", t("card_checked", lang, ago=_ago(last, now, lang))]
    else:
        lines.append(t("card_no_links", lang))
    return "\n".join(lines)


Gate = Callable[[events.CallbackQuery.Event], Awaitable[CommandContext | None]]
SendChart = Callable[[events.CallbackQuery.Event, str, Product], Awaitable[None]]
CheckLink = Callable[[int], Awaitable[object]]


class ProductCards:
    """Handles the product buttons. `gate` authorizes the presser (None: refused), `send_chart` replies with a
    product's chart, `check_link` reads a shop link's page now (ShopPriceChecker.check_link)."""

    def __init__(self, bot_client, db_session_factory: sessionmaker, gate: Gate, send_chart: SendChart,
                 check_link: CheckLink):
        self.bot_client = bot_client
        self._session_factory = db_session_factory
        self._gate = gate
        self._send_chart = send_chart
        self._check_link = check_link

    def register(self) -> None:
        self.bot_client.on(events.CallbackQuery(pattern=BUTTON_PATTERN))(self.on_press)

    def products(self, user_id: int) -> list[Product]:
        with self._session_factory() as session:
            return session.query(Product).filter_by(user_id=user_id).order_by(Product.id).all()

    async def send_list(self, event, ctx: CommandContext, edit: bool = False) -> None:
        """The user's products, each shop's last price cheapest first, and a button per product; `edit` replaces
        the pressed message instead of sending a new one."""
        products = self.products(ctx.user_id)
        with self._session_factory() as session:
            links = session.query(ShopLink).filter(ShopLink.user_id == ctx.user_id).all()
        text = list_text(products, links, ctx.lang) if products else t("no_products", ctx.lang)
        buttons = product_list_buttons(products) or None
        if edit:
            await event.edit(text, buttons=buttons)
        else:
            await event.respond(text, buttons=buttons)

    def _own_product(self, user_id: int, product_id: int) -> tuple[Product, list[ShopLink]] | None:
        with self._session_factory() as session:
            product = session.get(Product, product_id)
            if product is None or product.user_id != user_id:
                return None
            links = session.query(ShopLink).filter_by(product_id=product_id).all()
            return product, links

    async def _show_card(self, event, ctx: CommandContext, product_id: int, edit: bool) -> None:
        found = self._own_product(ctx.user_id, product_id)
        if found is None:
            await event.answer(t("product_gone", ctx.lang))
            return
        product, links = found
        text = card_text(product, links, ctx.lang, datetime.now(timezone.utc))
        buttons = card_buttons(product.id, ctx.lang, bool(links), product.target_price is not None)
        if edit:
            await event.edit(text, buttons=buttons, parse_mode="html", link_preview=False)
        else:
            await event.respond(text, buttons=buttons, parse_mode="html", link_preview=False)

    async def on_press(self, event) -> None:
        ctx = await self._gate(event)
        if ctx is None:
            return
        action, product_id = BUTTON_PATTERN.match(event.data).groups()
        action = Action(action.decode())
        product_id = int(product_id) if product_id else None
        if action is Action.LIST:
            await event.answer()
            await self.send_list(event, ctx, edit=True)
            return
        if product_id is None or self._own_product(ctx.user_id, product_id) is None:
            await event.answer(t("product_gone", ctx.lang))
            return
        log.info("Product button %s %s from user_id=%s", action, product_id, ctx.user_id)
        if action in (Action.OPEN, Action.CARD):
            await event.answer()
            await self._show_card(event, ctx, product_id, edit=action is Action.OPEN)
        elif action is Action.CHART:
            await event.answer(t("chart_drawing", ctx.lang))
            product, _ = self._own_product(ctx.user_id, product_id)
            await self._send_chart(event, ctx.lang, product)
        elif action is Action.CHECK:
            await event.answer(t("checking_now", ctx.lang))
            await self._check_now(product_id)
            await self._show_card(event, ctx, product_id, edit=True)
        elif action is Action.TARGET:
            await event.answer()
            await self._ask_target(event, ctx, product_id)
        elif action is Action.ALERTS:
            modes = list(AlertMode)
            with self._session_factory() as session:
                product = session.get(Product, product_id)
                current = modes.index(product.alert_mode) if product.alert_mode in modes else 0
                product.alert_mode = modes[(current + 1) % len(modes)]
                session.commit()
                mode = product.alert_mode
            await event.answer(t(f"alert_mode_{mode}", ctx.lang))
            await self._show_card(event, ctx, product_id, edit=True)
        elif action is Action.REMOVE:
            await event.answer()
            product, _ = self._own_product(ctx.user_id, product_id)
            await event.edit(t("remove_confirm", ctx.lang, product=product.name), buttons=[[
                Button.inline(t("button_remove_yes", ctx.lang), data(Action.REMOVE_CONFIRMED, product_id)),
                Button.inline(t("button_cancel", ctx.lang), data(Action.OPEN, product_id))]])
        elif action is Action.REMOVE_CONFIRMED:
            await event.answer()
            with self._session_factory() as session:
                product = session.get(Product, product_id)
                name = product.name
                session.delete(product)
                session.commit()
            await event.edit(t("unwatched", ctx.lang, product=name), buttons=[[
                Button.inline(t("button_back", ctx.lang), data(Action.LIST))]])

    async def _check_now(self, product_id: int) -> None:
        with self._session_factory() as session:
            link_ids = [row.id for row in session.query(ShopLink.id).filter_by(product_id=product_id)]
        for link_id in link_ids:
            await self._check_link(link_id)

    async def _ask_target(self, event, ctx: CommandContext, product_id: int) -> None:
        async with conversation(event, ctx, "/list_products") as ask:
            answer = await ask.text("target_ask")
        if answer is None:
            return
        if answer.lower() in SKIP_KEYWORDS:
            target = None
        else:
            target = parse_target_price(answer)
            if target is None:
                await event.respond(t("watch_invalid_price", ctx.lang))
                return
        with self._session_factory() as session:
            product = session.get(Product, product_id)
            if product is None or product.user_id != ctx.user_id:
                await event.respond(t("product_gone", ctx.lang))
                return
            product.target_price = target
            session.commit()
        log.info("Target of product %s set to %s by user_id=%s", product_id, target, ctx.user_id)
        await self._show_card(event, ctx, product_id, edit=False)

