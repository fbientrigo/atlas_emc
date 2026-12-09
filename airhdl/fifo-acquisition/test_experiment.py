import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import experiment as ex


class Device:
    def __init__(self):
        self.level = 0
        self.ready = False
        self.event_id = 5
        self.writes = []

    def command(self, _, action, event_id=None):
        if event_id is not None and event_id != self.event_id:
            raise ValueError("bad event ID")
        val = {"live": 1, "test": 8, "ack": 2, "disable": 0}[action]
        self.writes.append(val)
        self.level = val & 1
        if val in (1, 8):
            self.event_id = (self.event_id + 1) & 0xffffffff
            self.ready = True
        if val == 2:
            self.ready = False

    def header(self, _):
        return ex.fifo.MAGIC, 2 * self.ready, self.event_id, ex.fifo.EVENT_SIZE if self.ready else 0


class Experiments(unittest.TestCase):
    def collect(self, mode, words):
        d = self.device
        with tempfile.TemporaryDirectory() as out, patch.object(ex.fifo, "read_header", d.header), patch.object(
            ex.fifo, "read_event", side_effect=lambda _: (d.header(None), words)
        ), patch.object(ex.fifo, "read_words", side_effect=lambda _, offsets: (
            d.level if offsets == (4,) else 0,
        )), patch.object(ex, "command", side_effect=d.command):
            ex.event(None, mode, Path(out), 1)

    def setUp(self):
        self.device = Device()

    def test_test_pattern(self):
        self.collect("test", range(8192))
        self.assertEqual(self.device.writes, [8, 2])

    def test_live(self):
        self.collect("live", [0] * 8192)
        self.assertEqual(self.device.writes, [1, 0, 2])

    def test_bad_pattern_retains_event(self):
        with self.assertRaisesRegex(ValueError, "Patrón incorrecto"):
            self.collect("test", [0] * 8192)
        self.assertEqual(self.device.writes, [8])

    def test_storage_failure_retains_event(self):
        with patch.object(ex.fifo, "save_event", side_effect=OSError), self.assertRaises(OSError):
            self.collect("live", range(8192))
        self.assertEqual(self.device.writes, [1, 0])

    def test_timeout_disables_live_and_does_not_ack(self):
        with patch.object(ex, "wait_for", side_effect=ValueError("timeout")):
            with self.assertRaisesRegex(ValueError, "timeout"):
                self.collect("live", range(8192))
        self.assertEqual(self.device.writes, [1, 0])

    def test_wraps_event_id(self):
        self.device.event_id = 0xffffffff
        self.collect("live", range(8192))
        self.assertEqual(self.device.event_id, 0)
        self.assertEqual(self.device.writes, [1, 0, 2])
