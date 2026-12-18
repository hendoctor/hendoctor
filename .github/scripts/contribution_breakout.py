#!/usr/bin/env python3
"""Render the public GitHub contribution calendar as looping arcade SVGs."""
from __future__ import annotations

import argparse
from datetime import date
from html import escape
from html.parser import HTMLParser
from math import hypot
from pathlib import Path
import re
from urllib.request import Request, urlopen


class Calendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.days: dict[date, tuple[int, int]] = {}

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag != "td" or "ContributionCalendar-day" not in (attr.get("class") or "").split():
            return
        if not attr.get("data-date"):
            return
        day = date.fromisoformat(attr["data-date"])
        level, week = int(attr["data-level"]), int(attr["data-ix"])
        if day in self.days or not 0 <= level <= 4 or not 0 <= week <= 54:
            raise ValueError("Unexpected GitHub contribution calendar data")
        self.days[day] = (week, level)


def parse_calendar(html: str) -> list[tuple[int, int, int]]:
    parsed = Calendar()
    parsed.feed(html)
    days = sorted(parsed.days)
    if not 350 <= len(days) <= 380 or (days[-1] - days[0]).days != len(days) - 1:
        raise ValueError(f"Expected a complete public calendar; found {len(days)} date cells")
    tiles = [(parsed.days[day][0], (day.weekday() + 1) % 7, parsed.days[day][1]) for day in days]
    if len({(col, row) for col, row, _ in tiles}) != len(tiles):
        raise ValueError("Unexpected repeated calendar position")
    return tiles


def public_calendar(user: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?", user):
        raise ValueError("Invalid GitHub username")
    req = Request(f"https://github.com/users/{user}/contributions",
                  headers={"Accept": "text/html", "User-Agent": "Contribution-Breakout/1.0"})
    with urlopen(req, timeout=20) as response:
        if response.geturl() != req.full_url:
            raise ValueError("GitHub redirected the public contribution request")
        body = response.read(2_000_001)
    if len(body) > 2_000_000:
        raise ValueError("Calendar exceeded the expected response size")
    return body.decode("utf-8")


MARGIN, STEP, SIZE, PADDLE_Y, BALL_R = 16, 13, 10, 132, 2.8
LIGHT = ("#f6f8fa", "#d0d7de", "#ebedf0", ("#9be9a8", "#40c463", "#30a14e", "#216e39"),
         "#6639ba", "#1f2328")
DARK = ("#0d1117", "#30363d", "#161b22", ("#0e4429", "#006d32", "#26a641", "#39d353"),
        "#d2a8ff", "#e6edf3")


def shot_plan(tiles):
    # Sweep from the lowest row upward so each shot has a clear path.
    targets = sorted(((c, r) for c, r, level in tiles if level),
                     key=lambda p: (-p[1], p[0] if p[1] % 2 == 0 else -p[0]))
    trajectory: list[tuple[float, float, float]] = []
    hits: dict[tuple[int, int], float] = {}
    paddle_centers = []
    ball_y = PADDLE_Y - BALL_R
    points = [(MARGIN + col * STEP + SIZE / 2, MARGIN + row * STEP + SIZE + BALL_R)
              for col, row in targets]
    if not points:
        return trajectory, hits, paddle_centers
    previous = (points[0][0], ball_y)
    trajectory.extend([(0, *previous), (0.65, *previous)])
    paddle_centers.extend([(0, previous[0]), (0.65, previous[0])])
    t = 0.65
    # Faster boards remain watchable; even densely filled graphs get every impact.
    speed = 280 + 2.45 * len(points)
    for i, (x, y) in enumerate(points):
        t += hypot(x - previous[0], y - previous[1]) / speed
        trajectory.append((t, x, y))
        hits[targets[i]] = t
        following = points[i + 1] if i + 1 < len(points) else (x, y)
        # Travel sideways continuously at the brick. The paddle turns the ball
        # as needed between shots. Moving toward the next brick is done below the stack.
        # Avoid crossing the first neighbor of the same row during a large turn.
        next_x = (x + following[0]) / 2
        t += hypot(next_x - x, ball_y - y) / speed
        trajectory.append((t, next_x, ball_y))
        paddle_centers.append((t, next_x))
        previous = (next_x, ball_y)
    return trajectory, hits, paddle_centers


def render(tiles, user: str, dark: bool) -> str:
    bg, border, blank, greens, accent, ink = DARK if dark else LIGHT
    colors = (blank,) + greens
    width = 2 * MARGIN + (1 + max(col for col, _, _ in tiles)) * STEP
    trajectory, hits, paddle = shot_plan(tiles)
    total = trajectory[-1][0] + 1.3 if trajectory else 1.0

    def number(x: float) -> str:
        return f"{x:.5f}".rstrip("0").rstrip(".") or "0"

    def times(vals):
        return ";".join(number(t / total) for t in vals)

    def rect(x, y, size, color, extra=""):
        return f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="2" fill="{color}"{extra}/>'

    result = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="149" viewBox="0 0 {width} 149" role="img" aria-labelledby="title description">',
        f'<title id="title">Contribution Breakout for {escape(user)}</title>',
        f'<desc id="description">A paddle and ball clear {len(hits)} active days from the public GitHub contribution calendar.</desc>',
        '<style>@media(prefers-reduced-motion:reduce){.animated{display:none}.static{display:inline!important}}</style>',
        f'<rect x=".5" y=".5" width="{width-1}" height="148" rx="10" fill="{bg}" stroke="{border}"/>',
        f'<path d="M{MARGIN} 116H{width-MARGIN}" stroke="{border}" stroke-dasharray="2 5"/>',
        '<g class="static" style="display:none">',
    ]
    for c, r, level in tiles:
        result.append(rect(MARGIN + c * STEP, MARGIN + r * STEP, SIZE, colors[level]))
    result.extend(["</g>", '<g class="animated">'])
    for c, r, level in tiles:
        x, y = MARGIN + c * STEP, MARGIN + r * STEP
        result.append(rect(x, y, SIZE, blank))
        if level:
            fade = min(hits[c, r] + 0.07, total - 0.001)
            result.append(f'<rect x="{x}" y="{y}" width="{SIZE}" height="{SIZE}" rx="2" fill="{colors[level]}">'
                          f'<animate attributeName="opacity" values="1;1;0;0" keyTimes="{times((0,hits[c,r],fade,total))}" '
                          f'dur="{number(total)}s" repeatCount="indefinite"/></rect>')
    if trajectory:
        ball = trajectory + [(total, *trajectory[-1][1:])]
        points = paddle + [(total, paddle[-1][1])]
        # Hide the ball/paddle during the reset; the next loop starts with a full board.
        fade_at = trajectory[-1][0] + 0.4
        opacity = (0, fade_at, fade_at + 0.2, total)
        path = ";".join(f"{number(x)} {number(y)}" for _, x, y in ball)
        result.extend([
            f'<g><animate attributeName="opacity" values="1;1;0;0" keyTimes="{times(opacity)}" dur="{number(total)}s" repeatCount="indefinite"/>',
            f'<circle cx="0" cy="0" r="{BALL_R}" fill="{ink}"><animateTransform attributeName="transform" type="translate" '
            f'values="{path}" keyTimes="{times(t for t, _, _ in ball)}" dur="{number(total)}s" repeatCount="indefinite"/></circle>',
            f'<rect x="-12" y="{PADDLE_Y}" width="24" height="5" rx="2.5" fill="{accent}">'
            f'<animateTransform attributeName="transform" type="translate" values="{";".join(number(x) for _, x in points)}" '
            f'keyTimes="{times(t for t, _ in points)}" dur="{number(total)}s" repeatCount="indefinite"/></rect></g>',
        ])
    else:
        result.append(f'<text x="{width/2:g}" y="137" text-anchor="middle" fill="{ink}" font-family="monospace" font-size="10">No contributions to clear yet</text>')
    result.extend(["</g>", "</svg>"])
    return "\n".join(result) + "\n"


def snake_route(columns: int) -> list[tuple[int, int]]:
    """A closed 7-row tour, visiting each cell once without leaving the grid."""
    if columns < 2:
        raise ValueError("Expected at least two calendar columns")
    # Weave vertically; the top strip closes the loop. With an odd
    # width, detour across the last two columns and make one adjacent
    # diagonal at the top corner.
    even_last = columns - 1 - columns % 2
    if columns % 2:
        last = columns - 1
        route = [(0, 0)] + [(0, row) for row in range(1, 7)]
        for col in range(1, even_last):
            rows = range(6, 0, -1) if col % 2 else range(1, 7)
            route.extend((col, row) for row in rows)
        route.append((even_last, 6))
        for high in (6, 4, 2):
            route.extend([(last, high), (last, high - 1), (even_last, high - 1)])
            if high > 2:
                route.append((even_last, high - 2))
        route.extend([(last, 0), (even_last, 0)])
        route.extend((col, 0) for col in range(even_last - 1, 0, -1))
    else:
        route = [(0, 0)] + [(0, row) for row in range(1, 7)]
        for col in range(1, columns):
            rows = range(6, 0, -1) if col % 2 else range(1, 7)
            route.extend((col, row) for row in rows)
        route.extend((col, 0) for col in range(columns - 1, 0, -1))
    if len(route) != columns * 7 or len(set(route)) != len(route):
        raise ValueError("Snake route must visit every cell exactly once")
    if any(not (0 <= col < columns and 0 <= row < 7) for col, row in route):
        raise ValueError("Snake route left the calendar")
    if any(max(abs(a - c), abs(b - d)) != 1
           for (a, b), (c, d) in zip(route, route[1:] + route[:1])):
        raise ValueError("Snake route contains a non-adjacent step")
    return route


def render_snake(tiles, user: str, dark: bool) -> str:
    _, _, blank, greens, _, _ = DARK if dark else LIGHT
    border = "#ffffff0d" if dark else "#1b1f230a"
    accent = "#a475f9" if dark else "#8250df"
    cols = 1 + max(col for col, _, _ in tiles)
    route = snake_route(cols)
    total_steps = len(route)
    seconds_per_step = 0.085
    duration = total_steps * seconds_per_step
    step_by_cell = {cell: i for i, cell in enumerate(route)}
    width = cols * 16
    colors = (blank,) + greens
    def fmt(n):
        return f"{n:.7f}".rstrip("0").rstrip(".") or "0"
    def box(col, row, fill, extra=""):
        return (f'<rect x="{2+16*col}" y="{2+16*row}" width="12" height="12" '
                f'rx="2" fill="{fill}" stroke="{border}"{extra}')
    result = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width+32}" height="142" viewBox="-16 -15 {width+32} 142" role="img" aria-labelledby="title description">',
        f'<title id="title">Contribution Snake for {escape(user)}</title>',
        '<desc id="description">A purple snake stays inside the public GitHub contribution calendar and eats the green tiles.</desc>',
        '<style>@media(prefers-reduced-motion:reduce){.animated{display:none}.static{display:inline!important}}</style>',
        '<g class="static" style="display:none">',
    ]
    result.extend(box(col,row,colors[level],"/>") for col,row,level in tiles)
    result.extend(["</g>", '<g class="animated">'])
    for col,row,level in tiles:
        result.append(box(col,row,blank,"/>"))
        if level:
            hit = step_by_cell[col,row]
            key_times = (f"0;{fmt(.25/total_steps)};1" if hit == 0 else
                         f"0;{fmt(hit/total_steps)};{fmt((hit+.25)/total_steps)};1")
            values = "1;0;0" if hit == 0 else "1;1;0;0"
            result.append(box(col,row,colors[level],">") +
                          f'<animate attributeName="opacity" values="{values}" keyTimes="{key_times}" '
                          f'dur="{fmt(duration)}s" repeatCount="indefinite"/></rect>')
    # Each segment is behind the head along the same path. Sample its exact turn
    # times as well as both loop endpoints, so SVG's linear interpolation stays
    # continuous instead of cutting corners or jumping out of the calendar.
    for i in range(4, -1, -1):
        offset = 0.52*i
        shift = offset % 1
        samples = [0] + [j+shift for j in range(total_steps) if j+shift>0] + [total_steps]
        values = []
        for t in samples:
            location = (t-offset) % total_steps
            k = int(location)
            fraction = location-k
            a,b = route[k % total_steps],route[(k+1) % total_steps]
            x = 8+16*(a[0]+(b[0]-a[0])*fraction)
            y = 8+16*(a[1]+(b[1]-a[1])*fraction)
            values.append(f"{fmt(x)} {fmt(y)}")
        size = 12-0.65*i
        r = size/2
        result.append(f'<rect id="s{i}" x="-{fmt(r)}" y="-{fmt(r)}" width="{fmt(size)}" '
                      f'height="{fmt(size)}" rx="{fmt(r*.72)}" fill="{accent}">'
                      f'<animateTransform attributeName="transform" type="translate" '
                      f'values="{";".join(values)}" keyTimes="{";".join(fmt(t/total_steps) for t in samples)}" '
                      f'dur="{fmt(duration)}s" repeatCount="indefinite"/></rect>')
    result.extend(["</g>", "</svg>"])
    return "\n".join(result) + "\n"


def render_week_stack(tiles, user: str, dark: bool) -> str:
    """Replay the calendar one week at a time, retaining each exact day."""
    bg, border, _, greens, accent, ink = DARK if dark else LIGHT
    top, height = 48, 160
    columns = 1 + max(c for c, _, _ in tiles)
    width = 2 * MARGIN + columns * STEP
    active = sorted((c, r, level) for c, r, level in tiles if level)
    span = 0.42 + 0.12 * (columns - 1) + 0.81 + 2.6

    def times(*values):
        return ";".join(f"{t / span:.6f}" for t in values)

    def tile(c, r, level):
        x, y = MARGIN + c * STEP, top + r * STEP
        return (f'<rect class="day" data-week="{c}" data-day="{r}" data-level="{level}" '
                f'x="{x}" y="{y}" width="{SIZE}" height="{SIZE}" rx="1.4" '
                f'fill="{greens[level - 1]}"/>')

    result = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        f'<title id="title">Tetris Replay for {escape(user)}</title>',
        f'<desc id="desc">GitHub contribution weeks drop into place, reconstructing the public '
        f'calendar with {len(active)} active days. Empty days remain blank.</desc>',
        '<style>@media(prefers-reduced-motion:reduce){.animated{display:none}.static{display:inline!important}}</style>',
        f'<defs><clipPath id="well"><rect x="{MARGIN-2}" y="43" width="{width-2*MARGIN+2}" height="98"/></clipPath></defs>',
        f'<rect x=".5" y=".5" width="{width-1}" height="{height-1}" rx="10" fill="{bg}" stroke="{border}"/>',
        f'<g fill="{ink}" font-family="ui-monospace,SFMono-Regular,Consolas,monospace">'
        f'<text x="{MARGIN}" y="31" font-size="22" font-weight="700" letter-spacing="1.25">TETRIS REPLAY</text>'
        f'<text x="{width-MARGIN}" y="30" font-size="18" font-weight="600" text-anchor="end">{len(active)} ACTIVE DAYS</text></g>',
        f'<path d="M{MARGIN-2} 43H{width-MARGIN}M{MARGIN-2} 140H{width-MARGIN}" '
        f'fill="none" stroke="{border}"/>',
        '<g class="static" style="display:none">',
        *(tile(c, r, level) for c, r, level in active),
        '</g>',
        '<g class="animated" clip-path="url(#well)">',
    ]
    by_week = {}
    for c, r, level in active:
        by_week.setdefault(c, []).append((r, level))
    for c, days in by_week.items():
        start = 0.42 + 0.12 * c
        impact = start + 0.69
        result.extend([
            f'<g class="week" data-week="{c}" transform="translate(0 -112)">',
            f'<animateTransform attributeName="transform" type="translate" '
            f'values="0 -112;0 -112;0 0;0 -3;0 0;0 0" '
            f'keyTimes="{times(0, start, impact, impact + .05, impact + .12, span)}" '
            f'calcMode="spline" keySplines="0 0 1 1;.35 0 .8 .55;.16 .6 .45 1;.3 0 .9 .67;0 0 1 1" '
            f'dur="{span:.3f}s" repeatCount="indefinite"/>',
            *(tile(c, r, level) for r, level in days),
            '</g>',
        ])
        x = MARGIN + c * STEP
        result.append(
            f'<path d="M{x} 140h{SIZE}" stroke="{accent}" stroke-width="2" stroke-linecap="round" opacity="0">'
            f'<animate attributeName="opacity" values="0;0;.8;0;0" '
            f'keyTimes="{times(0, impact, impact + .028, impact + .24, span)}" '
            f'dur="{span:.3f}s" repeatCount="indefinite"/></path>')
    if not active:
        result.append(f'<text x="{width/2:g}" y="100" text-anchor="middle" fill="{ink}" '
                      f'font-family="monospace" font-size="15">No active days in this calendar</text>')
    result.extend(["</g>", "</svg>"])
    return "\n".join(result) + "\n"



def main():
    p = argparse.ArgumentParser()
    p.add_argument("--user", required=True)
    p.add_argument("--output-dir", required=True, type=Path)
    p.add_argument("--input-html", type=Path, help="Render a saved public calendar response offline")
    args = p.parse_args()
    tiles = parse_calendar(args.input_html.read_text(encoding="utf-8")
                           if args.input_html else public_calendar(args.user))
    svgs = {name: render(tiles, args.user, dark)
            for name, dark in [("github-breakout.svg", False), ("github-breakout-dark.svg", True)]}
    svgs.update({name: render_snake(tiles, args.user, dark)
                 for name, dark in [("github-snake.svg", False), ("github-snake-dark.svg", True)]})
    svgs.update({name: render_week_stack(tiles, args.user, dark)
                 for name, dark in [("github-tetris.svg", False), ("github-tetris-dark.svg", True)]})
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, body in svgs.items():
        (args.output_dir / name).write_text(body, encoding="utf-8")
    print(f"Rendered {sum(level > 0 for _, _, level in tiles)} active days from {len(tiles)} calendar dates")


if __name__ == "__main__":
    main()
