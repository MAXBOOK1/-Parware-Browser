import unittest
from pathlib import Path

from parware.engine.core import Engine
from parware.engine.runtime import Runtime


class EngineTests(unittest.TestCase):
    def test_reverse_shutdown_idempotent_and_continues_after_failure(self):
        events = []
        engine = Engine()
        engine.own(lambda: events.append("first"))
        def fail():
            events.append("second")
            raise RuntimeError("failure")
        engine.own(fail)
        with self.assertLogs("parware.engine.core", level="ERROR"):
            engine.shutdown()
        engine.shutdown()
        self.assertEqual(events, ["second", "first"])
        with self.assertRaises(RuntimeError):
            engine.own(lambda: None)

    def test_runtime_forwards_controller_creation(self):
        calls = []
        sentinel = object()
        def factory(*args):
            calls.append(args)
            return sentinel
        parent = object()
        runtime = Runtime(factory)
        self.assertIs(runtime.create_controller(7, Path("profile"), Path("bridge.dll"), parent), sentinel)
        self.assertEqual(calls, [(7, Path("profile"), Path("bridge.dll"), parent)])

    def test_runtime_reports_initialization_failure(self):
        def fail(*args):
            raise OSError("missing runtime")
        with self.assertRaisesRegex(OSError, "missing runtime"):
            Runtime(fail).create_controller(1, Path("profile"), Path("bridge.dll"), None)
