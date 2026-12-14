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


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--port', default='COM4')
    p.add_argument('--count', type=int, default=30)
    args = p.parse_args()
    if args.count < 1:
        p.error('--count must be positive')
    out = Path(__file__).resolve().parent / 'captures'
    out.mkdir(exist_ok=True)
    valid = 0
    previous = None
    with serial.Serial(args.port, 115200, timeout=0.2, write_timeout=2) as port:
        time.sleep(2)
        port.reset_input_buffer()
        for i in range(args.count):
            try:
                port.write(b'C')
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
