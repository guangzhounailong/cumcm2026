"""绘制附件1的逐秒插值温湿度，并识别近似恒温起点。"""

from pathlib import Path
import sys

import matplotlib as mpl

mpl.use("Agg")

import matplotlib.pyplot as plt

plt.rcParams['font.family'] = 'sans-serif'
plt.rcParams['font.sans-serif'] = ['Arial', 'DejaVu Sans', 'Liberation Sans']
plt.rcParams['svg.fonttype'] = 'none'
mpl.rcParams['svg.fonttype'] = 'none'

import matplotlib.font_manager as font_manager
import numpy as np
from openpyxl import load_workbook


PLATEAU_TAIL_SECONDS = 3600
SLOPE_WINDOW_SECONDS = 1800
SLOPE_LIMIT_C_PER_HOUR = 0.25
PLATEAU_BAND_C = 0.5
SUSTAIN_SECONDS = 600


def configure_plot_style(project_root):
    font_candidates = [
        project_root / "cumcm-latex-template/fonts/SimHei.ttf",
        Path("/System/Library/Fonts/Hiragino Sans GB.ttc"),
        Path("/System/Library/Fonts/STHeiti Medium.ttc"),
    ]
    font_path = next((path for path in font_candidates if path.exists()), None)
    if font_path is not None:
        font_manager.fontManager.addfont(font_path)
        chinese_font = font_manager.FontProperties(fname=font_path).get_name()
        plt.rcParams["font.sans-serif"] = [
            chinese_font,
            "Arial",
            "DejaVu Sans",
            "Liberation Sans",
        ]
    plt.rcParams.update(
        {
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "font.size": 8,
            "axes.linewidth": 0.8,
            "axes.spines.right": False,
            "axes.spines.top": False,
            "axes.unicode_minus": False,
        }
    )


def add_panel_label(ax, label):
    from matplotlib.transforms import ScaledTranslation

    offset = ScaledTranslation(-10 / 72, 3 / 72, ax.figure.dpi_scale_trans)
    ax.text(
        0,
        1,
        label,
        transform=ax.transAxes + offset,
        fontsize=9,
        fontweight="bold",
        ha="left",
        va="bottom",
    )


def load_attachment(path):
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook["每秒环境数据"]
        data = np.asarray(list(sheet.values)[1:], dtype=float)
    finally:
        workbook.close()

    if data.ndim != 2 or data.shape[1] < 3:
        raise ValueError("插值文件应至少包含时间、温度和水分浓度三列。")
    data = data[:, :3]
    if not np.isfinite(data).all():
        raise ValueError("插值文件包含空值或非有限数值。")
    if not np.all(np.diff(data[:, 0]) > 0):
        raise ValueError("插值文件的时间必须严格递增。")
    return data[:, 0], data[:, 1], data[:, 2]


def regression_slope_per_hour(time_seconds, values):
    time_hours = time_seconds / 3600.0
    centered_time = time_hours - np.mean(time_hours)
    denominator = np.dot(centered_time, centered_time)
    if denominator == 0:
        raise ValueError("回归窗口内至少需要两个不同的时间点。")
    return float(np.dot(centered_time, values - np.mean(values)) / denominator)


def find_plateau_start(time, temperature):
    tail_mask = time >= time[-1] - PLATEAU_TAIL_SECONDS
    plateau_temperature = float(np.median(temperature[tail_mask]))

    condition = np.zeros(len(time), dtype=bool)
    slopes = np.full(len(time), np.nan)
    deviations = np.full(len(time), np.nan)

    for i, start in enumerate(time):
        window_mask = (time >= start) & (time <= start + SLOPE_WINDOW_SECONDS)
        if time[window_mask][-1] < start + SLOPE_WINDOW_SECONDS:
            continue
        window_temperature = temperature[window_mask]
        slopes[i] = regression_slope_per_hour(time[window_mask], window_temperature)
        deviations[i] = float(
            np.max(np.abs(window_temperature - plateau_temperature))
        )
        condition[i] = (
            abs(slopes[i]) <= SLOPE_LIMIT_C_PER_HOUR
            and deviations[i] <= PLATEAU_BAND_C
        )

    for i, start in enumerate(time):
        sustain_mask = (time >= start) & (time <= start + SUSTAIN_SECONDS)
        if time[sustain_mask][-1] < start + SUSTAIN_SECONDS:
            continue
        if np.all(condition[sustain_mask]):
            return i, plateau_temperature, slopes[i], deviations[i]

    raise RuntimeError("在给定判据下未找到近似恒温起点。")


def run_alignment_audit(fig, output_stem):
    skill_scripts = Path.home() / ".codex/skills/nature-figure/scripts"
    if skill_scripts.exists():
        sys.path.insert(0, str(skill_scripts))
    try:
        from audit_panel_alignment import require_matplotlib_panel_alignment
    except ImportError:
        return

    require_matplotlib_panel_alignment(
        fig,
        json_out=str(output_stem.with_suffix(".alignment.json")),
        overlay_svg=str(output_stem.with_suffix(".alignment.svg")),
        tolerance_pt=1.5,
        gutter_tolerance_pt=1.5,
        require_panel_labels=True,
        strict=True,
    )


def make_figure(time, temperature, moisture, plateau_result, output_stem):
    index, plateau_temperature, slope, deviation = plateau_result
    time_hours = time / 3600.0
    plateau_hours = time_hours[index]

    fig, axes = plt.subplots(
        2,
        1,
        figsize=(7.2, 5.4),
        sharex=True,
        constrained_layout=True,
    )
    colors = {"temperature": "#0F4D92", "moisture": "#42949E", "point": "#B64342"}

    axes[0].plot(
        time_hours,
        temperature,
        color=colors["temperature"],
        linewidth=1.6,
    )
    axes[0].scatter(
        plateau_hours,
        temperature[index],
        s=28,
        color=colors["point"],
        edgecolor="white",
        linewidth=0.7,
        zorder=4,
    )
    axes[0].axhline(
        plateau_temperature,
        color="#767676",
        linewidth=0.9,
        linestyle="--",
    )
    axes[0].text(
        0.08,
        plateau_temperature + 0.7,
        f"末1小时平台估计：{plateau_temperature:.3f} °C",
        color="#4D4D4D",
        fontsize=7,
    )
    axes[0].text(
        plateau_hours + 0.08,
        31.0,
        f"近似恒温起点\n{plateau_hours:.2f} h（{int(time[index])} s）",
        color=colors["point"],
        fontsize=7.5,
        ha="left",
        va="bottom",
    )
    axes[0].set_ylabel("烘房温度（°C）")
    axes[0].set_title("烘房温度及近似恒温起点", loc="left", fontweight="bold")
    add_panel_label(axes[0], "a")

    axes[1].plot(
        time_hours,
        moisture,
        color=colors["moisture"],
        linewidth=1.6,
    )
    axes[1].scatter(
        plateau_hours,
        moisture[index],
        s=28,
        color=colors["point"],
        edgecolor="white",
        linewidth=0.7,
        zorder=4,
    )
    axes[1].set_xlabel("时间（h）")
    axes[1].set_ylabel("烘房水分浓度（kg/kg）")
    axes[1].set_title("烘房水分浓度变化", loc="left", fontweight="bold")
    add_panel_label(axes[1], "b")

    for ax in axes:
        ax.axvline(
            plateau_hours,
            color=colors["point"],
            linewidth=1.0,
            linestyle=":",
        )
        ax.axvspan(
            plateau_hours,
            time_hours[-1],
            color="#FFD700",
            alpha=0.10,
            linewidth=0,
        )
        ax.grid(axis="y", color="#D9D9D9", linewidth=0.6, alpha=0.7)
        ax.set_xlim(time_hours[0], time_hours[-1])

    run_alignment_audit(fig, output_stem)
    fig.savefig(output_stem.with_suffix(".svg"), bbox_inches="tight")
    fig.savefig(output_stem.with_suffix(".pdf"), bbox_inches="tight")
    fig.savefig(output_stem.with_suffix(".png"), dpi=600, bbox_inches="tight")
    fig.savefig(output_stem.with_suffix(".tiff"), dpi=600, bbox_inches="tight")
    plt.close(fig)

    print(f"近似恒温起点：{plateau_hours:.4f} h（{int(time[index])} s）")
    print(f"该点烘房温度：{temperature[index]:.4f} °C")
    print(f"末1小时温度中位数：{plateau_temperature:.4f} °C")
    print(f"起点后30分钟回归斜率：{slope:.4f} °C/h")
    print(f"起点后30分钟最大平台偏差：{deviation:.4f} °C")
    print(f"该点烘房水分浓度：{moisture[index]:.5f} kg/kg")


def main():
    output_folder = Path(__file__).resolve().parent
    project_root = output_folder.parent.parent
    source = output_folder / "附件1_每秒分段线性插值.xlsx"
    output_stem = output_folder / "attachment1_conditions_plateau"

    configure_plot_style(project_root)
    time, temperature, moisture = load_attachment(source)
    plateau_result = find_plateau_start(time, temperature)
    make_figure(
        time,
        temperature,
        moisture,
        plateau_result,
        output_stem,
    )


if __name__ == "__main__":
    main()
