"""Resumen offline de los bloques guardados, incluidos los que quedaron sin ACK confirmado."""
import argparse
import csv
from pathlib import Path

import fifo


def review(directory):
    plan = directory / "events.csv"
    with plan.open(newline="") as handle:
        indexed = {row["file"]: row for row in csv.DictReader(handle)}
    print("event_id frames cambios_de_frame overflow_flag overflow_count ack")
    for path in sorted(directory.glob("*_event_*.csv")):
        previous = None
        changes = 0
        frames = 0
        with path.open(newline="") as handle:
            for row in csv.DictReader(handle):
                frame = tuple(row[f"w{i}"] for i in range(fifo.WORDS_PER_FRAME))
                changes += int(previous is not None and frame != previous)
                previous = frame
                frames += 1
        if frames != fifo.FRAMES:
            raise ValueError(f"{path}: {frames} frames")
        entry = indexed.get(path.name, {})
        print(row["event_id"], frames, changes, int(row["status"], 16) >> 2 & 1,
              entry.get("overflow_count", "?"), "confirmado" if entry else "sin confirmar")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    try:
        review(parser.parse_args().directory)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")
