"""Shared matplotlib style for Chinese modeling papers.

Copy this file into a project (e.g. src/) and use it so every figure has working
Chinese labels, a consistent academic look, three layers of information
(data + reference + annotation), and no legend/text overlap:

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from plot_style import setup_pub_style, place_clean_legend, finalize_figure

    setup_pub_style()                       # 中文字体 + 五色学术色板 + 去上右框 + 300 DPI
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    ax.plot(weeks, observed, marker="o", label="实测")
    ax.plot(weeks, predicted, "--", label="预测")
    ax.axhline(baseline, color=PALETTE[4], lw=1.0, ls=":", label="基线")
    annotate_peak(ax, x[peak], y[peak], "峰值 128 箱")   # 洞察标注层
    annotation_headroom(ax)                 # 顶部还要写 p=... 时先上扩 ylim ≥15%
    ax.set(xlabel="周次", ylabel="需求量（箱）")          # 图内不写 title，标题交给图注
    place_clean_legend(ax)                  # 三条以上自动移到图外底部，绝不压线
    finalize_figure(fig, "figures/demand.pdf")

旧 API（apply_style / place_legend / save_figure）保留为别名，老脚本不用改。
"""

from pathlib import Path

import matplotlib
from matplotlib import font_manager
import matplotlib.pyplot as plt

# Windows, macOS, Linux CJK fonts in rough order of preference.
CJK_FONTS = (
    "Microsoft YaHei", "SimHei", "DengXian", "SimSun",        # Windows
    "PingFang SC", "Hiragino Sans GB", "STHeiti",              # macOS
    "Noto Sans CJK SC", "Noto Sans CJK JP", "Noto Serif CJK SC",  # Linux (Noto)
    "Source Han Sans SC", "WenQuanYi Zen Hei",                 # Linux (其他发行版)
)

# 学术低饱和高对比 5 色板：深海蓝 / 青蓝 / 砖红 / 暖琥珀 / 石板灰。
# 黑白打印时五色的明度差足够，线型再配 marker 就能分开。
PALETTE = ("#1B365D", "#008080", "#C84B31", "#D9822B", "#5C6B73")

# 单栏 / 半栏的常用画布尺寸（英寸），按版心 16cm 估算。
SIZE_FULL = (6.4, 3.2)
SIZE_HALF = (3.3, 2.6)

DPI = 300


def register_cjk_fonts():
    """把系统里的中文字体目录登记给 matplotlib，返回可用字体名集合。

    有些 Windows 机器上 matplotlib 的字体缓存没扫到 SimSun/YaHei，
    直接画图就出现方框；这里主动 addfont 一次，避免“中文变豆腐”。
    """
    roots = [Path("C:/Windows/Fonts"), Path.home() / "Library/Fonts",
             Path("/usr/share/fonts"), Path("/usr/local/share/fonts")]
    for folder in roots:
        if not folder.is_dir():
            continue
        for pattern in ("*.ttf", "*.ttc", "*.otf"):
            # 必须递归：Linux 的 Noto CJK 在 /usr/share/fonts/opentype/noto/ 这类子目录里，
            # 非递归 glob 一个都扫不到，matplotlib 会退回 DejaVu Sans 满屏缺字。
            for path in folder.rglob(pattern):
                try:
                    font_manager.fontManager.addfont(str(path))
                except (OSError, RuntimeError):
                    continue
    return {f.name for f in font_manager.fontManager.ttflist}


def detect_font(preferred=None, registered=True):
    available = register_cjk_fonts() if registered else set()
    if not available:
        available = {f.name for f in font_manager.fontManager.ttflist}
    if preferred and preferred in available:
        return preferred
    for name in CJK_FONTS:
        if name in available:
            return name
    return None


def setup_pub_style(font=None, base_size=10.5, dpi=DPI):
    """配置 rcParams：中文字体、负号、去上右框、浅虚线网格、300 DPI 矢量输出。"""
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
        "grid.alpha": 0.45,               # 极浅虚线，不抢数据
        "grid.linestyle": ":",
        "grid.linewidth": 0.6,
        "axes.spines.top": False,         # 去上/右框，学术图的标准做法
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
        "savefig.dpi": dpi,
        "pdf.fonttype": 42,               # embed TrueType, keeps text selectable/searchable
        "ps.fonttype": 42,
        "axes.prop_cycle": matplotlib.cycler(color=PALETTE),
    })
    return chosen


def place_clean_legend(target, ncol=3, outside=True, title=None):
    """图例防重叠：条目 >= 3 一律放图外底部居中；必须放图内时先留 28% 纯白区。

    ``target`` 可以是 Axes，也可以是 Figure（多子图共用图例）。
    """
    if isinstance(target, matplotlib.figure.Figure):
        handles, labels, seen = [], [], set()
        for ax in target.axes:
            for handle, label in zip(*ax.get_legend_handles_labels()):
                if label not in seen:
                    seen.add(label)
                    handles.append(handle)
                    labels.append(label)
    else:
        handles, labels = target.get_legend_handles_labels()
    if not handles:
        return None
    ncol = max(1, min(ncol, len(handles)))
    if isinstance(target, matplotlib.figure.Figure):
        return target.legend(handles, labels, loc="lower center",
                             bbox_to_anchor=(0.5, -0.04), ncol=ncol,
                             frameon=False, title=title)
    if outside or len(handles) >= 3:
        return target.legend(handles, labels, loc="upper center",
                             bbox_to_anchor=(0.5, -0.18), ncol=ncol,
                             frameon=False, title=title)
    low, high = target.get_ylim()
    target.set_ylim(low, high + 0.28 * (high - low))
    return target.legend(handles, labels, loc="upper center", ncol=2,
                         frameon=False, title=title)


def annotation_headroom(ax, fraction=0.15):
    """子图顶部统计标注（p=... / 显著性星号）前，强制把 ylim 上扩 ≥15%。

    防止标注压线、压数据；fraction 传小于 0.15 的值也按 0.15 兜底。
    """
    low, high = ax.get_ylim()
    span = high - low
    if span <= 0:
        return ax
    ax.set_ylim(low, high + max(fraction, 0.15) * span)
    return ax


def annotate_point(ax, x, y, text, offset=(8, 10), arrow=True, **kwargs):
    """在关键点（最值/拐点/越界点）打一个带箭头的注释，构成“洞察标注层”。"""
    style = dict(fontsize=9, color=PALETTE[0], ha="left", va="bottom")
    style.update(kwargs)
    return ax.annotate(text, xy=(x, y), xytext=offset, textcoords="offset points",
                       arrowprops=(dict(arrowstyle="->", lw=0.8, color=PALETTE[4])
                                   if arrow else None),
                       **style)


def annotate_peak(ax, x, y, fmt="峰值 {y:.0f}", **kwargs):
    """最值注释的快捷方式；y 按 fmt 格式化。"""
    text = fmt.format(x=x, y=y) if "{" in fmt else fmt
    return annotate_point(ax, x, y, text, **kwargs)


def set_log_axis(ax, axis="x", ticks=None):
    """对数轴防叠字封装：主刻度写普通数字，次刻度一律不写文字。

    对数轴默认会给次刻度也标科学计数法（3×10¹ 4×10¹ 50 挤成一团）；
    这里强制 ScalarFormatter + NullFormatter 关掉次刻度文字。
    ``ticks`` 给定时用固定主刻度（如 [1, 10, 100, 1000]）。
    """
    from matplotlib.ticker import FixedLocator, LogLocator, NullFormatter, ScalarFormatter
    if axis == "x":
        ax.set_xscale("log")
        a = ax.xaxis
    else:
        ax.set_yscale("log")
        a = ax.yaxis
    if ticks is not None:
        a.set_major_locator(FixedLocator(list(ticks)))
    else:
        a.set_major_locator(LogLocator(base=10.0, numticks=12))
    a.set_major_formatter(ScalarFormatter())
    a.set_minor_locator(LogLocator(base=10.0, subs="auto", numticks=12))
    a.set_minor_formatter(NullFormatter())
    return a


def finalize_figure(fig, path, also_png=False, dpi=DPI, pad_inches=0.12, constrained=True):
    """保存矢量 PDF（LaTeX 首选）；``also_png=True`` 时再出一张 300 DPI 预览图。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if constrained and fig.get_layout_engine() is None:
        try:
            fig.set_layout_engine("constrained")
        except (AttributeError, ValueError):
            fig.tight_layout(pad=1.2)
    fig.savefig(path, bbox_inches="tight", pad_inches=pad_inches)
    if also_png:
        fig.savefig(path.with_suffix(".png"), dpi=dpi, bbox_inches="tight",
                    pad_inches=pad_inches)
    plt.close(fig)
    return path


# ------------------------------------------------------------------ 旧 API 别名
apply_style = setup_pub_style
place_legend = place_clean_legend
save_figure = finalize_figure
