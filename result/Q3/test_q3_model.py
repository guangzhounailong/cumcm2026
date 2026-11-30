"""验证Q2继承、边界切换、离散等价和全域终点定位。"""

import unittest

import numpy as np

import solve_moisture_q3 as q3


class Q3ModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.environment = q3.q2.load_environment(14400)

    def test_restart_preserves_q2_nodes(self):
        temperature, moisture, history = q3.load_restart(80)
        self.assertEqual(history.shape, (180, 21))
        np.testing.assert_array_equal(moisture[::4], history[-1])
        self.assertEqual(temperature[0], 49.8495)
        self.assertEqual(temperature[-1], 49.9664)
        self.assertEqual(moisture[0], 1.7662)
        self.assertEqual(moisture[-1], 1.0081)

    def test_mean_uses_duration_weighted_interpolated_data(self):
        means = q3.plateau_means(self.environment)
        start = q3.q2.PLATEAU_START_SECONDS
        for values, mean in zip((self.environment.temperature, self.environment.moisture), means):
            expected = (values[start] / 2 + values[start + 1:14400].sum()
                        + values[14400] / 2) / (14400 - start)
            self.assertAlmostEqual(mean, expected, places=12)
        self.assertEqual([round(v, 4) for v in means], [50.0020, 0.0500])

    def test_boundary_switch_is_after_four_hours(self):
        means = q3.plateau_means(self.environment)
        self.assertEqual(q3.boundary(14400, self.environment, means),
                         (self.environment.temperature[-1], self.environment.moisture[-1]))
        self.assertEqual(q3.boundary(14400.1, self.environment, means), means)
        self.assertEqual(q3.boundary(200000, self.environment, means), means)

    def test_stepper_matches_original_q2_solver(self):
        environment = q3.q2.load_environment(4)
        reference = q3.q2.solve_coupled(environment, output_seconds=4, cells=40, dt=0.5)
        stepper = q3.Stepper(40)
        temperature = np.full(41, q3.q2.INITIAL_TEMPERATURE)
        moisture = np.full(41, q3.q2.INITIAL_MOISTURE)
        for second in np.arange(0.5, 4.1, 0.5):
            temperature, moisture = stepper.advance(
                temperature, moisture, 0.5, q3.boundary(second, environment, (50, 0.05)))
        np.testing.assert_allclose(temperature[::2], reference.temperature[-1], atol=1e-12, rtol=0)
        np.testing.assert_allclose(moisture[::2], reference.moisture[-1], atol=1e-12, rtol=0)

    def test_uniform_equilibrium_is_preserved(self):
        stepper = q3.Stepper(80)
        temperature, moisture = stepper.advance(np.full(81, 50.0), np.full(81, 0.05), 10, (50, 0.05))
        np.testing.assert_allclose(temperature, 50, atol=1e-10, rtol=0)
        np.testing.assert_allclose(moisture, 0.05, atol=1e-12, rtol=0)

    def test_event_uses_wettest_node_and_returns_safe_upper_bound(self):
        class LinearStepper:
            def advance(self, temperature, moisture, dt, ambient, flux="harmonic"):
                return temperature, moisture - dt * 0.001

        # 最湿点在中间；只检查中心会过早停机。
        initial = np.array([0.16, 0.17, 0.155])
        end, _, moisture, bracket = q3.locate_finish(
            LinearStepper(), np.full(3, 50.0), initial, 20000, 30,
            self.environment, (50, 0.05), 0.001)
        self.assertLess(np.max(moisture), 0.15)
        self.assertLessEqual(bracket[0], 20020)
        self.assertGreaterEqual(end, 20020)
        self.assertLessEqual(bracket[1] - bracket[0], 0.001)

    def test_integrated_flux_matches_high_order_quadrature(self):
        c = np.array([0.15, 0.05, 0.05])
        t = np.array([50.0, 50.0, 50.0])
        nodes, weights = np.polynomial.legendre.leggauss(64)
        samples = c[:-1] + (nodes[:, None] + 1) / 2 * np.diff(c)
        expected = weights / 2 @ q3.q2.moisture_diffusivity(samples, 50.0)
        np.testing.assert_allclose(q3.integrated_diffusivity(c, t), expected, rtol=1e-10, atol=0)

    def test_integrated_step_conserves_moisture_balance(self):
        stepper = q3.Stepper(80)
        c = np.linspace(0.2, 0.06, 81)
        _, new_c = stepper.advance(np.full(81, 50.0), c, 10, (50, 0.05), flux="integral")
        storage_change = np.dot(new_c - c, stepper.weight)
        outward_loss = 10 * q3.q2.RADIUS * q3.q2.MASS_TRANSFER_COEFFICIENT * (new_c[-1] - 0.05)
        self.assertAlmostEqual(storage_change, -outward_loss, delta=1e-15)


if __name__ == "__main__":
    unittest.main()
