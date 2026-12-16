import unittest
from parware.navigation import NavigationState
from parware.engine.network import navigation_failure


class NavigationTests(unittest.TestCase):
    def test_runtime_failure_classification_is_not_a_connectivity_probe(self):
        self.assertEqual(navigation_failure(2).category, "certificate")
        self.assertEqual(navigation_failure(13).description, "Host name could not be resolved")
        self.assertEqual(navigation_failure(14).category, "canceled")
        self.assertEqual(navigation_failure(18).category, "authentication")
        self.assertEqual(navigation_failure(999).category, "unknown")
        state = NavigationState()
        state.start("1")
        self.assertTrue(state.fail("1", 13))
        self.assertIn("Host name could not be resolved", state.message)
        self.assertIn("error 13", state.message)
        self.assertTrue(state.complete("1", False))
        self.assertIn("error 13", state.message)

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

    def test_duplicate_completion_and_late_error_are_ignored(self):
        state = NavigationState()
        state.start("1")
        self.assertTrue(state.complete("1", True))
        self.assertFalse(state.complete("1", True))
        self.assertFalse(state.fail("1", 2))
        self.assertEqual(state.message, "Page loaded")

    def test_failure_without_details_is_not_left_loading(self):
        state = NavigationState()
        state.start("2")
        self.assertTrue(state.complete("2", False))
        self.assertFalse(state.loading)
        self.assertIn("failed", state.message)
