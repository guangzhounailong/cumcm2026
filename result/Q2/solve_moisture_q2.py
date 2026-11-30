"""单独求解并输出问题二的水分浓度结果。"""

from q2_model import (
    FINAL_CELLS,
    FINAL_DT,
    OUTPUT_RADIAL_POINTS,
    OUTPUT_SECONDS,
    load_environment,
    print_selected_table,
    print_stage_definition,
    solve_coupled,
    write_result_sheet,
)


def main():
    solution = solve_coupled(load_environment())
    print_stage_definition()
    print_selected_table(
        "药材干基含水率（kg/kg）", solution, solution.moisture
    )
    output = write_result_sheet(
        "水分浓度", solution.time, solution.radius, solution.moisture
    )
    print(
        f"计算完成：内部{FINAL_CELLS}段、时间步长{FINAL_DT:g}秒，"
        f"Picard每步最多使用{solution.max_picard_iterations}次迭代；"
        f"输出{OUTPUT_SECONDS}个时刻 × {OUTPUT_RADIAL_POINTS}个径向节点。"
    )
    print(f"已更新水分浓度工作表：{output}")


if __name__ == "__main__":
    main()
