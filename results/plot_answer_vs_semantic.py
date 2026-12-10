#!/usr/bin/env python3
"""Answer-level (acc_E0) vs semantic accuracy (acc_sem) per pipeline,
benchmark and model, from the raw verdicts in main_table.csv.

Usage:
    python plot_answer_vs_semantic.py --csv main_table.csv --out answer_vs_semantic

Writes <out>.pdf and <out>.png.
Pipelines: ZS zero-shot, LD LLM-diag, DR DRAGO, CT COVER-TD (reference-informed),
CO COVER-oracle (harness check). Only the pipelines present in the CSV for a
given (benchmark, model) are drawn.
"""
import argparse

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

# ----------------------------------------------------------------- settings
BENCHMARKS = [  # (csv value, panel title) in reading order (row by row)
    ("cpbench101", "CP-Bench"),
    ("dcpbench_open", "DCP-Bench-Open"),
    ("folio", "FOLIO"),
    ("proverqa_hard", "ProverQA-hard"),
]
MODELS = [  # (csv value, axis label)
    ("haiku", "Haiku4.5"),
    ("sonnet", "Sonnet4.6"),
    ("qwen38", "Qwen38"),
    ("gemma4", "Gemma4"),
]
PIPELINES = [  # (csv value, tick label) in drawing order
    ("zero_shot", "ZS"),
    ("llm_diag", "LD"),
    ("drago", "DR"),
    ("cover_td", r"CT$^{\dagger}$"),
    ("cover_oracle", r"CO$^{\ddagger}$"),
]
COL_E0, COL_SEM = "acc_e0", "acc_sem"        # columns of main_table.csv
C_ANSWER, C_SEM = "#2f7fd6", "#ec6a2e"       # blue / orange
BAR_W = 0.38                                 # width of one bar
FS_TITLE, FS_LABEL, FS_TICK, FS_MODEL, FS_LEGEND, FS_NOTE = 16, 16, 11, 14, 14, 12  # font sizes
FS_XTICK = 9.5                               # pipeline labels (20 slots per panel)
MIN_N = 10                                   # rows with fewer records are not drawn
MODEL_GAP = 0.9                              # empty slots between models

FOOTNOTE = (
    r"ZS zero-shot · LD LLM-diag · DR DRAGO · CT COVER-TD (reference-informed$^{\dagger}$)"
    r" · CO COVER-oracle$^{\ddagger}$ (harness check)"
)


def draw_panel(ax, sub, title, show_ylabel):
    """Draw one benchmark panel: models are groups, pipelines are slots."""
    x = 0.0
    tick_pos, tick_lab, model_centres = [], [], []
    for m_key, m_label in MODELS:
        rows = sub[sub["model"] == m_key].set_index("pipeline")
        start = x
        for p_key, p_label in PIPELINES:
            if p_key not in rows.index:
                continue
            r = rows.loc[p_key]
            ax.bar(x - BAR_W / 2, r[COL_E0], BAR_W, color=C_ANSWER, zorder=3)
            ax.bar(x + BAR_W / 2, r[COL_SEM], BAR_W, color=C_SEM, zorder=3)
            tick_pos.append(x)
            tick_lab.append(p_label)
            x += 1.0
        if x > start:  # model present in this benchmark
            model_centres.append(((start + x - 1) / 2, m_label))
            x += MODEL_GAP

    ax.set_xticks(tick_pos)
    ax.set_xticklabels(tick_lab, fontsize=FS_XTICK)
    ax.tick_params(axis="x", length=0, pad=2)
    for xc, lab in model_centres:  # second-level labels (model names)
        ax.annotate(lab, xy=(xc, 0), xycoords=("data", "axes fraction"),
                    xytext=(0, -24), textcoords="offset points",
                    ha="center", va="top", fontsize=FS_MODEL)
    ax.set_ylim(0, 1.0)
    ax.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    ax.tick_params(axis="y", labelsize=FS_TICK)
    ax.yaxis.grid(True, color="#dddddd", linewidth=0.7, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.set_title(title, fontsize=FS_TITLE)
    ax.set_ylabel("accuracy" if show_ylabel else "", fontsize=FS_LABEL)
    ax.set_xlim(-0.8, x - MODEL_GAP - 0.2)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", default="main_table.csv")
    ap.add_argument("--out", default="answer_vs_semantic",
                    help="output path without extension")
    ap.add_argument("--dpi", type=int, default=300)
    args = ap.parse_args()

    df = pd.read_csv(args.csv)
    df = df[df["n"] >= MIN_N]  # e.g. dcpbench_open / gemma4 / cover_oracle has n=3
    plt.rcParams.update({"font.family": "DejaVu Sans", "mathtext.default": "regular"})

    fig, axes = plt.subplots(2, 2, figsize=(13.0, 7.8))
    for i, (ax, (b_key, b_title)) in enumerate(zip(axes.ravel(), BENCHMARKS)):
        draw_panel(ax, df[df["benchmark"] == b_key], b_title, show_ylabel=(i % 2 == 0))

    fig.legend(handles=[Patch(color=C_ANSWER, label="answer (E0)"),
                        Patch(color=C_SEM, label="semantic")],
               loc="upper center", ncol=2, frameon=False, fontsize=FS_LEGEND,
               bbox_to_anchor=(0.5, 1.0))
    fig.text(0.5, 0.01, FOOTNOTE, ha="center", va="bottom", fontsize=FS_NOTE)
    fig.subplots_adjust(left=0.08, right=0.98, top=0.91, bottom=0.13,
                        hspace=0.55, wspace=0.12)
    fig.savefig(f"{args.out}.pdf")
    fig.savefig(f"{args.out}.png", dpi=args.dpi)
    print(f"saved {args.out}.pdf and {args.out}.png")


if __name__ == "__main__":
    main()