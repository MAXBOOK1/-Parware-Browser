import unittest
from parware.navigation import NavigationState


class NavigationTests(unittest.TestCase):
    def test_overlapping_navigation_ignores_old_events(self):
        state = NavigationState()
        state.start("10")
        state.start("11")
        self.assertFalse(state.fail("10", 7))
        self.assertFalse(state.complete("10", True))
        self.assertTrue(state.loading)
        self.assertTrue(state.complete("11", True))
        self.assertFalse(state.loading)
        self.assertEqual(state.message, "Page loaded")

    def test_error_is_retained_on_failure(self):
        state = NavigationState()
        state.start("7")
        self.assertTrue(state.fail("7", 14))
        self.assertTrue(state.complete("7", False))
        self.assertFalse(state.loading)
        self.assertIn("14", state.message)
