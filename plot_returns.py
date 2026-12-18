"""Draw matched net return paths as portable SVG using only the verified daily CSV."""
import csv
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

INK = "#152D43"
SLATE = "#50667A"
LINES = {"A": ("Revised, standard", "#4E6687", ""),
         "C": ("Revised, review", "#9360A9", "5,5"),
         "B": ("First, standard", "#BD5022", ""),
         "D": ("First, review", "#007F76", "")}


def render(folder):
    folder = Path(folder)
    with (folder / "daily.csv").open(encoding="utf-8-sig", newline="") as f:
        daily = [r for r in csv.DictReader(f) if r["account"] == "eight"]
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="456" '
           'viewBox="0 0 1120 456" role="img">',
           '<title>Eight-stock GPT-4o mini portfolios under four information policies</title>',
           '<rect width="1120" height="456" rx="12" fill="#F9FBFD"/>']

    def label(x, y, msg, size=15, color=SLATE, bold=False, anchor="start"):
        weight = "bold" if bold else "normal"
        svg.append(f'<text x="{x}" y="{y}" font-family="Arial, sans-serif" font-size="{size}" '
                   f'font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{escape(msg)}</text>')

    def line(x1, y1, x2, y2, color, thickness=1, dash=""):
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        svg.append(f'<line x1="{x1}" x2="{x2}" y1="{y1}" y2="{y2}" stroke="{color}" '
                   f'stroke-width="{thickness}"{extra}/>')

    label(32, 38, "Cumulative net return", 25, INK, True)
    label(1088, 36, "GPT-4o mini   /   Eight stocks   /   60 sessions per window", anchor="end")
    for i, (name, color, dash) in enumerate(LINES.values()):
        start = 38 + i * 269
        line(start, 70, start + 32, 70, color, 3, dash)
        label(start + 41, 75, name, 16, INK)
    line(32, 95, 1088, 95, "#D9E1EB")
    for i, window in enumerate(["W1", "W2"]):
        x = 73 + 544 * i
        width = 457
        y = lambda pct: 228 - pct * 13
        rows = [r for r in daily if r["window"] == window]
        days = sorted(set(r["date"] for r in rows))
        label(x, 127, f"Window {i + 1}", 19, INK, True)
        stamp = lambda day: date.fromisoformat(day).strftime("%b %d, %Y")
        label(x + width, 127, stamp(days[0]) + "  –  " + stamp(days[-1]), anchor="end")
        for tick in (6, 3, 0, -3, -6, -9):
            line(x, y(tick), x + width, y(tick), "#91A4B6" if tick == 0 else "#DCE4EC")
            label(x - 10, y(tick) + 5, str(tick) + "%", 13, anchor="end")
        for n in range(0, 61, 15):
            label(x + width * n / 60, 377, f"Day {n}" if n == 0 else str(n), 13, anchor="middle")
        end = {}
        for arm, (_, color, dash) in LINES.items():
            series = [r for r in rows if r["group"] == arm]
            if len(days) != 60 or [r["date"] for r in series] != days:
                raise ValueError("Incomplete or unordered observations")
            pct = [0.0] + [float(r["nav"]) / 1000 - 100 for r in series]
            if min(pct) < -10 or max(pct) > 6:
                raise ValueError("Return outside chart axis range")
            end[arm] = pct[-1]
            points = " ".join(f"{x + width * j / 60:.2f},{y(v):.2f}" for j, v in enumerate(pct))
            extra = f' stroke-dasharray="{dash}"' if dash else ""
            size = 2.6 if arm in "BD" else 1.9
            svg.append(f'<polyline points="{points}" fill="none" stroke="{color}" '
                       f'stroke-width="{size}" stroke-linejoin="round"{extra}/>')
        label(x, 423, "Review effect with first release", 16, INK)
        label(x + width, 424, f"{end['D'] - end['B']:+.3f} pp", 21, "#006F68", True, "end")
    svg.append("</svg>")
    (folder / "returns.svg").write_text("\n".join(svg) + "\n", encoding="utf-8")
