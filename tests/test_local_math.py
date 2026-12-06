from __future__ import annotations

import unittest

from snugger.calculator import calculate_request
from snugger.polynomial import plot_request, sample_plot


class LocalMathTests(unittest.TestCase):
    def test_exact_expansion_differentiation_and_integration(self) -> None:
        examples = {
            "Expand (x + 1)(x - 1)": "x^2 − 1",
            "Find the derivative of (1/2)x^4 - 3x with respect to x": "2x^3 − 3",
            "differentiate (x + 1)^3": "3x^2 + 6x + 3",
            "integrate 6x² - 2 dx": "2x^3 − 2x + C",
            "integrate x^2 dx from -3 to 3": "18",
            "integral of x from 2 to 1/2": "-15/8",
        }
        for request, expected in examples.items():
            with self.subTest(request=request):
                self.assertTrue(calculate_request(request).startswith(f"**{expected}**"))

    def test_rational_statistics_distinguish_sample_and_population(self) -> None:
        examples = {
            "Calculate the mean of [0.25, 1/2, 0.75]": "Mean: 1/2",
            "Median of 7, 2, 4, 1": "Median: 3",
            "Sample variance of 1, 2, 3": "Sample variance: 1",
            "Population variance of 1, 2, 3": "Population variance: 2/3",
            "Population standard deviation of 1, 3": "Population standard deviation: 1",
        }
        for request, expected in examples.items():
            with self.subTest(request=request):
                self.assertTrue(calculate_request(request).startswith(f"**{expected}**"))

    def test_rejects_unsupported_or_excessive_work(self) -> None:
        for request in (
            "differentiate os.system('whoami')", "integrate 1/x", "integrate x from 0 to x",
            "expand x^5000", "expand (9^24)^24", "expand x/(1-1)",
            "mean of 2, 3, missing", "median of 1, " + "9" * 4000,
        ):
            with self.subTest(request=request[:100]):
                self.assertIsNone(calculate_request(request))

    def test_plotting_samples_exact_polynomial_at_endpoints_and_origin(self) -> None:
        self.assertEqual(plot_request("Plot y = x^2 from -3 to 3"), ("x^2", "-3", "3"))
        self.assertIsNone(plot_request("Plot the results of this study"))
        points = sample_plot("x^2", "-3", "3")
        self.assertEqual(len(points), 161)
        self.assertEqual((points[0], points[80], points[-1]), ((-3, 9), (0, 0), (3, 9)))
        with self.assertRaises(ValueError):
            sample_plot("x^2", "3", "3")
