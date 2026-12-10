"""Resumen offline de los bloques guardados, incluidos los que quedaron sin ACK confirmado."""
import argparse
import csv
from pathlib import Path

import fifo


def review(directory, *, detailed=True):
    plan = directory / "events.csv"
    with plan.open(newline="") as handle:
        indexed = {row["file"]: row for row in csv.DictReader(handle)}
    if detailed:
        print("event_id frames cambios_de_frame overflow_flag overflow_count ack")
    seen = set()
    total_blocks = total_frames = total_changes = overflow_blocks = 0
    last_overflow = "?"

    for path in sorted(directory.glob("*_event_*.csv")):
        previous = None
        changes = 0
        frames = 0
        event_id = None
        status = None
        with path.open(newline="") as handle:
            for row in csv.DictReader(handle):
                row_id, row_status = int(row["event_id"]), int(row["status"], 16)
                if frames == 0:
                    event_id, status = row_id, row_status
                if int(row["frame"]) != frames or (row_id, row_status) != (event_id, status):
                    raise ValueError(f"{path}: cabecera o número de frame inválido en fila {frames + 2}")
                frame = tuple(int(row[f"w{i}"], 16) for i in range(fifo.WORDS_PER_FRAME))
                if any(not 0 <= word <= 0xffffffff for word in frame):
                    raise ValueError(f"{path}: palabra de 32 bits inválida en fila {frames + 2}")
                changes += int(previous is not None and frame != previous)
                previous = frame
                frames += 1
        if frames != fifo.FRAMES:
            raise ValueError(f"{path}: {frames} frames")
        entry = indexed.get(path.name, {})
        if entry:
            if (int(entry["event_id"]), int(entry["frames"])) != (event_id, frames):
                raise ValueError(f"{path}: el índice no coincide con el bloque")
            seen.add(path.name)
        overflow_flag = (status >> 2) & 1
        total_blocks += 1
        total_frames += frames
        total_changes += changes
        overflow_blocks += overflow_flag
        if entry:
            last_overflow = entry["overflow_count"]
        if detailed:
            print(event_id, frames, changes, overflow_flag,
                  entry.get("overflow_count", "?"), "confirmado" if entry else "sin confirmar")
    missing = indexed.keys() - seen
    if missing:
        raise ValueError(f"Faltan los bloques del índice: {', '.join(sorted(missing))}")
    if not detailed:
        print(directory.resolve())
        print(f"Bloques guardados {total_blocks} | Frames {total_frames} | ACK pendientes de confirmar {total_blocks - len(seen)}")
        print(f"Cambios entre frames del mismo bloque {total_changes}")
        print(f"Bloques con flag de overflow {overflow_blocks} | Último contador {last_overflow}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    try:
        review(parser.parse_args().directory)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"{exc}\n")
