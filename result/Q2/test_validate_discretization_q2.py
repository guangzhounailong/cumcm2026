"""问题二离散参数验证脚本的单元测试。"""

import unittest

import numpy as np

from q2_model import Solution
from validate_discretization_q2 import (
    CURRENT,
    Q1_PARAMETERS,
    comparison_metrics,
    work_units,
)


class DiscretizationValidationTest(unittest.TestCase):
    def test_q1_parameters_require_over_250_times_the_work_units(self):
        ratio = work_units(Q1_PARAMETERS, 10_800) / work_units(CURRENT, 10_800)
        self.assertGreater(ratio, 250)

    def test_identical_solutions_have_zero_difference(self):
        time = np.arange(10_801)
        radius = np.linspace(0.0, 0.02, 21)
        temperature = np.full((10_801, 21), 30.0)
        moisture = np.full((10_801, 21), 2.0)
        solution = Solution(time, radius, temperature, moisture, 1)

        metrics = comparison_metrics(solution, solution)

        for key, value in metrics.items():
            self.assertEqual(value, 0, key)

    def test_short_solution_cannot_be_used_for_paper_point_accuracy(self):
        time = np.arange(11)
        radius = np.linspace(0.0, 0.02, 21)
        temperature = np.full((11, 21), 30.0)
        moisture = np.full((11, 21), 2.0)
        solution = Solution(time, radius, temperature, moisture, 1)

        with self.assertRaises(ValueError):
            comparison_metrics(solution, solution)


if __name__ == "__main__":
    unittest.main()
