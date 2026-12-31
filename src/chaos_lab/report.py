"""Charts for the scorecard."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import polars as pl


def heatmap(card: pl.DataFrame, path: Path) -> None:
    strategies = card.columns[1:]
    values = card.select(strategies).rows()
    fig, ax = plt.subplots(figsize=(12.5, 9))
    ax.imshow(values, cmap="Blues", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(len(strategies)), strategies)
    ax.set_yticks(range(card.height), card["scenario"])
    ax.xaxis.tick_top()
    for y, row in enumerate(values):
        for x, value in enumerate(row):
            colour = "white" if value > 0.6 else "black"
            ax.text(x, y, f"{value:.0%}", ha="center", va="center", color=colour, fontsize=8)
    ax.axhline(0.5, color="crimson", linewidth=2)  # separates false alarms from detections
    ax.set_title("Share of days alerted (top row: clean data = false alarms)", pad=28)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def tradeoff(summary: pl.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(11, 4.5))
    xs = range(summary.height)
    ax.bar([x - 0.2 for x in xs], summary["mean_detection"], 0.4, label="mean detection")
    ax.bar([x + 0.2 for x in xs], summary["false_alarm_rate"], 0.4, label="false alarm rate")
    ax.set_xticks(xs, summary["strategy"])
    ax.set_ylim(0, 1.05)
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=2, frameon=False)
    ax.set_title("Detection versus false alarms")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
