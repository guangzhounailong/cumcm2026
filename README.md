# 圆柱形药材热湿耦合干燥

全国大学生数学建模竞赛（CUMCM）2026 年 A 题的建模论文、Python 求解程序、题目附件和数值实验结果。

本文建立一维径向热湿耦合模型，计算圆柱形药材内部的温度和干基含水率。四问从固定几何与给定物性出发，逐步加入变物性、长时干燥和径向收缩。数值求解采用有限体积法，并通过网格与时间步长加密、质量守恒检查和敏感性分析检验结果。

## 模型与结果

| 问题 | 建模与计算 |
| --- | --- |
| [Q1](result/Q1/) | 在固定半径下计算温度和含水率随时间与径向位置的变化。 |
| [Q2](result/Q2/) | 引入温度和含水率相关的物性，联合迭代求解热湿分布。 |
| [Q3](result/Q3/) | 沿相邻节点的温湿状态路径积分求面扩散系数，计算固定半径下的干燥终点。 |
| [Q4](result/Q4/) | 用材料坐标将收缩区域映射至固定计算域，以固定干物质质量控制体建立水分守恒模型。 |

以全域最大干基含水率低于 0.15 kg/kg 为结束判据，Q3 的模拟干燥时长为 **57.4782 h**，Q4 为 **51.0964 h**。这两个结果分别对应各问的物性、几何和边界条件。

## 项目文件

| 路径 | 内容 |
| --- | --- |
| [论文 PDF](Latex_template2/cumcm.pdf) · [LaTeX 源码](Latex_template2/) | 完整论文、图表、参考文献与代码附录 |
| [题面与附件](CUMCM2026Problems/A题/) | A 题原始材料 |
| [数据预处理](result/pre/) | 环境数据的分段线性插值与绘图 |
| [模型检验](result/analysis/) | 网格与时间步长加密、守恒检查及敏感性分析 |

## 运行代码

在仓库根目录使用 Python 3.14 和 uv 安装依赖并执行现有测试。

```bash
uv sync --locked
for question in Q2 Q3 Q4; do
  uv run python -m unittest discover -s "result/$question" -p 'test_*.py'
done
```

各问的计算入口为对应目录中的 `solve_*.py`，例如 `uv run python result/Q3/solve_moisture_q3.py`。Q3 读取 Q2 的结果和预处理后的环境数据。重复运行求解脚本可能覆盖目录中的结果工作簿。各问的参数和验证细节见相应目录。

## 编译论文

需要 XeLaTeX、BibTeX 和 `latexmk`。默认字体配置使用 macOS 的宋体、黑体和 Times New Roman，也可以按 [源稿](Latex_template2/cumcm.tex) 开头的配置提供本地字体。

```bash
cd Latex_template2
latexmk -xelatex cumcm.tex
```
