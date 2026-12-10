"""Experimentos por bloques sobre el controlador CMB rev29 del uplink 10."""
import argparse
import csv
import fcntl
from itertools import count
import json
import math
import os
import signal
import time
from datetime import datetime, timezone
from pathlib import Path

import fifo


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def wait_for(device, predicate, timeout):
    deadline = time.monotonic() + timeout
    while True:
        header = fifo.read_header(device)
        if predicate(header):
            return header
        if time.monotonic() >= deadline:
            raise ValueError(f"Tiempo agotado, última cabecera {header}")
        time.sleep(0.02)


def command(device, action, event_id=None):
    args = ["--control", action]
    if event_id is not None:
        args.append(str(event_id))
    fifo.run_helper(device, args)


def event(device, mode, directory, timeout):
    _, status, last_id, _ = fifo.read_header(device)
    control, = fifo.read_words(device, (0x04,))
    if control or status & 3:
        raise ValueError("Control ocupado. Consultar fifo.py status antes de iniciar.")
    next_id = (last_id + 1) & 0xffffffff
    try:
        command(device, mode, last_id)
        wait_for(device, lambda h: h[1] & 3 == 2 and h[2] == next_id, timeout)
    finally:
        if mode == "live":
            command(device, "disable")
    return store_ready(device, mode, directory, timeout, expected_id=next_id)


def store_ready(device, mode, directory, timeout, expected_id=None):
    control, = fifo.read_words(device, (0x04,))
    if control:
        raise ValueError("Se requiere control=0 para guardar y liberar el bloque")
    header, words = fifo.read_event(device)
    _, _, event_id, _ = header
    if expected_id is not None and event_id != expected_id:
        raise ValueError(f"Se esperaba el evento {expected_id}, quedó publicado {event_id}")
    path = fifo.save_event(directory, header, words)
    with path.open("rb") as saved:
        os.fsync(saved.fileno())
    sync_dir(directory)
    if mode == "test" and any(word != i for i, word in enumerate(words)):
        raise ValueError(f"Patrón incorrecto. Bloque retenido, CSV {path}")
    overflow, = fifo.read_words(device, (0x14,))
    command(device, "ack", event_id)
    wait_for(device, lambda h: h[1] & 3 == 0 and h[2] == event_id and h[3] == 0, timeout)
    return path, header, overflow


def run(args):
    device = fifo.find_uio()
    with (Path("/dev") / device.name).open("r+b", buffering=0) as dev:
        fcntl.flock(dev, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fifo.read_header(device)
        collect(args, device)


def collect(args, device):
    directory = args.out.resolve()
    ancestor = directory.parent
    while not ancestor.exists():
        ancestor = ancestor.parent
    directory.mkdir(parents=True, exist_ok=False)
    parent = directory.parent
    while parent != ancestor:
        sync_dir(parent)
        parent = parent.parent
    sync_dir(ancestor)
    plan = {**vars(args), "out": str(directory), "start_utc": datetime.now(timezone.utc).isoformat()}
    (directory / "plan.json").write_text(json.dumps(plan, indent=2))
    print(directory, flush=True)
    with (directory / "events.csv").open("x", newline="") as log:
        writer = csv.writer(log)
        writer.writerow(["utc", "event_id", "frames", "overflow_flag", "overflow_count", "file"])
        log.flush()
        blocks = count(1) if args.events is None else range(1, args.events + 1)
        for index in blocks:
            start = time.monotonic()
            if args.mode == "recover":
                path, header, overflow = store_ready(device, args.mode, directory, args.timeout)
            else:
                path, header, overflow = event(device, args.mode, directory, args.timeout)
            writer.writerow([datetime.now(timezone.utc).isoformat(), header[2], fifo.FRAMES,
                             (header[1] >> 2) & 1, overflow, path.name])
            log.flush()
            os.fsync(log.fileno())
            print(f"bloque={index} evento={header[2]} frames={fifo.FRAMES} overflow_count={overflow}", flush=True)
            if args.every and (args.events is None or index < args.events):
                time.sleep(max(0, args.every - (time.monotonic() - start)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["test", "live", "recover"])
    parser.add_argument("--events", type=int, default=1)
    parser.add_argument("--every", type=float, default=0, help="segundos entre inicios")
    parser.add_argument("--timeout", type=float, default=10, help="segundos por transición")
    parser.add_argument("--out", type=Path, required=True, help="directorio nuevo para la corrida")
    args = parser.parse_args()
    if args.events < 1 or (args.mode == "recover" and args.events != 1):
        parser.error("se requiere al menos un evento y recover admite uno")
    if not math.isfinite(args.every) or not math.isfinite(args.timeout) or args.every < 0 or args.timeout <= 0:
        parser.error("revisar intervalo y timeout")
    try:
        run(args)
    except KeyboardInterrupt:
        parser.exit(130, "Captura interrumpida. Consultar fifo.py status.\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Captura detenida: {exc}\n")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    main()
