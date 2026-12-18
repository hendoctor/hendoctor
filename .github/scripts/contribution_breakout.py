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


def render_root_run(tiles, user: str, dark: bool) -> str:
    """Grow a little root system from one seed into the real contribution grid."""
    bg, border, _, greens, _, ink = DARK if dark else LIGHT
    soil = "#537c58" if dark else "#6c8055"
    twig = "#66936b" if dark else "#829e70"
    seed_fill = "#eab881" if dark else "#9c5541"
    canopy_fill = "#329b66" if dark else "#56a568"
    top, soil_y, height = 60, 156, 177
    columns = 1 + max(c for c, _, _ in tiles)
    width = max(330, 2 * MARGIN + columns * STEP)
    origin = width / 2
    span = 11.5
    active = sorted((c, r, level) for c, r, level in tiles if level)

    def times(*values):
        return ";".join(f"{t / span:.6f}" for t in values)

    def day(c, r, level):
        return (f'<rect class="day" data-week="{c}" data-day="{r}" data-level="{level}" '
                f'x="{MARGIN + c * STEP}" y="{top + r * STEP}" width="{SIZE}" height="{SIZE}" '
                f'rx="1.5" fill="{greens[level - 1]}"/>')

    def reveal(start, end):
        return (f'<animate attributeName="opacity" values="0;0;1;1" keyTimes="{times(0,start,end,span)}" '
                f'dur="{span}s" repeatCount="indefinite"/>')

    def root(d, color, weight, start=None, end=None):
        attrs = f'd="{d}" fill="none" stroke="{color}" stroke-width="{weight}" stroke-linecap="round"'
        if start is None:
            return f'<path {attrs}/>'
        return (f'<path {attrs} pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="1">'
                f'<animate attributeName="stroke-dashoffset" values="1;1;0;0" keyTimes="{times(0,start,end,span)}" '
                f'dur="{span}s" repeatCount="indefinite"/></path>')

    bx = {c: MARGIN + c * STEP + SIZE / 2 for c, _, _ in active}
    by_week = {}
    for c, r, level in active:
        by_week.setdefault(c, []).append((r, level))
    weights = [sum(level for _, level in by_week.get(c, ())) for c in range(columns)]
    density = [sum(weights[max(0, c - 2):c + 3]) for c in range(columns)]
    peaks = []
    for c in sorted(by_week, key=lambda c: (-density[c], c)):
        if density[c] >= max(7, .57 * max(density)) and all(abs(c - p) >= 8 for p in peaks):
            peaks.append(c)
        if len(peaks) == 4:
            break
    peaks.sort()

    def seed():
        return (f'<path d="M-5 2C-8-3-3-8 2-8C8-8 8-2 3 3C0 5-3 5-5 2Z" fill="{seed_fill}"/>'
                f'<path d="M-4 2Q-1-1 4-5" fill="none" stroke="{bg}" stroke-width="1" opacity=".58"/>')

    def landscape(animated):
        out = []
        for side in (sorted((c for c, x in bx.items() if x < origin), reverse=True),
                     sorted(c for c, x in bx.items() if x >= origin)):
            prev_x, prev_y, last_t = origin, soil_y - 3, 1.22
            for c in side:
                x, y = bx[c], soil_y - 3 + (c % 3 - 1)
                start = last_t
                end = 1.28 + 2.8 * abs(x - origin) / (width / 2)
                delta = x - prev_x
                d = (f"M{prev_x:g} {prev_y:g} C{prev_x + delta*.33:g} {prev_y+2:g} "
                     f"{prev_x + delta*.7:g} {y-3:g} {x:g} {y:g}")
                out.append(root(d, soil, 1.7, start, end) if animated else root(d, soil, 1.7))
                prev_x, prev_y, last_t = x, y, end
        for c, entries in by_week.items():
            x, y = bx[c], soil_y - 3 + (c % 3 - 1)
            start = 1.32 + 2.8 * abs(x - origin) / (width / 2)
            tip = top + min(r for r, _ in entries) * STEP + SIZE * .55
            bend = x + (-3.7 if c % 2 else 3.7)
            stem = f"M{x:g} {y:g} C{bend:g} {y-17:g} {2*x-bend:g} {tip+11:g} {x:g} {tip:g}"
            out.append(root(stem, twig, ".85", start, start + .96) if animated else root(stem, twig, ".85"))
            for r, _ in entries:
                yy = top + r * STEP + SIZE*.55
                hit = start + .18 + .77*(y-yy)/(y-tip)
                off = -4.6 if (r + c) % 2 else 4.6
                fork = f"M{x:g} {yy+4.2:g} Q{x+off*.44:g} {yy+2.9:g} {x+off:g} {yy-.5:g}"
                out.append(root(fork, twig, ".75", hit, hit+.21) if animated else root(fork, twig, ".75"))
        for j, c in enumerate(peaks):
            x = bx[c]
            start = 5.72 + .38 * j
            trunk = f"M{x:g} {top+10}Q{x+1.2:g} {top-1} {x:g} {top-8}"
            out.append(root(trunk, soil, 1.4, start, start+.42) if animated else root(trunk, soil, 1.4))
            for n, (dx, dy, rx, ry, tilt) in enumerate(
                    ((-21,-3,11,4,-19),(-11,-7,13,6,-25),(2,-12,10,6,-9),
                     (12,-7,12,5,16),(23,-4,8,3,20))):
                lx, ly = x+dx, top+dy
                leaf = (f'<ellipse cx="{lx:g}" cy="{ly}" rx="{rx}" ry="{ry}" transform="rotate({tilt} {lx:g} {ly})" '
                        f'fill="{canopy_fill}" fill-opacity="{.34 + .09 * (n%3):.2f}"/>')
                if animated:
                    at = start + .22 + n*.07
                    leaf = f'<g opacity="0">{reveal(at,at+.48)}{leaf}</g>'
                out.append(leaf)
        return out

    result = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'role="img" aria-labelledby="title desc">',
        f'<title id="title">Root Run contribution replay for {escape(user)}</title>',
        f'<desc id="desc">One seed grows towards {len(active)} real active dates in the public GitHub calendar. '
        'Denser weeks grow a canopy; empty dates stay empty.</desc>',
        '<style>@media(prefers-reduced-motion:reduce){.animated{display:none}.static{display:inline!important}}</style>',
        f'<defs><clipPath id="grove"><rect x="8" y="37" width="{width-16}" height="{height-45}"/></clipPath></defs>',
        f'<rect x=".5" y=".5" width="{width-1}" height="{height-1}" rx="10" fill="{bg}" stroke="{border}"/>',
        f'<path d="M{MARGIN-1} {soil_y}H{width-MARGIN+1}" fill="none" stroke="{border}" stroke-width="1"/>',
        f'<g fill="{ink}" font-family="ui-monospace,SFMono-Regular,Consolas,monospace">'
        f'<text x="{MARGIN}" y="31" font-size="22" font-weight="700" letter-spacing="1.25">ROOT RUN</text>'
        f'<text x="{width-MARGIN}" y="30" font-size="18" font-weight="600" text-anchor="end">{len(active)} ACTIVE DAYS</text></g>',
        '<g class="static" style="display:none" clip-path="url(#grove)">',
        *landscape(False),
        f'<g transform="translate({origin:g} {soil_y-4})">{seed()}</g>',
        *(day(c, r, level) for c, r, level in active),
        '</g><g class="animated" clip-path="url(#grove)">',
        *landscape(True),
        f'<g transform="translate({origin:g} 44)">'
        f'<animateTransform attributeName="transform" type="translate" '
        f'values="{origin-7:g} 44;{origin-7:g} 44;{origin-2:g} 89;{origin:g} {soil_y-4};'
        f'{origin:g} {soil_y-8};{origin:g} {soil_y-4};{origin:g} {soil_y-4}" '
        f'keyTimes="{times(0,.24,.72,1.2,1.28,1.38,span)}" '
        f'calcMode="spline" keySplines="0 0 1 1;.4 0 .9 .7;.32 .45 1 1;.2 .7 .5 1;.3 0 .9 .8;0 0 1 1" '
        f'dur="{span}s" repeatCount="indefinite"/>{seed()}</g>',
    ]
    for c, r, level in active:
        start = 1.32 + 2.8 * abs(bx[c] - origin) / (width / 2)
        y = soil_y - 3 + (c % 3 - 1)
        tip = top + min(rr for rr, _ in by_week[c]) * STEP + SIZE*.55
        hit = start + .18 + .77*(y-(top+r*STEP+SIZE*.55))/(y-tip)
        result.append(f'<g opacity="0">{reveal(hit + .13,hit + .4)}{day(c,r,level)}</g>')
    result.extend(['</g>', '</svg>'])
    return "\n".join(result) + "\n"


def render_pinball(tiles, user: str, dark: bool) -> str:
    """Light up the actual contribution calendar with a looping pinball run."""
    bg, border, empty, greens, _, ink = DARK if dark else LIGHT
    accent, shot, rail = ("#ffd479", "#fff4cb", "#b88a39") if dark else ("#a55303", "#e58b15", "#b57536")
    top, height = 52, 168
    cols = 1 + max((c for c, _, _ in tiles), default=0)
    width = max(292, 2 * MARGIN + cols * STEP)
    bottom = top + 6 * STEP + SIZE
    track_y = bottom + 11
    launcher_x = MARGIN + SIZE / 2
    launch_start = (launcher_x, height - 13)
    launch_exit = (launcher_x, track_y)
    active = sorted((c, r, level) for c, r, level in tiles if level)
    targets = sorted(active, key=lambda p: (p[0], p[1] if p[0] % 2 == 0 else -p[1]))

    def center(c, r):
        return MARGIN + c * STEP + SIZE / 2, top + r * STEP + SIZE / 2

    def fmt(x):
        return f"{x:.3f}".rstrip("0").rstrip(".")

    # Start under the calendar at the plunger; zigzag across populated columns.
    # Edges of consecutive columns naturally supply a longer, lateral bank shot.
    points = [(0., *launch_start), (.32, *launch_start),
              (.46, *launch_exit)]
    hits = {}
    t = .46
    previous = launch_exit
    if targets:
        speed = 112 + 1.0 * len(targets)
        for c, r, _ in targets:
            x, y = center(c, r)
            t += max(.077, hypot(x - previous[0], y - previous[1]) / speed)
            points.append((t, x, y))
            hits[c, r] = t
            previous = x, y
        # Drop below the board, then return along a separate lane, not through
        # the calendar cells; the loop closes in the pocket.
        t += max(.12, abs(track_y - previous[1]) / speed)
        points.append((t, previous[0], track_y))
        if previous[0] != launcher_x:
            t += max(.16, abs(previous[0] - launcher_x) / (speed * 1.9))
            points.append((t, launcher_x, track_y))
        t += .18
        points.append((t, *launch_start))
    span = t + .85
    points.append((span, *launch_start))

    def times(*values):
        return ";".join(f"{x / span:.6f}" for x in values)

    result = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        f'<title id="title">Contribution Pinball for {escape(user)}</title>',
        f'<desc id="desc">A pinball lights up {len(active)} real contribution dates. '
        'The underlying calendar and the intensity of each day are unchanged.</desc>',
        '<style>@media(prefers-reduced-motion:reduce){.animated{display:none}}</style>',
        f'<rect x=".5" y=".5" width="{width-1}" height="{height-1}" rx="10" fill="{bg}" stroke="{border}"/>',
        f'<g fill="{ink}" font-family="ui-monospace,SFMono-Regular,Consolas,monospace">'
        f'<text x="{MARGIN}" y="31" font-size="22" font-weight="700" letter-spacing="1.4">PINBALL</text>'
        f'<text x="{width-MARGIN}" y="30" font-size="16" font-weight="600" text-anchor="end">'
        f'{len(active)} BUMPERS</text></g>',
        f'<path d="M{MARGIN-5} 44H{width-MARGIN+4}M{MARGIN-5} 44V{bottom+4}'
        f'M{width-MARGIN+4} 44V{bottom+4}" fill="none" stroke="{border}" stroke-width="1.4"/>',
        f'<path d="M{MARGIN-3} {track_y}H{width-MARGIN+3}" fill="none" '
        f'stroke="{rail}" stroke-opacity=".52" stroke-width="1" stroke-dasharray="3 4"/>',
        f'<path d="M{launcher_x-8} {track_y+1}v14h16v-14" fill="none" '
        f'stroke="{rail}" stroke-width="1" stroke-opacity=".76"/>',
        f'<path d="M{width-MARGIN-48} {height-14}l18 6m12 0l18-6" fill="none" '
        f'stroke="{rail}" stroke-width="2.6" stroke-linecap="round"/>',
        '<g class="static">',
    ]
    for c, r, level in sorted(tiles):
        x, y = MARGIN + c * STEP, top + r * STEP
        if level:
            result.append(
                f'<rect class="day" data-week="{c}" data-day="{r}" data-level="{level}" '
                f'x="{x}" y="{y}" width="{SIZE}" height="{SIZE}" rx="2" fill="{greens[level-1]}"/>')
            if level >= 3:
                cx, cy = center(c, r)
                result.append(f'<circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="{1.5 if level == 4 else .9}" '
                              f'fill="{bg}" opacity="{.58 if level == 4 else .31}"/>')
        else:
            result.append(f'<rect class="gap" x="{x}" y="{y}" width="{SIZE}" height="{SIZE}" '
                          f'rx="2" fill="{empty}" opacity=".36"/>')
    result.append('</g>')
    if targets:
        result.append('<g class="animated">')
        for c, r, level in active:
            cx, cy = center(c, r)
            at = hits[c, r]
            result.append(
                f'<circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="{5.5 + .45 * level:g}" fill="none" '
                f'stroke="{shot}" stroke-width="{1.1 + .26 * level:.2f}" opacity="0">'
                f'<animate attributeName="opacity" values="0;0;{.52 + .12 * level:g};0;0" '
                f'keyTimes="{times(0, at-.025, at, at+.37, span)}" '
                f'dur="{span:.3f}s" repeatCount="indefinite"/></circle>')
        result.extend([
            f'<g><circle r="4.4" fill="{shot}" opacity=".26"/>'
            f'<circle r="2.65" fill="{shot}" stroke="{accent}" stroke-width=".7"/>'
            '<circle cx="-.6" cy="-.7" r=".75" fill="#ffffff" opacity=".82"/>',
            '<animateTransform attributeName="transform" type="translate" calcMode="linear" '
            f'values="{";".join(f"{fmt(x)} {fmt(y)}" for _, x, y in points)}" '
            f'keyTimes="{times(*(value for value, _, _ in points))}" '
            f'dur="{span:.3f}s" repeatCount="indefinite"/></g>',
            '</g>',
        ])
    result.append('</svg>')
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
    for name, renderer in (("pinball", render_pinball), ("root-run", render_root_run)):
        for suffix, dark in (("", False), ("-dark", True)):
            svgs[f"github-{name}{suffix}.svg"] = renderer(tiles, args.user, dark)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, body in svgs.items():
        (args.output_dir / name).write_text(body, encoding="utf-8")
    print(f"Rendered {sum(level > 0 for _, _, level in tiles)} active days from {len(tiles)} calendar dates")


if __name__ == "__main__":
    main()
