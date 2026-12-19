#!/usr/bin/env python3
"""Build vector figures from saved U-Mem reports without running inference."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import MultipleLocator


INK = "#20232A"
BLUE = "#205F9C"
TEAL = "#007862"
RED = "#B34626"
GRAY = "#606972"
LIGHT = "#D8E0EA"
POLICIES = {
    "similarity": ("Similarity", GRAY, (0, (5, 3))),
    "history_delete": ("History deletion", RED, (0, (1, 2))),
    "utility_ucb": ("Utility-UCB", BLUE, "-"),
    "reversible": ("Reversible", TEAL, (0, (5, 2, 1, 2))),
}


def rows(reports, name):
    with (reports / name).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def save(fig, out, name):
    fig.savefig(out / (name + ".pdf"), metadata={"CreationDate": None, "Title": name})
    plt.close(fig)


def pipeline(out):
    fig, ax = plt.subplots(figsize=(3.49, 2.03))
    fig.subplots_adjust(left=0, right=1, bottom=0, top=1)
    ax.set(xlim=(0, 100), ylim=(0, 64))
    ax.axis("off")
    boxes = [
        (2, 49, 42, 12, "Query + fixed memory bank", "#EDF4FB", BLUE),
        (56, 49, 42, 12, "Select six examples", "#EDF4FB", BLUE),
        (56, 29, 42, 12, "LLM predicts one number", "#EDF4FB", BLUE),
        (56, 9, 42, 12, "Evaluator computes success", "#F2F3F5", GRAY),
        (2, 9, 42, 12, "Exact or flipped feedback", "#E8F4F1", TEAL),
        (2, 29, 42, 12, "Update policy state", "#E8F4F1", TEAL),
    ]
    for x, y, width, height, label, fill, edge in boxes:
        ax.add_patch(FancyBboxPatch((x, y), width, height, boxstyle="round,pad=.4,rounding_size=1.6",
                                    linewidth=.8, edgecolor=edge, facecolor=fill))
        ax.text(x + width / 2, y + height / 2, label, ha="center", va="center", fontsize=7.15)
    for start, end in [((45, 55), (55, 55)), ((77, 48), (77, 42)), ((77, 28), (77, 22)),
                       ((55, 15), (45, 15)), ((23, 22), (23, 28))]:
        ax.annotate("", end, start, arrowprops={"arrowstyle": "->", "color": INK, "lw": 1})
    ax.annotate("", (55, 50.5), (45, 37), arrowprops={
        "arrowstyle": "->", "color": TEAL, "linestyle": "--", "lw": 1,
    })
    ax.text(48.9, 39.2, "next\nquery", ha="center", va="top", color=TEAL, fontsize=5.7)
    ax.text(77, 4, "Uses evaluator-only target", ha="center", va="center", color=GRAY, fontsize=7)
    save(fig, out, "prediction-loop")


def contrasts(reports, out):
    data = rows(reports, "paired_differences.csv")
    fig, ax = plt.subplots(figsize=(3.49, 1.94))
    fig.subplots_adjust(left=.247, right=.987, bottom=.25, top=.94)
    ax.axvline(0, color=INK, linewidth=.85)
    contrasts = [
        ("primary_noisy", "Noisy", TEAL),
        ("secondary_exact", "Exact", BLUE),
        ("secondary_noise_interaction", "Interaction", GRAY),
    ]
    for y, (key, _, color) in enumerate(contrasts[::-1]):
        group = [r for r in data if r["contrast"] == key]
        value = float(group[0]["mean"]) * 100
        low = float(group[0]["exploratory_low"]) * 100
        high = float(group[0]["exploratory_high"]) * 100
        ax.errorbar(value, y, xerr=[[value - low], [high - value]],
                    fmt="D", color=color, ms=4, linewidth=1.15, capsize=3, zorder=3)
        ax.scatter([float(r["effect"]) * 100 for r in group], [y + .23] * 3,
                   facecolors="white", edgecolors=color, linewidths=.9, s=17, zorder=4)
    ax.set(xlim=(-16, 10), ylim=(-.38, 2.55), xticks=[-15, -10, -5, 0, 5, 10],
           yticks=range(3), yticklabels=[label for _, label, _ in contrasts[::-1]],
           xlabel="Paired effect (percentage points)")
    ax.grid(axis="x")
    save(fig, out, "paired-effects")


def trajectories(reports, out):
    data = rows(reports, "trajectories.csv")
    series = defaultdict(list)
    for r in data:
        series[r["feedback"], r["policy"], int(r["step"])].append(100 * float(r["cumulative_success"]))
    fig, axes = plt.subplots(1, 2, sharey=True, figsize=(7.16, 2.00))
    fig.subplots_adjust(left=.074, right=.989, bottom=.225, top=.798, wspace=.17)
    steps = range(10, 101)
    for ax, setting in zip(axes, ("noisy", "exact"), strict=True):
        for key, (label, color, style) in POLICIES.items():
            ax.plot(steps, [mean(series[setting, key, t]) for t in steps],
                    label=label, color=color, linestyle=style, linewidth=1.4)
        ax.set(xlim=(10, 100), ylim=(5, 75), xticks=[10, 25, 50, 75, 100], xlabel="Queries completed")
        ax.yaxis.set_major_locator(MultipleLocator(15))
        ax.grid(axis="y")
        ax.set_title(setting.capitalize() + " feedback", loc="left", fontweight="bold", fontsize=8)
    axes[0].set_ylabel("Cumulative success (%)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, ncols=4, loc="upper center", frameon=False, handlelength=3,
               columnspacing=1.5, bbox_to_anchor=(.55, 1.0))
    save(fig, out, "success-trajectories")


def restoration(reports, out):
    data = rows(reports, "restoration.csv")
    fig, axes = plt.subplots(1, 2, sharex=True, figsize=(7.16, 2.00))
    fig.subplots_adjust(left=.084, right=.988, bottom=.22, top=.79, wspace=.20)
    for ax, setting in zip(axes, ("noisy", "exact"), strict=True):
        group = [r for r in data if r["feedback"] == setting]
        group.sort(key=lambda r: (int(r["relevant_opportunities"]), r["run_id"], r["memory_id"]))
        for y, r in enumerate(group, start=1):
            x = int(r["relevant_opportunities"])
            censored = r["censored"] == "True"
            color = GRAY if censored else TEAL
            ax.hlines(y, 0, x, lw=.65 if censored else 1, color=LIGHT if censored else TEAL)
            ax.plot(x, y, marker=">" if censored else "o", color=color,
                    ms=2.1 if censored else 3.6, linestyle="none")
        ax.set(xlim=(-1, 61), ylim=(0, len(group) + 2), xticks=range(0, 61, 15),
               xlabel="Relevant opportunities after suppression")
        ax.grid(axis="x")
        ax.set_title(f"{setting.capitalize()} feedback ({len(group)} episodes)",
                     loc="left", fontweight="bold", fontsize=8)
    axes[0].set_ylabel("Episode (sorted)")
    handles = [plt.Line2D([], [], color=TEAL, marker="o", ls="", ms=4, label="Restored"),
               plt.Line2D([], [], color=GRAY, marker=">", ls="", ms=4, label="Right-censored")]
    fig.legend(handles=handles, ncols=2, loc="upper center", frameon=False, bbox_to_anchor=(.55, 1.0))
    save(fig, out, "restoration-opportunities")


def readers(reports, out):
    filename = reports / "consistency" / "phase_a_reader_ablation.json"
    data = json.loads(filename.read_text(encoding="utf-8"))["groups"]["all"]
    fig, ax = plt.subplots(figsize=(3.49, 2.07))
    fig.subplots_adjust(left=.15, right=.987, bottom=.16, top=.81)
    for offset, key, label, fill, edge, hatch in [
        (-.17, "similarity", "Similarity", "#D5DBE2", GRAY, None),
        (.17, "consistency_filtered_similarity", "Filtered", "#AACFC3", TEAL, "//"),
    ]:
        arm = data[key]
        values = [100 * arm[reader]["successes"] / arm["queries"] for reader in ("gemini", "least_squares")]
        bars = ax.bar([offset, 1 + offset], values, width=.31, label=label,
                      color=fill, edgecolor=edge, linewidth=.8, hatch=hatch, zorder=3)
        ax.bar_label(bars, labels=[f"{v:.0f}" for v in values], padding=2, fontsize=7.5, color=INK)
    ax.set(xticks=[0, 1], xticklabels=["Gemini", "Least squares"], ylabel="Success (%)", ylim=(0, 114))
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.grid(axis="y")
    ax.legend(loc="lower center", bbox_to_anchor=(.5, 1), ncols=2, frameon=False)
    save(fig, out, "reader-comparison")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    manuscript = Path(__file__).resolve().parent
    parser.add_argument("--reports", type=Path, default=manuscript.parents[2] / "reports")
    parser.add_argument("--output", type=Path, default=manuscript / "figures")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 7.5, "pdf.fonttype": 42,
        "axes.labelcolor": INK, "axes.edgecolor": GRAY, "axes.linewidth": .65,
        "axes.spines.top": False, "axes.spines.right": False, "text.color": INK,
        "xtick.color": INK, "ytick.color": INK, "xtick.major.pad": 3,
        "ytick.major.pad": 3, "grid.color": LIGHT, "grid.linewidth": .55,
        "axes.axisbelow": True,
    })
    pipeline(args.output)
    contrasts(args.reports, args.output)
    trajectories(args.reports, args.output)
    restoration(args.reports, args.output)
    readers(args.reports, args.output)


if __name__ == "__main__":
    main()
