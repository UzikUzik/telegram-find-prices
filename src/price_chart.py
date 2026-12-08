"""
Price charts and statistics of a tracked product, Keepa style: one step line per shop over the tracking period,
and the cheapest price across shops summarised as now, lowest, highest and average.

Only changes are stored (PriceHistory rows with source SHOP), so a shop's price holds from one row to the next
and up to now.
"""

import io
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo

from sqlalchemy.orm import sessionmaker

from models import MatchSource, PriceHistory
from shop_prices import SHOPS

# Categorical palette (light mode), one fixed slot per shop in SHOPS order: a shop keeps its colour in every chart
_SERIES_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
_TEXT, _TEXT_SECONDARY, _GRID = "#191919", "#666666", "#e6e6e6"

RECENT_DAYS = 90

Series = dict[str, list[tuple[datetime, float]]]  # shop -> (time, price) changes, oldest first


@dataclass(frozen=True)
class PricePoint:
    price: float
    shop: str
    at: datetime


@dataclass(frozen=True)
class PriceStats:
    since: datetime
    now: PricePoint  # Cheapest shop now
    lowest: PricePoint  # Cheapest price across shops over the whole period
    highest: PricePoint  # Highest cheapest-price over the whole period
    average: float  # Time-weighted average of the cheapest price
    lowest_recent: bool  # The price changed, and now is the lowest of the last RECENT_DAYS days (or since tracking began)


def _parse_time(value: str) -> datetime:
    at = datetime.fromisoformat(value)
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def load_series(session_factory: sessionmaker, product_id: int) -> Series:
    """Every shop's recorded prices of a product."""
    with session_factory() as session:
        rows = (session.query(PriceHistory.channel, PriceHistory.found_at, PriceHistory.price)
                .filter(PriceHistory.product_id == product_id, PriceHistory.source == MatchSource.SHOP,
                        PriceHistory.price.isnot(None))
                .all())
    series: Series = {}
    for shop, found_at, price in sorted(rows, key=lambda row: _parse_time(row[1])):
        series.setdefault(shop, []).append((_parse_time(found_at), price))
    return series


def cheapest_steps(series: Series) -> list[PricePoint]:
    """The cheapest price across shops each time it changes: a shop's price holds until its next change."""
    events = sorted((at, shop, price) for shop, points in series.items() for at, price in points)
    current: dict[str, float] = {}
    steps: list[PricePoint] = []
    for at, shop, price in events:
        current[shop] = price
        best_shop = min(current, key=lambda s: (current[s], s))
        best = PricePoint(current[best_shop], best_shop, at)
        if steps and steps[-1].at == at:
            steps[-1] = best
        elif not steps or (steps[-1].price, steps[-1].shop) != (best.price, best.shop):
            steps.append(best)
    return steps


def price_stats(series: Series, now: datetime) -> PriceStats | None:
    """Statistics of the cheapest price across shops, or None before any price is known."""
    steps = cheapest_steps(series)
    if not steps:
        return None
    weighted = 0.0
    for step, following in zip(steps, steps[1:] + [None], strict=True):
        end = following.at if following else max(now, step.at)
        weighted += step.price * (end - step.at).total_seconds()
    duration = (max(now, steps[-1].at) - steps[0].at).total_seconds()
    average = weighted / duration if duration > 0 else steps[-1].price
    recent_start = now - timedelta(days=RECENT_DAYS)
    # The step in force at the window's start counts too: its price held inside the window
    recent = [s for i, s in enumerate(steps) if i + 1 == len(steps) or steps[i + 1].at > recent_start]
    return PriceStats(
        since=steps[0].at,
        now=steps[-1],
        lowest=min(steps, key=lambda s: (s.price, s.at)),
        highest=max(steps, key=lambda s: (s.price, -s.at.timestamp())),
        average=average,
        lowest_recent=len(steps) > 1 and steps[-1].price <= min(s.price for s in recent),
    )


def _color(shop: str, shops: list[str]) -> str:
    known = list(SHOPS.values())
    slot = known.index(shop) if shop in known else len(known) + sorted(set(shops) - set(known)).index(shop)
    return _SERIES_COLORS[slot % len(_SERIES_COLORS)]


def render_chart(title: str, series: Series, now: datetime, target_price: float | None = None,
                 tz: tzinfo = timezone.utc) -> bytes:
    """A PNG step chart of every shop's price up to now, with the target price as a reference line; times in tz."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)
    try:
        shops = sorted(series, key=lambda s: (list(SHOPS.values()).index(s) if s in SHOPS.values() else 99, s))
        for shop in shops:
            points = series[shop]
            # Local wall-clock times: matplotlib labels naive datetimes as they are
            times = [at.astimezone(tz).replace(tzinfo=None) for at, _ in points + [(max(now, points[-1][0]), 0)]]
            prices = [price for _, price in points] + [points[-1][1]]
            color = _color(shop, shops)
            ax.step(times, prices, where="post", color=color, linewidth=2, label=shop)
            ax.plot(times[-1], prices[-1], "o", color=color, markersize=6, markeredgecolor="white", markeredgewidth=1.5)
            ax.annotate(f"€{prices[-1]:.2f}", (times[-1], prices[-1]), xytext=(6, 0), textcoords="offset points",
                        va="center", fontsize=8, color=_TEXT)
        if target_price is not None:
            ax.axhline(target_price, color=_TEXT_SECONDARY, linewidth=1, linestyle=(0, (4, 3)))
            ax.annotate(f"target €{target_price:.2f}", (0, target_price), xycoords=("axes fraction", "data"),
                        xytext=(4, 3), textcoords="offset points", fontsize=8, color=_TEXT_SECONDARY)

        ax.set_title(title, loc="left", fontsize=11, color=_TEXT)
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"€{v:,.0f}"))
        locator = mdates.AutoDateLocator(minticks=3, maxticks=8)
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
        ax.margins(x=0.08, y=0.15)
        ax.grid(axis="y", color=_GRID, linewidth=1)
        ax.set_axisbelow(True)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(_GRID)
        ax.tick_params(colors=_TEXT_SECONDARY, labelsize=8, length=0)
        if len(shops) > 1:
            ax.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(0, -0.08), ncol=len(shops))
        fig.tight_layout()
        buffer = io.BytesIO()
        fig.savefig(buffer, format="png", facecolor="white")
        return buffer.getvalue()
    finally:
        plt.close(fig)
