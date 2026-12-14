import argparse
from contextlib import contextmanager
import time
from pathlib import Path
from datetime import datetime
import serial
from test_transport import receive


@contextmanager
def connect(port_name, attempts, settle):
    for attempt in range(1, attempts + 1):
        port = None
        try:
            print(f'Connecting: {port_name} ({attempt}/{attempts})', flush=True)
            port = serial.Serial(port_name, 115200, timeout=0.2, write_timeout=2)
            time.sleep(settle)
            port.reset_input_buffer()
            port.write(b'C')
            first = receive(port)
        except (TimeoutError, ValueError, serial.SerialException) as exc:
            if port is not None:
                port.close()
            print(f'Startup failure: {exc}', flush=True)
            if attempt == attempts:
                raise
            print('Retrying after 5 seconds...', flush=True)
            time.sleep(5)
            continue
        except BaseException:
            if port is not None:
                port.close()
            raise
        try:
            yield port, first
        finally:
            port.close()
        return


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--port', default='COM5')
    p.add_argument('--scale', type=int, default=2, choices=[1,2,3,4])
    p.add_argument('--attempts', type=int, default=3, choices=range(1, 6))
    p.add_argument('--settle', type=float, default=2.0)
    args = p.parse_args()
    if args.settle < 0:
        p.error('--settle must be non-negative')
    out = Path(__file__).resolve().parent / 'captures'
    out.mkdir(exist_ok=True)
    good = corrupt = missing = timeouts = 0
    previous = None
    paused = False
    frame = jpeg = None
    fps = 0.0
    tick = time.monotonic()
    name = 'Hexapode Camera v0.4.1-r1'
    cv2 = None
    try:
        with connect(args.port, args.attempts, args.settle) as (port, first):
            print(f'First frame: {first[0]} | {len(first[1])} bytes | CRC32=OK | JPEG=OK', flush=True)
            import cv2
            import numpy as np
            cv2.namedWindow(name, cv2.WINDOW_NORMAL)
            start = time.monotonic()
            print(f'Connected: {args.port}; streaming')
            tick = time.monotonic()
            while True:
                if not paused:
                    try:
                        if first is not None:
                            seq, data = first
                            first = None
                        else:
                            port.write(b'C')
                            seq, data = receive(port)
                        if previous is not None:
                            gap = (seq - previous - 1) % (2**32)
                            if gap < 2**31:
                                missing += gap
                            else:
                                print('Sequence reset or duplicate')
                        previous = seq
                        decoded = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                        if decoded is None:
                            raise ValueError('JPEG decode failed')
                        frame, jpeg = decoded, data
                        good += 1
                        now = time.monotonic()
                        instant = 1 / max(now-tick, 0.000001)
                        fps = instant if fps == 0 else 0.85*fps + 0.15*instant
                        tick = now
                    except TimeoutError as exc:
                        timeouts += 1
                        print(f'Timeout: {exc}')
                        break
                    except (ValueError, cv2.error) as exc:
                        corrupt += 1
                        print(f'Invalid frame: {exc}')
                        break
                if frame is not None:
                    h,w = frame.shape[:2]
                    view = cv2.resize(frame, (w*args.scale,h*args.scale))
                    lines = [f'{w}x{h} | {0 if paused else fps:.1f} FPS | {time.monotonic()-start:.0f}s', f'OK:{good} Lost:{missing} Bad:{corrupt} Timeout:{timeouts}', 'SPACE pause | S photo | Q quit']
                    for i,line in enumerate(lines):
                        cv2.putText(view,line,(5,18+i*19),cv2.FONT_HERSHEY_SIMPLEX,0.42,(0,0,0),3,cv2.LINE_AA)
                        cv2.putText(view,line,(5,18+i*19),cv2.FONT_HERSHEY_SIMPLEX,0.42,(255,255,255),1,cv2.LINE_AA)
                    cv2.imshow(name,view)
                key = cv2.waitKey(30 if paused else 1) & 255
                if key in (ord('q'),27): break
                if key == 32:
                    paused = not paused
                    tick = time.monotonic()
                    fps = 0
                if key == ord('s') and jpeg is not None:
                    path = out / (datetime.now().strftime('photo_%Y%m%d_%H%M%S_%f')+'.jpg')
                    path.write_bytes(jpeg)
                    print(f'Saved: {path}')
                if frame is not None and cv2.getWindowProperty(name,cv2.WND_PROP_VISIBLE) < 1: break
    except TimeoutError as exc:
        timeouts += 1
        print(f'Timeout before OpenCV: {exc}')
    except ValueError as exc:
        corrupt += 1
        print(f'Invalid first frame: {exc}')
    except (serial.SerialException, KeyboardInterrupt, ImportError) as exc:
        print(f'Stopped: {exc}')
    finally:
        if cv2 is not None:
            cv2.destroyAllWindows()
        print(f'Valid: {good} | Sequence gaps: {missing} | Invalid: {corrupt} | Timeouts: {timeouts}')
    return 1 if corrupt or timeouts or not good else 0

if __name__ == '__main__':
    raise SystemExit(main())
