# CUMCM 2026 A 题 · 圆柱形药材热湿耦合干燥

本项目研究圆柱形药材在干燥过程中的温度和含水率变化，包含四问的数值求解、结果工作簿、模型检验及论文。

| 路径 | 内容 |
| --- | --- |
| [Latex_template2/](Latex_template2/) | 最终版 LaTeX 源稿、图表、附录代码和 [论文 PDF](Latex_template2/cumcm.pdf) |
| [CUMCM2026Problems/A题/](CUMCM2026Problems/A题/) | A 题题面和附件 |
| [result/pre/](result/pre/) | 题目附件的预处理与插值 |
| [result/Q1/](result/Q1/) 至 [result/Q4/](result/Q4/) | 各问的求解脚本、结果与验证 |
| [result/analysis/](result/analysis/) | 综合模型检验与敏感性分析 |

## 运行求解代码

在仓库根目录使用 Python 3.14 和 uv 安装锁定的依赖，并运行现有单元测试。

```bash
uv sync --locked
for question in Q2 Q3 Q4; do
  uv run python -m unittest discover -s "result/$question" -p 'test_*.py'
done
```

主计算入口为各问目录中的 `solve_*.py`。第三问使用第二问结果作为初值，并读取预处理的环境数据。各问的计算配置、输出及验证说明见对应目录。部分求解脚本会覆盖目录中已有的结果工作簿。

## 编译论文

论文使用 XeLaTeX 和 BibTeX。字体配置见源稿开头，默认使用 macOS 的宋体、黑体及 Times New Roman，也支持源稿中指定的本地字体文件。

```bash
cd Latex_template2
latexmk -xelatex cumcm.tex
```
