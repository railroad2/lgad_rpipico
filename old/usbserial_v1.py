# usbcomm.py (MicroPython, fixed)
# Accept CR/LF, optional timeout, no keyword args to decode()

import select
import sys
import utime

DEBUG = 0
OUT_DELAY = 0.005  # 5 ms
EOLS = (b'\n', b'\r')

def _dlog(msg):
    if DEBUG:
        try:
            sys.stderr.write(str(msg) + "\n")
        except Exception:
            pass

def listen(timeout_ms=0):
    """
    Read one line from USB CDC (stdin).
    - Accept both CR and LF as line terminators.
    - Return "" on soft timeout if timeout_ms > 0.
    """
    poll_obj = select.poll()
    poll_obj.register(sys.stdin, select.POLLIN)

    buf = bytearray()
    start = utime.ticks_ms()

    while True:
        if poll_obj.poll(1):
            ch = sys.stdin.read(1)
            if not ch:
                utime.sleep(OUT_DELAY)
                continue

            if isinstance(ch, str):
                ch = ch.encode()

            if ch in EOLS:
                # MicroPython bytes.decode() doesn't accept 'errors=' kw.
                try:
                    line = bytes(buf).decode().strip()
                except Exception:
                    # Fallback: best-effort ASCII; non-ASCII will be dropped or mangled
                    try:
                        line = bytes(buf).decode("utf-8").strip()
                    except Exception:
                        # Last resort: represent as hex to avoid crashing
                        line = buf.hex()
                _dlog("received: " + line)
                return line
            else:
                buf.extend(ch)

        if timeout_ms and utime.ticks_diff(utime.ticks_ms(), start) >= timeout_ms:
            _dlog("listen: timeout")
            return ""

        utime.sleep(OUT_DELAY)

