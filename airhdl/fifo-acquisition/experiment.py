"""Experimentos por bloques sobre el controlador CMB rev29 del uplink 10."""
import argparse
import csv
import ctypes
import fcntl
import json
import math
import mmap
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


def event(device, control, mode, directory, timeout):
    before = fifo.read_header(device)
    if control.value or before[1] & 3:
        raise ValueError("Control ocupado o bloque pendiente. Revisar fifo.py status y usar recover para guardar y liberar un bloque READY.")
    try:
        control.value = 8 if mode == "test" else 1
        wait_for(device, lambda h: h[1] & 3 == 2 and h[2] != before[2], timeout)
    finally:
        if mode == "live":
            control.value = 0
    return store_ready(device, control, mode, directory, timeout)


def store_ready(device, control, mode, directory, timeout):
    header, words = fifo.read_event(device)
    path = fifo.save_event(directory, header, words)
    with path.open("rb") as saved:
        os.fsync(saved.fileno())
    sync_dir(directory)
    if mode == "test" and any(word != i for i, word in enumerate(words)):
        raise ValueError(f"Patrón incorrecto. Bloque retenido, CSV {path}")
    overflow, = fifo.read_words(device, (0x14,))
    if fifo.read_header(device) != header or control.value:
        raise ValueError(f"Estado cambió antes del ACK. CSV {path}")
    control.value = 2
    wait_for(device, lambda h: not (h[1] & 2), timeout)
    return path, header, overflow


class Control:
    def __init__(self, regs):
        self.regs = regs

    @property
    def value(self):
        return ctypes.c_uint32.from_buffer(self.regs, 4).value

    @value.setter
    def value(self, value):
        ctypes.c_uint32.from_buffer(self.regs, 4).value = value


def run(args):
    device = fifo.find_uio()
    with (Path("/dev") / device.name).open("r+b", buffering=0) as dev:
        fcntl.flock(dev, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fifo.read_header(device)
        with mmap.mmap(dev.fileno(), fifo.MAP_SIZE) as regs:
            collect(args, device, Control(regs))


def collect(args, device, control):
    directory = args.out.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    sync_dir(directory.parent)
    plan = {**vars(args), "out": str(directory), "start_utc": datetime.now(timezone.utc).isoformat()}
    (directory / "plan.json").write_text(json.dumps(plan, indent=2))
    print(directory, flush=True)
    with (directory / "events.csv").open("x", newline="") as log:
        writer = csv.writer(log)
        writer.writerow(["utc", "event_id", "frames", "overflow_flag", "overflow_count", "file"])
        log.flush()
        for index in range(args.events):
            start = time.monotonic()
            if args.mode == "recover":
                path, header, overflow = store_ready(device, control, args.mode, directory, args.timeout)
            else:
                path, header, overflow = event(device, control, args.mode, directory, args.timeout)
            writer.writerow([datetime.now(timezone.utc).isoformat(), header[2], fifo.FRAMES,
                             (header[1] >> 2) & 1, overflow, path.name])
            log.flush()
            os.fsync(log.fileno())
            print(f"{index + 1}/{args.events} evento={header[2]} overflow_count={overflow}", flush=True)
            if index + 1 < args.events:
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
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Captura detenida: {exc}\n")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    main()
