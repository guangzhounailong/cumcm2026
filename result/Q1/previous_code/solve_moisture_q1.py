"""第一问：径向有限体积、后向欧拉和Picard迭代计算干基含水率。

固定半径，忽略端面，采用题设浓度差有效传质边界。
支持指定径向分段数和时间步长，采用相同的离散公式。
"""

from pathlib import Path

import numpy as np
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


def load_environment_moisture():
    # 旧文件原来位于 result 目录；现在放入 previous_code，故只调整附件路径。
    source = Path(__file__).resolve().parent.parent / "附件1_每秒分段线性插值.xlsx"
    workbook = load_workbook(source, read_only=True, data_only=True)
    try:
        sheet = workbook["每秒环境数据"]
        data = np.asarray(
            list(sheet.iter_rows(min_row=2, max_row=1802, max_col=3, values_only=True)),
            dtype=float,
        )
    finally:
        workbook.close()

    if not np.array_equal(data[:, 0], np.arange(1801)):
        raise ValueError("环境数据必须按顺序包含0—1800秒，每秒一行。")
    if not np.isfinite(data[:, 2]).all() or np.any(data[:, 2] <= 0):
        raise ValueError("环境水分浓度必须为有限正数。")
    return data[:, 2]


def solve_moisture(environment_moisture, cells=20, dt=1.0):
    """返回时间(s)、半径(m)、干基含水率(kg/kg，行时间、列半径)。"""
    radius = 0.02
    dr = radius / cells
    transfer = 8e-7
    tolerance, max_iterations = 1e-10, 100

    r = np.arange(cells + 1) * dr
    environment_time = np.arange(len(environment_moisture))
    time = np.arange(round(environment_time[-1] / dt) + 1) * dt
    environment_moisture = np.interp(time, environment_time, environment_moisture)

    moisture = np.empty((len(time), len(r)))
    moisture[0] = 2.55

    inner = np.maximum(0.0, r - dr / 2)
    outer = np.minimum(radius, r + dr / 2)
    weight = (outer**2 - inner**2) / 2
    exchange = radius * transfer / weight[-1]

    def build_matrix(concentration):
        diffusion = 7e-9 * np.exp(-0.89 / concentration)
        face_diffusion = (
            2
            * diffusion[:-1]
            * diffusion[1:]
            / (diffusion[:-1] + diffusion[1:])
        )
        conductance = outer[:-1] * face_diffusion / dr
        inward = np.zeros(len(r))
        outward = np.zeros(len(r))
        inward[1:] = conductance / weight[1:]
        outward[:-1] = conductance / weight[:-1]

        matrix = np.diag(1 + dt * (inward + outward))
        matrix += np.diag(-dt * inward[1:], -1)
        matrix += np.diag(-dt * outward[:-1], 1)
        matrix[-1, -1] += dt * exchange
        return matrix

    for n in range(len(time) - 1):
        rhs = moisture[n].copy()
        rhs[-1] += dt * exchange * environment_moisture[n + 1]
        guess = moisture[n].copy()
        for _ in range(max_iterations):
            value = np.linalg.solve(build_matrix(guess), rhs)
            if not np.isfinite(value).all() or np.any(value <= 0):
                raise RuntimeError(f"第{time[n + 1]:g}秒出现无效含水率。")
            update = np.max(np.abs(value - guess))
            if update <= tolerance:
                residual = np.max(np.abs(build_matrix(value) @ value - rhs))
                if residual <= tolerance:
                    moisture[n + 1] = value
                    break
            guess = value
        else:
            raise RuntimeError(f"第{time[n + 1]:g}秒Picard迭代未收敛。")

    return time, r, moisture


def save_moisture(time, radius, moisture, sheet_name="水分浓度"):
    output = Path(__file__).resolve().parent / "第一问_水分浓度结果.xlsx"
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
    for second, values in zip(time, moisture):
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
    time, radius, moisture = solve_moisture(load_environment_moisture())
    indices = [0, 5, 10, 15, 20]
    print("干基含水率（kg/kg）；列为距轴线的径向距离")
    print("时间/s" + "".join(f"{radius[i] * 100:>12.1f} cm" for i in indices))
    for second in (100, 300, 600, 900, 1200, 1500, 1800):
        print(
            f"{second:>6}"
            + "".join(f"{moisture[second, i]:>15.4f}" for i in indices)
        )

    output = save_moisture(time, radius, moisture)
    print(f"计算完成：{len(time)}个时刻 × {len(radius)}个径向节点。")
    print(f"已保存：{output}")

    for cells, dt in [(40, 0.5), (80, 0.25)]:
        fine_time, fine_radius, fine_values = solve_moisture(
            load_environment_moisture(), cells, dt
        )
        sheet_name = f"{cells}段_{dt:g}秒"
        time_stride, radius_stride = round(1 / dt), cells // 20
        save_moisture(
            fine_time[::time_stride],
            fine_radius[::radius_stride],
            fine_values[::time_stride, ::radius_stride],
            sheet_name,
        )
        print(f"已保存{sheet_name}：1801个时刻 × 21个径向节点（每1秒、0.1 cm）。")


if __name__ == "__main__":
    main()
