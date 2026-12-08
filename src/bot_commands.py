"""
Bot command handlers for Telegram bot interactions.
"""

import asyncio
import io
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone, tzinfo
from enum import StrEnum
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import sessionmaker
from telethon import Button, TelegramClient, events
from telethon.errors import RPCError
from telethon.tl.functions.bots import SetBotCommandsRequest
from telethon.tl.types import BotCommand, BotCommandScopeUsers

from amazon import first_product_link, slug_keywords, urls_in_text
from channel_changes import ChannelChanges, Decision, request_label
from channel_folder import ChannelFolder, MonitoredChannels
from channel_requests import ChannelRequests
from client_commands import ClientCommands
from command_context import CommandContext
from config import Config, is_authorized
from match_recorder import has_keywords
from models import (
    Channel,
    ChannelInfo,
    ChannelRequestAction,
    MatchSource,
    PriceHistory,
    Product,
    ShopLink,
    User,
)
from price_chart import RECENT_DAYS, PriceStats, load_series, price_stats, render_chart
from price_parser import parse_target_price
from product_cards import Action, ProductCards, card_buttons, target_label
from product_cards import data as button_data
from prompts import NO_KEYWORDS, SKIP_KEYWORDS, YES_KEYWORDS, conversation
from shop_checker import ShopPriceChecker
from shop_prices import SHOPS, ShopPageError, fetch_price, first_shop_url
from shop_search import search
from translations import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, t

log = logging.getLogger(__name__)

# Data of the search buttons: "search" asks for a product name, "pick:<n>" tracks the sender's n-th result
_SEARCH_BUTTON = re.compile(rb"^(?:search|pick:(\d+))$")
_MAX_RESULT_LABEL = 60

# Data of the Approve/Reject buttons of a Channel request: "<decision>:<request id>"
_REQUEST_BUTTON = re.compile(rf"^({'|'.join(Decision)}):(\d+)$".encode())


# Commands that need the user client (channel monitoring), /watch included: it matches channel posts only.
# Not registered when it is off
CHANNEL_COMMANDS = {"add_channel", "list_channels", "requests", "remove_channel", "watch"}

_CHANNEL_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]{3,31}$")
_INVITE_HASH_RE = re.compile(r"^[a-zA-Z0-9_-]+$")

_CHANNEL_PREFIXES = (
    "https://t.me/",
    "http://t.me/",
    "https://telegram.me/",
    "http://telegram.me/",
    "t.me/",
    "telegram.me/",
    "tg://resolve?domain=",
)


class ChannelRef(StrEnum):
    USERNAME = "username"
    INVITE = "invite"
    INVALID_USERNAME = "invalid_username"
    INVALID_INVITE = "invalid_invite"


def parse_channel_ref(text: str) -> tuple[ChannelRef, str | None]:
    """Parse a user-supplied channel reference into (kind, username or invite hash); value None if invalid."""
    ref = text.strip()
    for prefix in _CHANNEL_PREFIXES:
        if ref.startswith(prefix):
            ref = ref[len(prefix):]
            break
    ref = ref.removeprefix("@").strip()

    invite_hash = None
    if ref.startswith("+"):
        invite_hash = ref[1:]
    elif ref.startswith("joinchat/"):
        invite_hash = ref[len("joinchat/"):]
    if invite_hash:
        if _INVITE_HASH_RE.fullmatch(invite_hash):
            return ChannelRef.INVITE, invite_hash
        return ChannelRef.INVALID_INVITE, None
    if _CHANNEL_RE.fullmatch(ref):
        return ChannelRef.USERNAME, ref
    return ChannelRef.INVALID_USERNAME, None


def _command_argument(event) -> str:
    """The text after the command ('/watch <link>'): it answers the command's first question. '' if none."""
    parts = (event.raw_text or "").split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


def chart_caption(product: Product, stats: PriceStats, tz: tzinfo, lang: str) -> str:
    """Keepa-style summary of the cheapest price across shops."""
    def day(at: datetime) -> str:
        return at.astimezone(tz).strftime("%-d %b %Y")

    lines = [
        t("chart_title", lang, product=product.name, since=day(stats.since)),
        t("chart_now", lang, price=stats.now.price, shop=stats.now.shop),
        t("chart_lowest", lang, price=stats.lowest.price, shop=stats.lowest.shop, date=day(stats.lowest.at)),
        t("chart_highest", lang, price=stats.highest.price, shop=stats.highest.shop, date=day(stats.highest.at)),
        t("chart_average", lang, price=stats.average),
    ]
    if product.target_price is not None:
        lines.append(t("chart_target", lang, price=product.target_price))
    if stats.lowest_recent:
        lines.append(t("chart_lowest_recent", lang, days=RECENT_DAYS))
    return "\n".join(lines)


CommandFlow = Callable[[events.NewMessage.Event, CommandContext], Awaitable[None]]


class BotCommands:
    """Telegram bot command handlers."""

    def __init__(
        self,
        bot_client: TelegramClient,
        client_commands: ClientCommands | None,
        db_session_factory: sessionmaker,
        channel_folder: ChannelFolder | None = None,
    ):
        self.bot_client = bot_client
        self.channel_folder = channel_folder
        self.client_commands = client_commands
        self._session_factory = db_session_factory
        self.channel_requests = ChannelRequests(db_session_factory)
        self.channel_changes = ChannelChanges(bot_client, client_commands, MonitoredChannels(client_commands, channel_folder),
                                              self.channel_requests, db_session_factory)
        if channel_folder:
            # A channel the owner moves in or out of the folder by hand answers the requests for it
            channel_folder.on_changed = self.channel_changes.answer_requests
        self._search_results: dict[int, list] = {}  # user id -> their last search's results, for the pick buttons
        self._allowed_users = Config.ALLOWED_USERS
        self._allow_all = Config.ALLOW_ALL_USERS

    def _is_authorized(self, user_id: int | None) -> bool:
        return is_authorized(user_id, self._allowed_users, self._allow_all)

    async def _owner_pressing(self, event) -> CommandContext | None:
        """The owner who pressed a request button, or None after refusing (and logging) anyone else.

        Checked when it runs: the owner is whoever the account is now.
        """
        sender = await self._identify(event)
        if sender is None or sender.user_id != await self.client_commands.owner_id():
            log.warning("Channel request button pressed by user_id=%s, not the owner: refused", event.sender_id)
            await event.answer(t("owner_only_button", sender.lang if sender else DEFAULT_LANGUAGE))
            return None
        return sender

    async def _reject(self, event, owner: CommandContext, request_id: int) -> None:
        request = self.channel_requests.get(request_id)
        if request is None:
            await event.respond(t("request_already_decided", owner.lang))
            return
        label = request_label(request, owner.lang)
        # Cancelled or timed out: the request stays pending
        async with conversation(event, owner, "/requests") as ask:
            while not (reason := await ask.text("reject_reason_prompt", channel=label)):
                if reason is None:
                    return
                await event.respond(t("reject_reason_required", owner.lang))
        if not await self._still_owner(event, owner, "owner_only_button"):
            return
        if not await self.channel_changes.reject(request, label, reason):
            # Approved while the owner was typing the reason
            await event.respond(t("request_already_decided", owner.lang))
            return
        await event.respond(t("request_rejected", owner.lang, channel=label))

    async def _still_owner(self, event, ctx: CommandContext, refusal_key: str) -> bool:
        """Whether the owner who started a conversation is still the owner once it ends; refused and logged if not."""
        if ctx.user_id == await self.client_commands.owner_id():
            return True
        log.warning("user_id=%s is no longer the owner when the conversation ends: refused", ctx.user_id)
        await event.respond(t(refusal_key, ctx.lang))
        return False

    async def _owner_or_requester(self, event, ctx: CommandContext) -> bool | None:
        """Whether the sender changes channels as the owner (True) or by request (False); None after telling them
        they can do neither: without a Channel folder only the owner changes channels."""
        is_owner = ctx.user_id == await self.client_commands.owner_id()
        if not is_owner and not self.channel_folder:
            await event.respond(t("channels_owner_only", ctx.lang))
            return None
        return is_owner

    @staticmethod
    async def _identify(event: events.NewMessage.Event) -> Optional[CommandContext]:
        """The sender as a user, or None when it is not one: no id, or a channel's negative id (anonymous
        admins, linked channels). The username is optional: many accounts have none."""
        user_id: Optional[int] = getattr(event, "sender_id", None)
        if user_id is None or user_id <= 0:
            return None
        return CommandContext.from_sender(user_id, await event.get_sender())

    def _register(self, sender: CommandContext) -> None:
        """Store an authorized sender, or bring their username and language up to date."""
        with self._session_factory() as session:
            user = session.get(User, sender.user_id)
            if user is None:
                session.add(User(id=sender.user_id, user_id=sender.user_id, username=sender.username, lang_code=sender.lang))
            else:
                user.username, user.lang_code = sender.username, sender.lang
            session.commit()

    def _gate(self, flow: CommandFlow) -> Callable[[events.NewMessage.Event], Awaitable[None]]:
        """Wrap a command flow: resolve, authorize and register the sender, then run the flow with its context."""

        async def handler(event) -> None:
            sender = await self._identify(event)
            if sender is None:
                await event.respond(t("users_only", DEFAULT_LANGUAGE))
                return
            if not self._is_authorized(sender.user_id):
                # Strangers are never written to the DB: the log is how the owner learns an ID to allow.
                # The message text is left out: it may hold a link or an invite hash.
                log.warning("Rejected sender user_id=%s (%s)", sender.user_id,
                            f"@{sender.username}" if sender.username else "no username")
                await event.respond(t("not_authorized", sender.lang))
                return
            self._register(sender)
            await flow(event, sender)

        return handler

    async def _button_gate(self, event) -> CommandContext | None:
        """The authorized user who pressed a button, registered like a command's sender; None after refusing."""
        sender = await self._identify(event)
        if sender is None or not self._is_authorized(sender.user_id):
            log.warning("Product button pressed by unauthorized user_id=%s: refused", event.sender_id)
            await event.answer(t("not_authorized", sender.lang if sender else DEFAULT_LANGUAGE))
            return None
        self._register(sender)
        return sender

    def _command(self, name: str) -> Callable[[CommandFlow], CommandFlow]:
        """Register a flow for /name behind the gate."""

        def register(flow: CommandFlow) -> CommandFlow:
            if name in CHANNEL_COMMANDS and self.client_commands is None:
                return flow  # Channel monitoring off: no user client to read channels with
            self._command_names.append(name)
            pattern = rf"^/{name}{self._addressed_to_me}(?:\s|$)"
            self.bot_client.on(events.NewMessage(pattern=pattern))(self._gate(flow))
            return flow

        return register

    async def _search(self, event, ctx: CommandContext, query: str) -> None:
        """Search the product name in the shops and offer the results as buttons."""
        await event.respond(t("search_searching", ctx.lang, query=query))
        results, failed = await search(query)
        log.info("Search from user_id=%s: %d results, failed: %s", ctx.user_id, len(results), failed or "none")
        failed_note = "\n" + t("search_failed_shops", ctx.lang, shops=", ".join(failed)) if failed else ""
        if not results:
            await event.respond(t("search_none", ctx.lang, query=query) + failed_note)
            return
        self._search_results[ctx.user_id] = results
        buttons = []
        for i, result in enumerate(results):
            price = f" · €{result.price:.2f}" if result.price is not None else ""
            label = f"{result.shop} · {result.name}"
            label = (label if len(label) <= _MAX_RESULT_LABEL else label[:_MAX_RESULT_LABEL - 1] + "…") + price
            buttons.append([Button.inline(label, f"pick:{i}".encode())])
        await event.respond(t("search_results", ctx.lang, query=query) + failed_note, buttons=buttons)

    async def _search_button(self, event) -> None:
        ctx = await self._button_gate(event)
        if ctx is None:
            return
        index = _SEARCH_BUTTON.match(event.data).group(1)
        if index is None:
            await event.answer()
            async with conversation(event, ctx, "/add") as ask:
                query = await ask.text("add_ask_name")
            if query:
                await self._search(event, ctx, query)
            return
        results = self._search_results.get(ctx.user_id, [])
        if int(index) >= len(results):
            await event.answer(t("search_expired", ctx.lang))
            return
        await event.answer()
        result = results[int(index)]
        log.info("Search result picked by user_id=%s: %s", ctx.user_id, result.url)
        async with conversation(event, ctx, "/add") as ask:
            await self._track_url(event, ctx, ask, result.url)

    async def _track_url(self, event, ctx: CommandContext, ask, url: str) -> None:
        """Track a supported shop's product page: read it, attach it to a new or existing product, ask a target."""
        await event.respond(t("track_checking", ctx.lang))
        try:
            found = await fetch_price(url)
        except ShopPageError as e:
            log.warning("/track %s from user_id=%s: %s", url, ctx.user_id, e)
            await event.respond(t("track_page_error", ctx.lang, error=str(e)))
            return

        page_name = (found.name or url.rstrip("/").rsplit("/", 1)[-1]).lower()
        with self._session_factory() as session:
            products = session.query(Product).filter_by(user_id=ctx.user_id).order_by(Product.id).all()
            choices = [(p.name, p.id) for p in products if p.name != page_name]
            same_name = next((p.id for p in products if p.name == page_name), None)

        product_id = same_name
        if product_id is None and choices:
            # Same product in another shop: one product, several links, compared in /list_products
            product_id = await ask.pick("track_pick_product",
                                        [(t("track_new_product", ctx.lang, name=page_name), 0)] + choices)
            if product_id is None:
                return

        target_price = None
        if not product_id:
            price_text = await ask.text("track_ask_price", price=found.price)
            if price_text is None:
                return
            if price_text.lower() not in SKIP_KEYWORDS:
                target_price = parse_target_price(price_text)
                if target_price is None:
                    await event.respond(t("watch_invalid_price", ctx.lang))
                    return

        with self._session_factory() as session:
            if not product_id:
                product = Product(user_id=ctx.user_id, name=page_name, target_price=target_price)
                session.add(product)
                session.flush()
                product_id = product.id
            product = session.get(Product, product_id)
            if session.query(ShopLink).filter_by(product_id=product_id, url=url).first():
                await event.respond(t("track_already", ctx.lang, product=product.name, shop=found.shop))
                return
            session.add(ShopLink(product_id=product_id, user_id=ctx.user_id, shop=found.shop, url=url,
                                 last_price=found.price,
                                 last_checked_at=datetime.now(timezone.utc).isoformat()))
            session.add(PriceHistory(product_id=product_id, user_id=ctx.user_id, price=found.price,
                                     channel=found.shop, message_text=found.name or product.name,
                                     message_link=url, source=MatchSource.SHOP))
            session.commit()
            name, target = product.name, product.target_price

        log.info("/track %s (%s %.2f) -> product %s from user_id=%s", url, found.shop, found.price, product_id, ctx.user_id)
        await event.respond(t("track_active", ctx.lang, product=name, shop=found.shop, price=found.price,
                              target=target_label(target, ctx.lang)),
                            buttons=card_buttons(product_id, ctx.lang, has_links=True, has_target=target is not None))

    async def send_chart(self, event, lang: str, product: Product) -> None:
        """Reply with the product's price chart and its statistics as the caption."""
        series = load_series(self._session_factory, product.id)
        now = datetime.now(timezone.utc)
        stats = price_stats(series, now)
        if stats is None:
            await event.respond(t("chart_empty", lang, product=product.name))
            return
        tz = ZoneInfo(Config.TIMEZONE)
        png = await asyncio.to_thread(render_chart, product.name, series, now, product.target_price, tz)
        photo = io.BytesIO(png)
        photo.name = "chart.png"
        await event.respond(chart_caption(product, stats, tz, lang), file=photo)

    async def publish_commands(self) -> None:
        """Set the command menu users see in private chats to the registered commands, in every language.

        Replaces the list pasted in BotFather; a failure is logged, the bot runs without an up-to-date menu.
        """
        for lang in SUPPORTED_LANGUAGES:
            commands = [BotCommand(name, t(f"command_{name}", lang)) for name in self._command_names]
            try:
                # lang_code "": the menu for every language without its own
                await self.bot_client(SetBotCommandsRequest(
                    BotCommandScopeUsers(), "" if lang == DEFAULT_LANGUAGE else lang, commands))
            except RPCError as e:
                log.error("Command list not published for language '%s': %s", lang, e)

    def register_commands(self, bot_username: str = "") -> None:
        """Register all bot command handlers; also as /name@bot_username, the form group chats send."""
        self._command_names: list[str] = []
        # Telegram usernames are case-insensitive; a command for another bot matches nothing
        self._addressed_to_me = rf"(?i:@{re.escape(bot_username)})?" if bot_username else ""
        self.product_cards = ProductCards(self.bot_client, self._session_factory, self._button_gate, self.send_chart,
                                          ShopPriceChecker(self.bot_client, self._session_factory).check_link)
        self.product_cards.register()
        self.bot_client.on(events.CallbackQuery(pattern=_SEARCH_BUTTON))(self._search_button)

        @self._command("start")
        async def start_command(event, ctx):

            log.info("/start from id=%s username=%s first_name=%s", ctx.user_id, ctx.username, ctx.first_name)
            welcome = "welcome" if self.client_commands is not None else "welcome_shops"
            await event.respond(t(welcome, ctx.lang, name=ctx.display_name),
                                buttons=[[Button.inline(t("button_add_by_name", ctx.lang), b"search"),
                                          Button.inline(t("button_my_products", ctx.lang), button_data(Action.LIST))]])
            # The owner's /start reads the Channel folder now, not at the next poll
            if self.channel_folder and ctx.user_id == await self.client_commands.owner_id():
                count = await self.channel_folder.sync()
                if count is not None:
                    await event.respond(t("folder_channels_monitored", ctx.lang,
                                          folder=self.channel_folder.folder_name, count=count))

        @self._command("add_channel")
        async def add_channel_command(event, ctx):
            is_owner = await self._owner_or_requester(event, ctx)
            if is_owner is None:
                return

            async with conversation(event, ctx, "/add_channel") as ask:
                channel_identifier = await ask.text("add_channel_prompt", given=_command_argument(event))
            if channel_identifier is None:
                return

            kind, value = parse_channel_ref(channel_identifier)
            if kind is ChannelRef.INVALID_INVITE:
                await event.respond(t("invalid_invite_link", ctx.lang))
                return
            if kind is ChannelRef.INVALID_USERNAME:
                await event.respond(t("invalid_channel_id", ctx.lang))
                return
            identifier, invite_hash = (None, value) if kind is ChannelRef.INVITE else (value, None)
            # The invite hash grants channel access: never log it in full
            log.info("/add_channel '%s' from user_id=%s", identifier or f"invite {value[:4]}…", ctx.user_id)
            if is_owner:
                if await self._still_owner(event, ctx, "channels_owner_only"):
                    await self.channel_changes.add(event, ctx, identifier or "", invite_hash)
                return
            channel = ChannelInfo(identifier, None)
            if invite_hash:
                channel = await self.client_commands.check_invite(invite_hash)
                if channel is None:
                    await event.respond(t("invalid_invite_link", ctx.lang))
                    return
            if channel.identifier and (monitored := self.client_commands.find_channel(channel.identifier)):
                await event.respond(t("channel_already_monitored", ctx.lang, channel=monitored.label))
                return
            await self.channel_changes.file(event, ctx, ChannelRequestAction.ADD, channel, invite_hash)

        async def request_button(event):
            sender = await self._owner_pressing(event)
            if sender is None:
                return
            await event.answer()
            decision, request_id = _REQUEST_BUTTON.match(event.data).groups()
            if Decision(decision.decode()) == Decision.APPROVE:
                await self.channel_changes.approve(event, sender, int(request_id))
            else:
                await self._reject(event, sender, int(request_id))

        if self.client_commands is not None:
            self.bot_client.on(events.CallbackQuery(pattern=_REQUEST_BUTTON))(request_button)

        @self._command("list_channels")
        async def list_channels_command(event, ctx):

            channels = self.client_commands.list_channels()
            text = t("monitored_channels", ctx.lang, channels="\n".join(channels)) if channels else t("no_channels", ctx.lang)
            if requests := self.channel_requests.pending(ctx.user_id):
                lines = [t(f"pending_line_{r.action}", ctx.lang, channel=request_label(r, ctx.lang)) for r in requests]
                text += t("your_pending_requests", ctx.lang, requests="\n".join(lines))
            await event.respond(text)

        @self._command("requests")
        async def requests_command(event, ctx):
            if ctx.user_id != await self.client_commands.owner_id():
                await event.respond(t("channels_owner_only", ctx.lang))
                return
            requests = self.channel_requests.pending()
            if not requests:
                await event.respond(t("no_requests", ctx.lang))
            for request in requests:
                await self.channel_changes.send_request(ctx.user_id, ctx.lang, request)

        @self._command("remove_channel")
        async def remove_channel_command(event, ctx):
            is_owner = await self._owner_or_requester(event, ctx)
            if is_owner is None:
                return
            channels = [(c.label, c) for c in self.client_commands.monitored_channels()]
            if not channels:
                await event.respond(t("no_channels", ctx.lang))
                return

            async with conversation(event, ctx, "/remove_channel") as ask:
                chosen = await ask.pick("remove_channel_prompt", channels)
            if chosen is None:
                return
            log.info("/remove_channel '%s' from user_id=%s", chosen.identifier, ctx.user_id)
            if is_owner:
                if await self._still_owner(event, ctx, "channels_owner_only"):
                    await self.channel_changes.remove(event, ctx, chosen.identifier)
            else:
                await self.channel_changes.file(event, ctx, ChannelRequestAction.REMOVE, chosen)

        @self._command("watch")
        async def watch_command(event, ctx):

            async with conversation(event, ctx, "/watch") as ask:
                product_name = await ask.text("watch_ask_product", given=_command_argument(event))
                if product_name is None:
                    return

                asin = None
                if link := await first_product_link(product_name):
                    asin, url = link
                    suggested = slug_keywords(url)
                    if suggested:
                        keywords = await ask.text("watch_asin_keywords", asin=asin, keywords=suggested)
                    else:
                        keywords = await ask.text("watch_asin_no_keywords", asin=asin)
                    if keywords is None:
                        return
                    if suggested and keywords.lower() in YES_KEYWORDS:
                        product_name = suggested
                    elif has_keywords(keywords) and keywords.lower() not in SKIP_KEYWORDS:
                        product_name = keywords
                    else:
                        # Match by link only: the ASIN as name also matches posts quoting it
                        product_name = asin
                elif urls_in_text(product_name):
                    # Never store (or log) an unreadable link, with its tracking params, as keywords
                    await event.respond(t("watch_link_not_product", ctx.lang))
                    return
                elif not has_keywords(product_name):
                    # A sticker or punctuation as name would match every post
                    await event.respond(t("watch_name_no_keywords", ctx.lang))
                    return

                price_text = await ask.text("watch_ask_price")
                if price_text is None:
                    return
                target_price = None
                if price_text.lower() not in SKIP_KEYWORDS:
                    target_price = parse_target_price(price_text)
                    if target_price is None:
                        await event.respond(t("watch_invalid_price", ctx.lang))
                        return

                cat_text = await ask.text("watch_ask_category")
                if cat_text is None:
                    return
                category = None if cat_text.lower() in SKIP_KEYWORDS else cat_text.lower()

                product_name_lower = product_name.lower()
                suggested_price = None
                with self._session_factory() as session:
                    existing = session.query(Product).filter(
                        Product.user_id == ctx.user_id,
                        or_(Product.name == product_name_lower, and_(Product.asin.isnot(None), Product.asin == asin)),
                    ).first()
                    if existing:
                        await event.respond(t("watch_already_monitoring", ctx.lang, product=product_name))
                        return

                    # If there's price history for this product, suggest the minimum price
                    if target_price is None:
                        suggested_price = (
                            session.query(func.min(PriceHistory.price))
                            .join(Product, Product.id == PriceHistory.product_id)
                            .filter(Product.name == product_name_lower, PriceHistory.price.isnot(None))
                            .scalar()
                        )

                # Price history for this product: offer its minimum as target
                if suggested_price is not None:
                    answer = await ask.text("watch_suggest_price", product=product_name, price=suggested_price)
                    if answer is None:
                        return
                    answer = answer.lower()
                    if answer in YES_KEYWORDS:
                        target_price = suggested_price
                    elif answer not in SKIP_KEYWORDS | NO_KEYWORDS:
                        target_price = parse_target_price(answer)
                        if target_price is None:
                            await event.respond(t("watch_invalid_price", ctx.lang))
                            return

            with self._session_factory() as session:
                session.add(Product(
                    user_id=ctx.user_id,
                    name=product_name_lower,
                    target_price=target_price,
                    category=category,
                    asin=asin,
                ))
                session.commit()

            log.info("/watch '%s' asin=%s target=%s category=%s from user_id=%s", product_name, asin, target_price, category, ctx.user_id)
            price_info = t("watch_price_info", ctx.lang, price=target_label(target_price, ctx.lang))
            cat_info = f" [{category}]" if category else ""
            await event.respond(t("watch_active", ctx.lang, product=product_name, price_info=price_info, cat_info=cat_info))

        @self._command("add")
        async def add_command(event, ctx):

            async with conversation(event, ctx, "/add") as ask:
                query = await ask.text("add_ask_name", given=_command_argument(event))
            if query:
                await self._search(event, ctx, query)

        @self._command("track")
        async def track_command(event, ctx):

            async with conversation(event, ctx, "/track") as ask:
                text = await ask.text("track_ask_link", given=_command_argument(event),
                                      shops=", ".join(SHOPS.values()))
                if text is None:
                    return
                url = first_shop_url(text)
                if url is None:
                    await event.respond(t("track_not_supported", ctx.lang, shops=", ".join(SHOPS.values())))
                    return

                await self._track_url(event, ctx, ask, url)

        @self._command("list_products")
        async def list_products_command(event, ctx):

            await self.product_cards.send_list(event, ctx)

        @self._command("unwatch")
        async def unwatch_command(event, ctx):

            with self._session_factory() as session:
                products = session.query(Product).filter_by(user_id=ctx.user_id).all()

                if not products:
                    await event.respond(t("no_products_short", ctx.lang))
                    return

                choices = [(f"{p.name} ({target_label(p.target_price, ctx.lang)})", p) for p in products]

            async with conversation(event, ctx, "/unwatch") as ask:
                chosen = await ask.pick("unwatch_prompt", choices)
            if chosen is None:
                return
            log.info("/unwatch '%s' from user_id=%s", chosen.name, ctx.user_id)
            with self._session_factory() as session:
                product = session.get(Product, chosen.id)
                if product:
                    session.delete(product)
                    session.commit()

            await event.respond(t("unwatched", ctx.lang, product=chosen.name))

        @self._command("history")
        async def history_command(event, ctx):

            with self._session_factory() as session:
                products = session.query(Product).filter_by(user_id=ctx.user_id).all()
                if not products:
                    await event.respond(t("no_products_short", ctx.lang))
                    return

            if len(products) == 1:
                chosen = products[0]
            else:
                async with conversation(event, ctx, "/history") as ask:
                    chosen = await ask.pick("history_prompt", [(p.name, p) for p in products])
                if chosen is None:
                    return

            log.info("/history '%s' from user_id=%s", chosen.name, ctx.user_id)
            with self._session_factory() as session:
                entries = (
                    session.query(PriceHistory)
                    .filter_by(product_id=chosen.id)
                    .order_by(PriceHistory.found_at.desc())
                    .limit(10)
                    .all()
                )
                if not entries:
                    await event.respond(t("history_empty", ctx.lang, product=chosen.name))
                    return

                lines = [t("history_header", ctx.lang, product=chosen.name, count=len(entries))]
                for e in entries:
                    date_str = e.found_at[:16].replace("T", " ")
                    price_str = f"{e.price:.2f}" if e.price else t("no_price", ctx.lang)
                    link_str = " link" if e.message_link else ""
                    lines.append(f"  {date_str} | {price_str} | {e.channel}{link_str}")
                await event.respond("\n".join(lines))

        @self._command("chart")
        async def chart_command(event, ctx):

            with self._session_factory() as session:
                tracked = (session.query(Product).filter_by(user_id=ctx.user_id)
                           .filter(Product.id.in_(session.query(ShopLink.product_id))).order_by(Product.id).all())
            if not tracked:
                await event.respond(t("chart_no_products", ctx.lang))
                return
            if len(tracked) == 1:
                chosen = tracked[0]
            else:
                async with conversation(event, ctx, "/chart") as ask:
                    chosen = await ask.pick("chart_prompt", [(p.name, p) for p in tracked])
                if chosen is None:
                    return
            log.info("/chart '%s' from user_id=%s", chosen.name, ctx.user_id)
            await self.send_chart(event, ctx.lang, chosen)

        @self._command("pause")
        async def pause_command(event, ctx):

            log.info("/pause from user_id=%s", ctx.user_id)
            with self._session_factory() as session:
                user = session.query(User).filter_by(user_id=ctx.user_id).first()
                if user:
                    user.paused = True
                    session.commit()
            await event.respond(t("paused", ctx.lang))

        @self._command("resume")
        async def resume_command(event, ctx):

            log.info("/resume from user_id=%s", ctx.user_id)
            with self._session_factory() as session:
                user = session.query(User).filter_by(user_id=ctx.user_id).first()
                if user:
                    user.paused = False
                    session.commit()
            await event.respond(t("resumed", ctx.lang))

        @self._command("stats")
        async def stats_command(event, ctx):

            log.info("/stats from user_id=%s", ctx.user_id)
            with self._session_factory() as session:
                n_products = session.query(Product).filter_by(user_id=ctx.user_id).count()
                n_channels = session.query(Channel).count()
                n_matches = session.query(PriceHistory).filter_by(user_id=ctx.user_id).count()

                lines = [
                    t("stats_header", ctx.lang),
                    t("stats_products", ctx.lang, count=n_products),
                    t("stats_channels", ctx.lang, count=n_channels),
                    t("stats_matches", ctx.lang, count=n_matches),
                ]

                if n_matches > 0:
                    # Most matched product
                    top = (
                        session.query(Product.name, func.count(PriceHistory.id).label("cnt"))
                        .join(PriceHistory, PriceHistory.product_id == Product.id)
                        .filter(PriceHistory.user_id == ctx.user_id)
                        .group_by(Product.name)
                        .order_by(func.count(PriceHistory.id).desc())
                        .first()
                    )
                    if top:
                        lines.append(t("stats_top_product", ctx.lang, name=top[0], count=top[1]))

                    # Most active channel
                    top_ch = (
                        session.query(PriceHistory.channel, func.count(PriceHistory.id).label("cnt"))
                        .filter(PriceHistory.user_id == ctx.user_id)
                        .group_by(PriceHistory.channel)
                        .order_by(func.count(PriceHistory.id).desc())
                        .first()
                    )
                    if top_ch:
                        lines.append(t("stats_top_channel", ctx.lang, name=top_ch[0], count=top_ch[1]))

                    # Last match
                    last = (
                        session.query(PriceHistory)
                        .filter_by(user_id=ctx.user_id)
                        .order_by(PriceHistory.found_at.desc())
                        .first()
                    )
                    if last:
                        date_str = last.found_at[:16].replace("T", " ")
                        lines.append(t("stats_last_match", ctx.lang, date=date_str))

                await event.respond("\n".join(lines))

        @self._command("list_categories")
        async def list_categories_command(event, ctx):

            with self._session_factory() as session:
                products = session.query(Product).filter_by(user_id=ctx.user_id).all()
                if not products:
                    await event.respond(t("no_products_short", ctx.lang))
                    return

                by_category = {}
                for p in products:
                    cat = p.category or t("uncategorized", ctx.lang)
                    by_category.setdefault(cat, []).append(p.name)

                lines = [t("categories_header", ctx.lang)]
                for cat, names in sorted(by_category.items()):
                    lines.append(f"\n{cat}:")
                    for name in names:
                        lines.append(f"  - {name}")
                await event.respond("\n".join(lines))
