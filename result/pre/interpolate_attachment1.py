from pathlib import Path

import numpy as np
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


def main():
    folder = Path(__file__).resolve().parent
    source = folder.parent.parent / "CUMCM2026Problems/A题/附件/附件1.xlsx"
    output = folder / "附件1_每秒分段线性插值.xlsx"

    workbook = load_workbook(source, read_only=True, data_only=True)
    data = np.asarray(list(workbook.active.values)[1:], dtype=float)
    workbook.close()
    time = data[:, 0]
    if not np.isfinite(data).all() or not np.all(np.diff(time) > 0):
        raise ValueError("原始数据必须为有限数值，时间必须严格递增。")
    if time[0] != int(time[0]) or time[-1] != int(time[-1]):
        raise ValueError("本脚本要求时间范围的首尾为整数秒。")

    seconds = np.arange(int(time[0]), int(time[-1]) + 1)
    temperature = np.interp(seconds, time, data[:, 1])
    moisture = np.interp(seconds, time, data[:, 2])

    # 检查原始采样点数值保持一致。
    indices = np.searchsorted(seconds, time)
    if np.array_equal(seconds[indices], time):
        assert np.allclose(temperature[indices], data[:, 1], rtol=0, atol=1e-12)
        assert np.allclose(moisture[indices], data[:, 2], rtol=0, atol=1e-12)

    result = Workbook()
    sheet = result.active
    sheet.title = "每秒环境数据"
    sheet.append(["时间（s）", "烘房温度（°C）", "烘房水分浓度（kg/kg）"])
    for t, temp, water in zip(seconds, temperature, moisture):
        sheet.append([int(t), round(float(temp), 5), round(float(water), 5)])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for cell in sheet[1]:
        cell.font = Font(name="Arial", bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="24476A")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    sheet.row_dimensions[1].height = 26
    for column, width in [("A", 16), ("B", 24), ("C", 32)]:
        sheet.column_dimensions[column].width = width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.font = Font(name="Arial", size=11)
        row[0].number_format = "0"
        row[1].number_format = "0.00000"
        row[2].number_format = "0.00000"

    notes = result.create_sheet("处理说明")
    for row in [
        ("项目", "说明"),
        ("来源", "CUMCM2026Problems/A题/附件/附件1.xlsx，Sheet1，A1:C242"),
        ("方法", "分别对烘房温度和水分浓度进行分段线性插值。"),
        ("公式", "f(t)=f_i+(f_{i+1}-f_i)*(t-t_i)/(t_{i+1}-t_i)"),
        ("时间范围", f"{seconds[0]}—{seconds[-1]} s，包含两端，每1 s一行"),
        ("原始数据点数", len(data)),
        ("插值后数据点数", len(seconds)),
        ("数值精度", "完成插值后统一舍入到5位小数，存储与显示均采用5位小数。"),
        ("第一问使用范围", "选取0—1800 s；其他时段供后续问题使用。"),
        ("含义", "水分浓度沿用附件定义，不转换为相对湿度。"),
        ("边界", "仅补齐采样点之间的估计值，不外推，不代表每秒实测数据。"),
        ("更新方式", "修改原始附件后重新运行Python脚本；本文件为数值结果。"),
    ]:
        notes.append(row)
    notes.column_dimensions["A"].width = 24
    notes.column_dimensions["B"].width = 90
    for row in notes:
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        notes.row_dimensions[row[0].row].height = 32
    result.save(output)
    print(f"已生成：{output}")
    print(f"原始{len(data)}个点 → 每秒{len(seconds)}个点。")


if __name__ == "__main__":
    main()
