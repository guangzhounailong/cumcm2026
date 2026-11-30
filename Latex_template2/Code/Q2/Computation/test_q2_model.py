"""问题二求解器的最小回归测试。"""

import unittest

import numpy as np

from q2_model import (
    INITIAL_MOISTURE,
    INITIAL_TEMPERATURE,
    load_environment,
    moisture_diffusivity,
    solve_coupled,
    thermal_conductivity,
)


class Q2ModelTest(unittest.TestCase):
    def test_material_properties_are_positive(self):
        moisture = np.array([0.1, 1.0, 2.55])
        temperature = np.array([28.0, 40.0, 50.0])
        self.assertTrue(np.all(thermal_conductivity(moisture) > 0))
        self.assertTrue(np.all(moisture_diffusivity(moisture, temperature) > 0))

    def test_environment_comes_from_interpolated_file(self):
        environment = load_environment(output_seconds=10)
        np.testing.assert_array_equal(environment.time, np.arange(11))
        self.assertEqual(environment.temperature[0], 28.0)
        self.assertAlmostEqual(environment.moisture[0], 0.01963, places=8)

    def test_short_coupled_solution_is_finite_and_has_expected_shape(self):
        environment = load_environment(output_seconds=10)
        solution = solve_coupled(
            environment, output_seconds=10, cells=20, dt=1.0
        )
        self.assertEqual(solution.temperature.shape, (11, 21))
        self.assertEqual(solution.moisture.shape, (11, 21))
        np.testing.assert_allclose(solution.temperature[0], INITIAL_TEMPERATURE)
        np.testing.assert_allclose(solution.moisture[0], INITIAL_MOISTURE)
        self.assertTrue(np.isfinite(solution.temperature).all())
        self.assertTrue(np.isfinite(solution.moisture).all())
        self.assertTrue(np.all(solution.moisture > 0))
        self.assertGreaterEqual(solution.temperature[-1, -1], solution.temperature[-1, 0])
        self.assertLessEqual(solution.moisture[-1, -1], solution.moisture[-1, 0])

    def test_cells_must_match_output_grid(self):
        environment = load_environment(output_seconds=1)
        with self.assertRaises(ValueError):
            solve_coupled(environment, output_seconds=1, cells=21, dt=1.0)


if __name__ == "__main__":
    unittest.main()
