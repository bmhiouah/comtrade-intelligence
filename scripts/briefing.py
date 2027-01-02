"""Render a silent, local portfolio walkthrough from verified analytical outputs.

Run with PYTHONPATH=src and matplotlib installed. Pass a path to ffmpeg to encode MP4.
"""

from pathlib import Path
import subprocess
import sys
import tempfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from comtrade_intelligence.exposure import exposure
from comtrade_intelligence.italy import monitor
from comtrade_intelligence.server import ExplorerData

DATA = Path(__file__).resolve().parents[1] / "data"
PAPER = "#f7f8f4"
INK = "#153b4a"
TEAL = "#217c72"
GOLD = "#ae7130"


def slide(directory, index, headline, subtitle, labels, values, note, source, unit, colors=None):
    fig = plt.figure(figsize=(12.8, 7.2), dpi=100, facecolor=PAPER)
    fig.text(.065, .9, "COMTRADE INTELLIGENCE      /      ITALY GAS MONITOR", color=TEAL,
             fontsize=12, weight="bold")
    fig.text(.065, .81, headline, fontsize=29, color=INK, weight="bold")
    fig.text(.065, .74, subtitle, fontsize=16, color=INK)
    ax = fig.add_axes([.255, .3, .6, .35], facecolor=PAPER)
    bars = ax.barh(labels, values, color=colors or TEAL, height=.52)
    ax.invert_yaxis()
    ax.spines[:].set_visible(False)
    ax.tick_params(axis="y", length=0, pad=14, colors=INK, labelsize=14)
    ax.xaxis.set_visible(False)
    ax.set_xlim(min(0, min(values)*1.3), max(1, max(values)*1.3))
    for bar, value in zip(bars, values):
        x = bar.get_width()
        ax.annotate(f"{value:,.2f}{unit}", (x, bar.get_y()+bar.get_height()/2),
                    xytext=(8 if x >= 0 else -8, 0), textcoords="offset points",
                    ha="left" if x >= 0 else "right", va="center", fontsize=15, color=INK)
    fig.text(.065,.18,note,fontsize=15,color=INK,linespacing=1.5)
    fig.text(.065,.065,source,fontsize=11,color="#506b70")
    fig.savefig(directory / f"{index}.png")
    plt.close(fig)


def make_movie(ffmpeg):
    trade = exposure(ExplorerData(DATA / "comtrade.sqlite3"), "380", "271121", "2025")
    days = monitor(DATA / "italy.sqlite3")["days"]
    event = next(day for day in days if day["day"] == "2026-12-27")
    points = event["points"]
    with tempfile.TemporaryDirectory() as folder:
        directory = Path(folder)
        partners = trade["partners"][:4]
        slide(directory, 1, "Where Italy buys natural gas",
              "Share of Italy’s 2025 gaseous natural gas import spending",
              [p["name"] for p in partners], [100*p["share"] for p in partners],
              "The three largest suppliers accounted for 91.5% of spending.\nThe next question is how the physical network responds when one entry point slows.",
              "Source: UN Comtrade · Italy · HS 271121 · Import values divided by the World total", "%")
        slide(directory, 2, "A large drop at one entry point",
              "27 December 2026 · Actual intake minus the initial nomination",
              [p["name"] for p in points], [p["actual"]-p["expected"] for p in points],
              f"Other entries offset {event['offset']:.2f} GWh of the drop. The three monitored points\nfinished {event['gap']:.2f} GWh below the initial plan.",
              "Source: ENTSOG · Snam Rete Gas · Three monitored entry points", " GWh", [TEAL,TEAL,GOLD])
        totals = [sum(p[field] for p in points) for field in ("expected","revised","actual")]
        slide(directory, 3, "The plan changed overnight",
              "27 December 2026 · Combined intake at the three points",
              ["Initial plan","Revised plan","Actual intake"], totals,
              f"The revision was published before the gas day ended. Actual intake finished\n{totals[2]-totals[1]:.2f} GWh above the revised schedule. Check the revision before escalating.",
              "Source: ENTSOG · Daily nominations, renominations and provisional physical flows", " GWh", [GOLD,TEAL,INK])
        sample = [row for row in days if "2026-10-04" <= row["day"] <= "2027-01-01"]
        states = ["Within range","Change offset","Below nomination","Data delayed"]
        slide(directory, 4, "What the rules identified",
              "Retrospective classification of 90 gas days · 4 October 2026 to 1 January 2027",
              states, [sum(r["state"] == state for r in sample) for state in states],
              "Two days lacked a complete comparison. The monitor withheld a judgment.\nForecast accuracy requires future snapshots captured at the decision time.",
              "Source: ENTSOG · Descriptive replay of archived observations", " days", [TEAL,TEAL,GOLD,INK])
        manifest = directory / "sequence.txt"
        manifest.write_text("".join(f"file '{i}.png'\nduration 12\n" for i in range(1,5))+"file '4.png'\n")
        output = DATA / "italy-briefing.mp4"
        subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(manifest),
                        "-vf", "fps=12,format=yuv420p", "-c:v", "libx264", "-t", "48",
                        "-movflags", "+faststart", str(output)], check=True)
        print(output)


if __name__ == "__main__":
    make_movie(sys.argv[1])
