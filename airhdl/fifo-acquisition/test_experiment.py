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

    @property
    def value(self):
        return self.level

    @value.setter
    def value(self, val):
        self.writes.append(val)
        self.level = val & 1
        if val in (1, 8):
            self.event_id += 1
            self.ready = True
        if val == 2:
            self.ready = False

    def header(self, _):
        return ex.fifo.MAGIC, 2 * self.ready, self.event_id, ex.fifo.EVENT_SIZE


class Experiments(unittest.TestCase):
    def collect(self, mode, words):
        d = self.device
        with tempfile.TemporaryDirectory() as out, patch.object(ex.fifo, "read_header", d.header), patch.object(
            ex.fifo, "read_event", side_effect=lambda _: (d.header(None), words)
        ), patch.object(ex.fifo, "read_words", return_value=(0,)):
            ex.event(None, d, mode, Path(out), 1)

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
