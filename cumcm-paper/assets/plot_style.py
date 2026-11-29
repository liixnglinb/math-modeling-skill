"""Shared matplotlib style for Chinese modeling papers.

Copy this file into a project (e.g. src/) and use it so every figure has working
Chinese labels, a consistent professional look, no legend/text overlap, and
vector (PDF) output:

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from plot_style import apply_style, place_legend, save_figure

    apply_style()
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    ax.plot([1, 2, 3], [2, 4, 3], marker="o", label="实测")
    ax.set(xlabel="周次", ylabel="需求量（箱）")
    place_legend(ax)                 # 默认放到图外底部居中，绝不压线
    save_figure(fig, "figures/demand.pdf")

Chinese font is auto-detected; override with apply_style(font="SimHei").
"""

from pathlib import Path

import matplotlib
from matplotlib import font_manager
import matplotlib.pyplot as plt

# Windows, macOS, Linux CJK fonts in rough order of preference.
CJK_FONTS = (
    "Microsoft YaHei", "SimHei", "DengXian", "SimSun",        # Windows
    "PingFang SC", "Hiragino Sans GB", "STHeiti",              # macOS
    "Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Zen Hei",  # Linux
)

# A restrained, print-friendly palette (distinct in grayscale too).
PALETTE = ("#19252e", "#107e76", "#855237", "#6a4c93", "#c0841a", "#3a6ea5")

# 单栏 / 半栏的常用画布尺寸（英寸），按版心 16cm 估算。
SIZE_FULL = (6.4, 3.2)
SIZE_HALF = (3.3, 2.6)


def detect_font(preferred=None):
    available = {f.name for f in font_manager.fontManager.ttflist}
    if preferred and preferred in available:
        return preferred
    for name in CJK_FONTS:
        if name in available:
            return name
    return None


def apply_style(font=None, base_size=10.5):
    """Configure rcParams for Chinese text, minus signs, and clean axes."""
    chosen = detect_font(font)
    if chosen is None:
        print("[plot_style] WARNING: no CJK font found; Chinese may render as boxes. "
              "Install one of: " + ", ".join(CJK_FONTS[:3]))
    matplotlib.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ([chosen] if chosen else []) + list(CJK_FONTS) + ["DejaVu Sans"],
        "axes.unicode_minus": False,      # proper minus sign with CJK fonts
        "font.size": base_size,
        "axes.titlesize": base_size + 1,
        "axes.labelsize": base_size,
        "axes.linewidth": 0.8,
        "axes.grid": True,
        "grid.alpha": 0.18,
        "grid.linewidth": 0.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "legend.frameon": False,
        "legend.fontsize": base_size - 1.5,
        "legend.handlelength": 1.8,
        "lines.linewidth": 1.6,
        "lines.markersize": 5,
        "figure.dpi": 120,
        "figure.constrained_layout.use": True,   # 自动防裁切，替代手工 subplots_adjust
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.12,
        "pdf.fonttype": 42,               # embed TrueType, keeps text selectable/searchable
        "ps.fonttype": 42,
        "axes.prop_cycle": matplotlib.cycler(color=PALETTE),
    })
    return chosen


def place_legend(ax, ncol=3, outside=True, title=None):
    """按国赛规范放图例：默认图外底部居中；必须放图内时，先给上方留 28% 纯白区。

    图例条目多、坐标系里图形又占满四角时，`loc="upper right"` 一定会压线——
    这是最典型的“图 1 图例盖住曲线”来源。
    """
    handles, labels = ax.get_legend_handles_labels()
    if not handles:
        return None
    if outside:
        return ax.legend(handles, labels, loc="upper center",
                         bbox_to_anchor=(0.5, -0.18), ncol=min(ncol, len(handles)),
                         frameon=False, title=title)
    low, high = ax.get_ylim()
    ax.set_ylim(low, high + 0.28 * (high - low))
    return ax.legend(handles, labels, loc="upper center", ncol=2, frameon=False, title=title)


def save_figure(fig, path, also_png=False, dpi=300, pad_inches=0.12, constrained=True):
    """Save vector PDF (best for LaTeX); optionally also a high-res PNG preview."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if constrained and fig.get_layout_engine() is None:
        try:
            fig.set_layout_engine("constrained")
        except (AttributeError, ValueError):
            fig.tight_layout(pad=1.2)
    fig.savefig(path, bbox_inches="tight", pad_inches=pad_inches)
    if also_png:
        fig.savefig(path.with_suffix(".png"), dpi=dpi, bbox_inches="tight", pad_inches=pad_inches)
    plt.close(fig)
    return path
