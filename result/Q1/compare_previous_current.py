"""比较旧版三组离散结果与当前 N=640 最终结果。

比较对象均为已保存到 Excel 的四位小数结果，因此不会改写任何计算文件。
"""

from pathlib import Path

import numpy as np
from openpyxl import load_workbook


BASE = Path(__file__).resolve().parent
SAMPLE_TIMES = [100, 300, 600, 900, 1200, 1500, 1800]
SAMPLE_RADII = [0.0, 0.5, 1.0, 1.5, 2.0]


def read_sheet(path, sheet_name):
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook[sheet_name]
        radii = np.asarray(
            [cell.value for cell in next(sheet.iter_rows(min_row=1, max_row=1))[1:]],
            dtype=float,
        )
        rows = np.asarray(
            list(sheet.iter_rows(min_row=2, values_only=True)), dtype=float
        )
    finally:
        workbook.close()
    return rows[:, 0], radii, rows[:, 1:]


def align_with_current(old_time, old_radius, old_values, new_time, new_radius, new_values):
    time_lookup = {float(value): i for i, value in enumerate(new_time)}
    radius_lookup = {round(float(value), 6): i for i, value in enumerate(new_radius)}
    old_time_indices = [i for i, value in enumerate(old_time) if value in time_lookup]
    new_time_indices = [time_lookup[float(old_time[i])] for i in old_time_indices]
    new_radius_indices = [radius_lookup[round(float(value), 6)] for value in old_radius]
    return (
        old_time[old_time_indices],
        old_radius,
        old_values[np.ix_(old_time_indices, range(len(old_radius)))],
        new_values[np.ix_(new_time_indices, new_radius_indices)],
    )


def compare_field(label, legacy_file, current_sheet, legacy_first_sheet):
    new_time, new_radius, new_values = read_sheet(BASE / "result1.xlsx", current_sheet)
    print(f"\n{label}：旧版结果与当前 N=640 结果的绝对差")
    print("旧版方案             全表最大差       35个论文点最大差    最大差位置(t, r)")

    for sheet_name in [legacy_first_sheet, "40段_0.5秒", "80段_0.25秒"]:
        old_time, old_radius, old_values = read_sheet(BASE / legacy_file, sheet_name)
        times, radii, old_aligned, new_aligned = align_with_current(
            old_time, old_radius, old_values, new_time, new_radius, new_values
        )
        difference = np.abs(old_aligned - new_aligned)
        location = np.unravel_index(np.argmax(difference), difference.shape)

        time_indices = [int(np.where(times == value)[0][0]) for value in SAMPLE_TIMES]
        radius_indices = [
            int(np.where(np.isclose(radii, value))[0][0]) for value in SAMPLE_RADII
        ]
        paper_difference = difference[np.ix_(time_indices, radius_indices)]
        print(
            f"{sheet_name:<20}"
            f"{difference.max():>14.4f}"
            f"{paper_difference.max():>18.4f}"
            f"      ({times[location[0]]:g}s, {radii[location[1]]:g}cm)"
        )


def main():
    compare_field("温度（°C）", "第一问_温度结果.xlsx", "温度", "温度")
    compare_field(
        "干基含水率", "第一问_水分浓度结果.xlsx", "水分浓度", "水分浓度"
    )
    print("\n说明：旧版工作簿含0秒，当前模板从1秒开始；比较时自动取共同的1—1800秒。")


if __name__ == "__main__":
    main()
