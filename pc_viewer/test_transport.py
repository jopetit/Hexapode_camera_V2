import argparse
import struct
import time
import zlib
from pathlib import Path
import serial


def read_exact(port, n, deadline):
    data = bytearray()
    while len(data) < n and time.monotonic() < deadline:
        data.extend(port.read(n - len(data)))
    if len(data) != n:
        raise TimeoutError(f'Received {len(data)}/{n} bytes')
    return bytes(data)


def receive(port):
    deadline = time.monotonic() + 8
    window = b''
    while window != b'HXJ2':
        window = (window + read_exact(port, 1, deadline))[-4:]
    seq, size, crc = struct.unpack('<III', read_exact(port, 12, deadline))
    if not 4 <= size <= 262144:
        raise ValueError(f'Invalid image size: {size}')
    data = read_exact(port, size, deadline)
    if zlib.crc32(data) != crc:
        raise ValueError('CRC mismatch')
    if not (data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9')):
        raise ValueError('Invalid JPEG markers')
    return seq, data



import secrets
from contextlib import contextmanager

def sync(port, prefix, expected, seconds=8):
    token = secrets.token_hex(8).encode()
    target = expected + b' ' + token + b'\n'
    error = b'ERROR ' + token + b'\n'
    deadline = time.monotonic() + seconds
    window = b''
    while time.monotonic() < deadline:
        port.write(b'\n' + prefix + b' ' + token + b'\n')
        until = min(deadline, time.monotonic() + 2.0)
        while time.monotonic() < until:
            window += port.read_until(b"\n", size=256)
            if error in window:
                raise ValueError('Camera initialization failed')
            if target in window:
                return
            window = window[-256:]
    raise TimeoutError(f'{expected.decode()} not received; RX tail={window!r}')

@contextmanager
def session(name):
    port = serial.Serial()
    port.port = name
    port.baudrate = 115200
    port.timeout = 2
    port.write_timeout = 2
    port.dtr = False
    port.rts = False
    try:
        port.open()
        time.sleep(0.2)
        port.rts = True
        port.dtr = True
        time.sleep(0.5)
        sync(port, b'HELLO', b'READY')
        port.timeout = 0.1
        print('READY: session synchronized', flush=True)
        try:
            yield port
        finally:
            try:
                sync(port, b'STOP', b'IDLE', 2)
            except (TimeoutError, ValueError, serial.SerialException, OSError):
                pass
    finally:
        if port.is_open:
            try:
                port.dtr = False
                port.rts = False
                time.sleep(0.2)
            finally:
                port.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--port', default='COM5')
    p.add_argument('--count', type=int, default=30)
    args = p.parse_args()
    if args.count < 1:
        p.error('--count must be positive')
    out = Path(__file__).resolve().parent / 'captures'
    out.mkdir(exist_ok=True)
    valid = 0
    previous = None
    with session(args.port) as port:
        for i in range(args.count):
            try:
                port.write(b'C\n')
                seq, data = receive(port)
                if previous is not None and seq != (previous + 1) % (2**32):
                    raise ValueError(f'Sequence discontinuity: {previous} -> {seq}')
                previous = seq
                (out / f'frame_{i+1:03d}.jpg').write_bytes(data)
                valid += 1
                print(f'Frame {seq} | {len(data)} bytes | CRC32=OK | JPEG=OK')
            except (TimeoutError, ValueError, serial.SerialException) as exc:
                print(f'ERROR: {exc}')
                break
    print(f'Valid: {valid}/{args.count} | Files: {out}')
    return 0 if valid == args.count else 1


if __name__ == '__main__':
    raise SystemExit(main())
