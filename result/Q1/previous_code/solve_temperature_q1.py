"""第一问：一维径向传热，有限体积法与隐式时间推进。

假设物性和半径不变，忽略轴向传热、蒸发吸热及内部热源。
只计算温度并导出 Excel，不进行网格或时间步长收敛检查。
"""

from pathlib import Path

import numpy as np
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


def load_environment_temperature():
    """读取现有插值结果的前1801行，对应0—1800秒。"""
    # 旧文件原来位于 result 目录；现在放入 previous_code，故只调整附件路径。
    source = Path(__file__).resolve().parent.parent / "附件1_每秒分段线性插值.xlsx"
    workbook = load_workbook(source, read_only=True, data_only=True)
    try:
        sheet = workbook["每秒环境数据"]
        data = np.asarray(
            list(sheet.iter_rows(min_row=2, max_row=1802, max_col=2, values_only=True)),
            dtype=float,
        )
    finally:
        workbook.close()

    if not np.array_equal(data[:, 0], np.arange(1801)):
        raise ValueError("环境数据必须按顺序包含0—1800秒，每秒一行。")
    if not np.isfinite(data[:, 1]).all():
        raise ValueError("环境温度包含空值或非有限数值。")
    return data[:, 1]


def solve_temperature(environment_temperature, cells=20, dt=1.0):
    """返回时间(s)、半径(m)和温度数组(°C，行是时间，列是半径)。"""
    radius = 0.02
    density, specific_heat = 820.0, 2600.0
    conductivity, convection = 0.36, 25.0

    dr = radius / cells
    r = np.arange(cells + 1) * dr
    environment_time = np.arange(len(environment_temperature))
    time = np.arange(round(environment_time[-1] / dt) + 1) * dt
    environment_temperature = np.interp(
        time, environment_time, environment_temperature
    )

    temperature = np.empty((len(time), len(r)))
    temperature[0] = 28.0

    inner = np.maximum(0.0, r - dr / 2)
    outer = np.minimum(radius, r + dr / 2)
    weight = (outer**2 - inner**2) / 2
    capacity = density * specific_heat * weight / dt
    inward = conductivity * inner / dr
    outward = conductivity * outer / dr
    surface_exchange = convection * radius

    matrix = np.zeros((len(r), len(r)))
    matrix[0, 0] = capacity[0] + outward[0]
    matrix[0, 1] = -outward[0]
    for i in range(1, len(r) - 1):
        matrix[i, i - 1] = -inward[i]
        matrix[i, i] = capacity[i] + inward[i] + outward[i]
        matrix[i, i + 1] = -outward[i]
    matrix[-1, -2] = -inward[-1]
    matrix[-1, -1] = capacity[-1] + inward[-1] + surface_exchange

    for n in range(len(time) - 1):
        rhs = capacity * temperature[n]
        rhs[-1] += surface_exchange * environment_temperature[n + 1]
        temperature[n + 1] = np.linalg.solve(matrix, rhs)

    return time, r, temperature


def save_temperature(time, radius, temperature, sheet_name="温度"):
    """在脚本目录保存温度结果，A列为秒，第一行为径向距离(cm)。"""
    output = Path(__file__).resolve().parent / "第一问_温度结果.xlsx"
    workbook = load_workbook(output) if output.exists() else Workbook()

    if sheet_name in workbook.sheetnames:
        del workbook[sheet_name]
    sheet = workbook.create_sheet(sheet_name)
    if "Sheet" in workbook.sheetnames:
        del workbook["Sheet"]

    sheet.append(
        ["时间（s）/半径（cm）"]
        + [round(float(r * 100), 6) for r in radius]
    )
    for second, values in zip(time, temperature):
        sheet.append([float(second)] + [round(float(value), 4) for value in values])

    sheet.freeze_panes = "B2"
    sheet.column_dimensions["A"].width = 26
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="24476A")
        cell.alignment = Alignment(horizontal="center")
    for column in sheet.iter_cols(min_col=2):
        sheet.column_dimensions[column[0].column_letter].width = 12
        column[0].number_format = "0.###"
        for cell in column[1:]:
            cell.number_format = "0.0000"

    workbook.save(output)
    return output


def main():
    environment_temperature = load_environment_temperature()
    time, radius, temperature = solve_temperature(environment_temperature)

    indices = [0, 5, 10, 15, 20]
    print("药材温度（°C）；列为距轴线的径向距离")
    print("时间/s" + "".join(f"{radius[i] * 100:>12.1f} cm" for i in indices))
    for second in (100, 300, 600, 900, 1200, 1500, 1800):
        print(
            f"{second:>6}"
            + "".join(f"{temperature[second, i]:>15.4f}" for i in indices)
        )

    output = save_temperature(time, radius, temperature)
    print(f"计算完成：{len(time)}个时刻 × {len(radius)}个径向节点。")
    print(f"已保存：{output}")

    for cells, dt in [(40, 0.5), (80, 0.25)]:
        fine_time, fine_radius, fine_values = solve_temperature(
            load_environment_temperature(), cells, dt
        )
        sheet_name = f"{cells}段_{dt:g}秒"
        time_stride, radius_stride = round(1 / dt), cells // 20
        save_temperature(
            fine_time[::time_stride],
            fine_radius[::radius_stride],
            fine_values[::time_stride, ::radius_stride],
            sheet_name,
        )
        print(f"已保存{sheet_name}：1801个时刻 × 21个径向节点（每1秒、0.1 cm）。")


if __name__ == "__main__":
    main()
