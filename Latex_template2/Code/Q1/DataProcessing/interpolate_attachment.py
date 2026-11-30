"""把稀疏的环境记录补成逐秒数据。"""

from pathlib import Path
import numpy as np
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

def main():
    folder = Path(__file__).resolve().parent
    source = folder.parents[2] / "Data" / "附件1.xlsx"
    output = folder.parents[2] / "Data"/ "OriginalData1.xlsx"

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

    # 确认插值没有改动原始采样点。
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

    result.save(output)
    print(f"已生成：{output}")
    print(f"原始{len(data)}个点 → 每秒{len(seconds)}个点。")

if __name__ == "__main__":
    main()
