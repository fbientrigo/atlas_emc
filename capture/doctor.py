"""Pruebas por banco UIO y, a petición, por enlace IC."""
import fcntl
import hashlib
import multiprocessing as mp
import os
import re
import resource
import shutil
import subprocess
import time
from pathlib import Path

from registers import devices, reader, user_home

BANK = re.compile(r'tgc_readUplink_regs(?:_(\d+))?')
LINK = re.compile(r'emp_lpgbt_(\d+)')
ROM = {'v0': (0x1C5, 0xA5), 'v1': (0x1D7, 0xA6)}


def bank_test(cfg, mock):
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with reader(cfg, mock) as read:
        first = read()
        changed = set()
        for _ in range(7):
            time.sleep(0.005)
            changed.update(k for k, a, b in zip(cfg['registers'], first, read()) if a != b)
        print('  ' + ' '.join(f'{k}=0x{v:08X}' for k,v in zip(cfg['registers'],first)), flush=True)
        print('  Cambiaron en 8 lecturas:', ', '.join(sorted(changed)) or 'ninguno', flush=True)


def inspect_bank(cfg, mock):
    print(f"{cfg['device']}  map0 esperado {cfg['expected_base']:#010x}", flush=True)
    # Un SIGBUS en un banco no impide comprobar los demás.
    p = mp.get_context('fork').Process(target=bank_test, args=(cfg, mock))
    p.start()
    p.join(3)
    if p.is_alive():
        p.kill()
        p.join(0.5)
        print('  ERROR: tiempo de lectura agotado', flush=True)
        return False
    if p.exitcode:
        print(f'  ERROR: proceso lector terminó con código {p.exitcode}', flush=True)
    return p.exitcode == 0


def probe(binary, link, chip='v1'):
    address, expected = ROM[chip]
    try:
        proc = subprocess.run(
            [binary, '-a', 'lpgbt-uio://' + link, '-r', hex(address), '-t', 'TRC'],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors='replace', timeout=4,
        )
    except subprocess.TimeoutExpired:
        print(f'{link}: sin respuesta verificable en 4 s')
        return False
    match = re.search(rf'^Read: Register Address: (?:0x)?0*{address:x} Value: (0x[0-9a-f]{{2}})\s*$',
                      proc.stdout, re.I | re.M)
    # Historical lpGbtRegister returns the low byte of the seventh IC RX word.
    packet = re.search(r'Reply payload:[ \t]*([0-9a-f]+)[ \t]*$', proc.stdout, re.I | re.M)
    payload = packet[1] if packet else ''
    if (proc.returncode or len(payload) < 56 or len(payload) % 8 or not match
            or re.search(r'\bERR\]|Exception:', proc.stdout)):
        detail = proc.stdout.strip().splitlines()
        print(f'{link}: sin respuesta verificable (rc={proc.returncode})', detail[-1] if detail else '')
        return False
    actual = int(match[1], 16)
    if (int(payload[48:56], 16) & 0xff) != actual:
        print(f'{link}: el byte de la FIFO IC difiere de la salida de lpGbtRegister')
        return False
    if actual != expected:
        print(f'{link}: ROM {chip} @ 0x{address:03X}: recibido 0x{actual:02X}, esperado 0x{expected:02X}')
        return False
    print(f'{link}: ROM {chip} @ 0x{address:03X} = 0x{actual:02X}')
    return True


def probe_link(binary, link, chip, entries):
    name_matches = [path for path, name in entries if name == link]
    index = int(link.rsplit('_', 1)[1])
    expected_base = 0xA0000000 + index * 0x10000
    if len(name_matches) != 1 or index not in range(13):
        print(f'{link}: se requiere un UIO IC único del EMP')
        return False
    node, = name_matches
    try:
        map0 = node / 'maps/map0'
        addr, size, offset = (int((map0 / key).read_text(), 0) for key in ('addr', 'size', 'offset'))
        if (addr, size, offset) != (expected_base, 0x4000, 0):
            print(f'{link}: mapa IC inesperado. Base={addr:#x} tamaño={size:#x} offset={offset:#x}')
            return False
        with (Path('/dev') / node.name).open('rb') as dev:
            fcntl.flock(dev, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return probe(binary, link, chip)
    except (OSError, ValueError) as exc:
        print(f'{link}: {exc}')
        return False


def run(cfg, args):
    entries = [] if args.mock else devices()
    links = sorted({n for _, n in entries if LINK.fullmatch(n)}, key=lambda n: int(n.rsplit('_', 1)[1]))
    if args.mock:
        print('SIMULADO')
    else:
        print('Interfaces IC enumeradas:', ', '.join(links) or 'ninguna')
        for p, name in entries:
            if BANK.fullmatch(name) or name == 'cmb_event_regs_0' or name == cfg['device']:
                print(f'  {p.name:<7} {name:<25} {(p/"maps/map0/addr").read_text().strip()}')
    banks = [cfg]
    if args.all and not args.mock:
        if not BANK.fullmatch(cfg['device']):
            raise ValueError('--all requiere un mapa tgc_readUplink_regs')
        for _, name in entries:
            m = BANK.fullmatch(name)
            if m and name != cfg['device']:
                index = int(m[1] or 0)
                if 0 <= index <= 12:
                    banks.append(dict(cfg, device=name, expected_base=0xA00E0000 + 0x10000*index))
    checks = [inspect_bank(bank, args.mock) for bank in banks]
    if args.probe is not None:
        if args.mock:
            raise ValueError('--probe requiere el EMP físico')
        if args.probe == 'all':
            selected = links
        elif args.probe.isdecimal() and f'emp_lpgbt_{int(args.probe)}' in links:
            selected = [f'emp_lpgbt_{int(args.probe)}']
        else:
            raise ValueError(f'Enlace no enumerado: {args.probe}')
        if not selected:
            raise ValueError('Ningún enlace IC enumerado')
        override = getattr(args, 'lpgbt_bin', None)
        path = override or cfg.get('lpGbtRegister', '')
        if path.startswith('~/'):
            path = str(user_home()/path[2:])
        binary = path if os.access(path, os.X_OK) and Path(path).is_file() else (None if override else shutil.which('lpGbtRegister'))
        if not binary:
            raise ValueError('Indica la ruta al ejecutable lpGbtRegister en el JSON')
        binary = Path(binary).resolve()
        print(f'LpGbtSw {binary} sha256={hashlib.sha256(binary.read_bytes()).hexdigest()}', flush=True)
        results = [probe_link(binary, link, args.chip, entries) for link in selected]
        # En un barrido son esperables puertos sin FE.
        checks.append(any(results))
    return 0 if all(checks) else 1
