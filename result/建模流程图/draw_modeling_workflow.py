from __future__ import annotations

from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties, fontManager
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

from audit_panel_alignment import require_matplotlib_panel_alignment


OUTPUT_DIR = Path(__file__).resolve().parent
OUTPUT_PREFIX = OUTPUT_DIR / "建模流程图"

PRIMARY = "#2F5D8A"
INK = "#1E2B36"
PAGE = "#FFFFFF"
PANEL_FILL = "#F5F7F9"
NODE_FILL = "#FFFFFF"
BORDER = "#CBD2D9"
DIVIDER = "#D9DEE4"

FONT_DIR = Path(__file__).resolve().parents[2] / "cumcm-latex-template" / "fonts"
for font_file in ("TimesNewRoman.ttf", "TimesNewRomanBold.ttf", "SimSun.ttc"):
    fontManager.addfont(FONT_DIR / font_file)

FONT_BODY = FontProperties(family=["Times New Roman", "SimSun"], weight="normal")
FONT_CHINESE = FontProperties(fname=FONT_DIR / "SimSun.ttc")
FONT_LATIN_BOLD = FontProperties(fname=FONT_DIR / "TimesNewRomanBold.ttf")

mpl.rcParams.update(
    {
        "font.family": ["Times New Roman", "SimSun"],
        "font.size": 6.0,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "figure.facecolor": PAGE,
        "savefig.facecolor": PAGE,
    }
)


MODULE_NODES = [
    ("Q1", "基础建模", ["环境插值", "径向简化", "传热传质", "有限体积", "隐式迭代"]),
    ("Q2", "热湿耦合升级", ["阶段识别", "变物性更新", "双向耦合", "联合Picard", "三小时预测"]),
    ("Q3", "达标时间预测", ["状态继承", "分段续算", "积分面通量", "全域阈值", "二分定位"]),
    ("Q4", "收缩模型扩展", ["半径插值", "材料坐标", "守恒控制体", "四组对照", "因素分解"]),
]


def rounded_box(ax, x, y, width, height, *, facecolor, edgecolor, lw=0.65):
    patch = FancyBboxPatch(
        (x, y),
        width,
        height,
        boxstyle="round,pad=0.10,rounding_size=1.1",
        facecolor=facecolor,
        edgecolor=edgecolor,
        linewidth=lw,
        zorder=3,
    )
    ax.add_patch(patch)
    return patch


def add_arrow(ax, start, end, *, scale=5.0, linewidth=0.7, zorder=4):
    ax.add_patch(
        FancyArrowPatch(
            start,
            end,
            arrowstyle="-|>",
            mutation_scale=scale,
            linewidth=linewidth,
            linestyle="solid",
            color=PRIMARY,
            shrinkA=0,
            shrinkB=0,
            zorder=zorder,
        )
    )


def add_module(ax, x, y, width, height, q_label, title, nodes, node_centers):
    rounded_box(
        ax,
        x,
        y,
        width,
        height,
        facecolor=PANEL_FILL,
        edgecolor=BORDER,
        lw=0.7,
    )

    header_y = y + height - 5.0
    ax.text(
        x + 3.4,
        header_y,
        q_label,
        color=PRIMARY,
        fontsize=7.6,
        fontproperties=FONT_LATIN_BOLD,
        ha="left",
        va="center",
        zorder=5,
    )
    ax.text(
        x + 10.0,
        header_y,
        title,
        color=INK,
        fontsize=6.7,
        fontproperties=FONT_CHINESE,
        ha="left",
        va="center",
        zorder=5,
    )
    ax.plot(
        [x + 3.4, x + width - 3.4],
        [y + height - 9.0, y + height - 9.0],
        color=DIVIDER,
        linewidth=0.5,
        solid_capstyle="round",
        zorder=4,
    )

    node_width, node_height = 27.0, 5.8
    node_x = x + (width - node_width) / 2
    for index, (label, center_y) in enumerate(zip(nodes, node_centers)):
        rounded_box(
            ax,
            node_x,
            center_y - node_height / 2,
            node_width,
            node_height,
            facecolor=NODE_FILL,
            edgecolor=BORDER,
            lw=0.55,
        )
        ax.text(
            x + width / 2,
            center_y,
            label,
            color=INK,
            fontsize=5.9,
            fontproperties=FONT_BODY,
            ha="center",
            va="center",
            zorder=5,
        )
        if index < len(nodes) - 1:
            next_center = node_centers[index + 1]
            add_arrow(
                ax,
                (x + width / 2, center_y - node_height / 2 - 0.25),
                (x + width / 2, next_center + node_height / 2 + 0.45),
            )


def validate_grid(module_xs, module_y, module_width, module_height, node_centers):
    module_gaps = [
        module_xs[i + 1] - module_xs[i] - module_width
        for i in range(len(module_xs) - 1)
    ]
    if max(module_gaps) - min(module_gaps) > 1e-9:
        raise ValueError("Module gutters are not uniform")
    if len(MODULE_NODES) != 4 or any(len(nodes) != 5 for _, _, nodes in MODULE_NODES):
        raise ValueError("The framework must contain four modules with five nodes each")
    node_gaps = [node_centers[i] - node_centers[i + 1] for i in range(4)]
    if max(node_gaps) - min(node_gaps) > 1e-9:
        raise ValueError("Node rows are not equally spaced")
    if module_y < 0 or module_y + module_height > 74.0:
        raise ValueError("Module grid exceeds the canvas")


def build_figure():
    width_mm, height_mm = 160.0, 74.0
    fig = plt.figure(figsize=(width_mm / 25.4, height_mm / 25.4))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width_mm)
    ax.set_ylim(0, height_mm)
    ax.set_aspect("equal", adjustable="box")
    ax.axis("off")

    ax.text(
        width_mm / 2,
        69.3,
        "药材烘干问题总体建模框架",
        color=INK,
        fontsize=9.5,
        fontproperties=FONT_CHINESE,
        ha="center",
        va="center",
        zorder=5,
    )

    module_y, module_width, module_height, gutter = 4.5, 34.5, 58.5, 4.0
    module_xs = [5.0 + i * (module_width + gutter) for i in range(4)]
    node_centers = [48.0, 38.6, 29.2, 19.8, 10.4]
    validate_grid(module_xs, module_y, module_width, module_height, node_centers)

    for index, (x, spec) in enumerate(zip(module_xs, MODULE_NODES)):
        q_label, title, nodes = spec
        add_module(
            ax,
            x,
            module_y,
            module_width,
            module_height,
            q_label,
            title,
            nodes,
            node_centers,
        )
        if index < len(module_xs) - 1:
            next_x = module_xs[index + 1]
            add_arrow(
                ax,
                (x + module_width + 0.20, module_y + module_height - 5.0),
                (next_x - 0.45, module_y + module_height - 5.0),
                scale=6.0,
                linewidth=0.85,
                zorder=2,
            )

    return fig


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fig = build_figure()
    require_matplotlib_panel_alignment(
        fig,
        axes=fig.axes,
        panel_ids=["workflow"],
        json_out=OUTPUT_PREFIX.with_suffix(".alignment.json"),
        overlay_svg=OUTPUT_PREFIX.with_suffix(".alignment.svg"),
        tolerance_pt=1.5,
        gutter_tolerance_pt=1.5,
        require_panel_labels=False,
        strict=True,
    )
    fig.savefig(OUTPUT_PREFIX.with_suffix(".svg"), bbox_inches=None)
    fig.savefig(OUTPUT_PREFIX.with_suffix(".pdf"), bbox_inches=None)
    fig.savefig(OUTPUT_PREFIX.with_suffix(".png"), dpi=600, bbox_inches=None)
    plt.close(fig)
    print(OUTPUT_PREFIX.with_suffix(".png"))


if __name__ == "__main__":
    main()
