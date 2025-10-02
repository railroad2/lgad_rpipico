# main.py (supports both raw text and JSON input)
# - Accepts commands from either raw text (legacy) or JSON lines
# - Uses usbserial.listen_both() to get (raw_str, json_obj)
# - JSON-only outputs for machine parsing; optional debug to stderr
# - Maintains 256-channel shadow state to avoid human-print wrapping issues
# - LED fallback if 'ledctl' is unavailable

import sys
import json
import utime

import usbserial
from Switching256ch import Switching256ch

DEBUG = 0  # Set 1 for debug logs to stderr

OUT_DELAY_SHORT = 0.01  # 10 ms
OUT_DELAY_LONG  = 0.10  # 100 ms

# -----------------------------------------------------------------------------
# LED fallback
# -----------------------------------------------------------------------------
try:
    from ledctl import LED
except ImportError:
    class LED:
        """No-op LED fallback."""
        def on(self):  pass
        def off(self): pass
        def indicate_error(self, *_a, **_k): pass

# -----------------------------------------------------------------------------
# Utils
# -----------------------------------------------------------------------------
def dlog(msg: str):
    if DEBUG:
        try:
            sys.stderr.write(str(msg) + "\n")
        except Exception:
            pass

def ok(obj: dict):
    payload = {"ok": 1}
    payload.update(obj)
    print(json.dumps(payload))
    utime.sleep(OUT_DELAY_SHORT)

def err(msg: str, **extra):
    payload = {"ok": 0, "error": str(msg)}
    payload.update(extra)
    print(json.dumps(payload))
    utime.sleep(OUT_DELAY_SHORT)

def parse_int(s: str):
    try:
        return True, int(s)
    except Exception:
        return False, None

# -----------------------------------------------------------------------------
# Controller with shadow state
# -----------------------------------------------------------------------------
class Controller:
    def __init__(self):
        self.sw  = Switching256ch()
        self.led = LED()
        self.picostat = 1
        self.shadow = [0] * 256  # all OFF at boot via Switching256ch()

    def init_blink(self):
        self.led.on();  utime.sleep(0.2)
        self.led.off(); utime.sleep(0.2)
        self.led.on()
        sys.stdout.write("Ready.\n")
        utime.sleep(OUT_DELAY_LONG)

    # -------------------- Shadow helpers --------------------
    def _shadow_on(self, pins):
        for p in pins:
            if 0 <= p <= 255:
                self.shadow[p] = 1

    def _shadow_off(self, pins):
        for p in pins:
            if 0 <= p <= 255:
                self.shadow[p] = 0

    def _shadow_alloff(self):
        self.shadow[:] = [0] * 256

    # -------------------- Commands --------------------
    def cmd_on(self, pins, exclusive=False):
        if exclusive:
            self.sw.disable_all_switches()
            self._shadow_alloff()
            utime.sleep(OUT_DELAY_SHORT)

        results, ok_pins = [], []
        for p in pins:
            if isinstance(p, int):
                ok_pin, ival = True, p
            else:
                ok_pin, ival = parse_int(str(p))
            if not ok_pin or ival < 0 or ival > 255:
                dlog(f"ON: invalid pin '{p}'")
                results.append({"pin": p, "res": -2})
                continue

            res = self.sw.enable_switch(ival)
            dlog(f"ON: {ival}" if res == 0 else f"ON FAILED: {ival} res={res}")
            if res == 0:
                ok_pins.append(ival)
            results.append({"pin": ival, "res": 1})

        self._shadow_on(ok_pins)
        ok({"cmd": "ON", "exclusive": int(bool(exclusive)), "results": results})

    def cmd_off(self, pins):
        results, ok_pins = [], []
        for p in pins:
            if isinstance(p, int):
                ok_pin, ival = True, p
            else:
                ok_pin, ival = parse_int(str(p))
            if not ok_pin or ival < 0 or ival > 255:
                dlog(f"OFF: invalid pin '{p}'")
                results.append({"pin": p, "res": -2})
                continue

            res = self.sw.disable_switch(ival)
            dlog(f"OFF: {ival}" if res == 0 else f"OFF FAILED: {ival} res={res}")
            if res == 0:
                ok_pins.append(ival)
            results.append({"pin": ival, "res": 0})

        self._shadow_off(ok_pins)
        ok({"cmd": "OFF", "results": results})

    def cmd_alloff(self):
        self.sw.disable_all_switches()
        self._shadow_alloff()
        dlog("ALL OFF")
        ok({"cmd": "ALLOFF"})

    def cmd_pinstat(self, which):
        """
        JSON-only outputs to avoid terminal wrapping:
        - 'ALL'  : 256-length array
        - <id>   : 16-length array for PCF id (0..15)
        """
        if isinstance(which, int):
            pcf_is_int = True
            pcf_id = which
        else:
            s = str(which).strip()
            if s.upper() == "ALL":
                ok({"cmd": "PINSTAT", "which": "ALL", "pins": self.shadow})
                return
            ok_num, pcf_id = parse_int(s)
            pcf_is_int = ok_num

        if not pcf_is_int or not (0 <= pcf_id <= 15):
            err("Missing or invalid PCF id for PINSTAT", which=which)
            return

        start, end = pcf_id * 16, pcf_id * 16 + 16
        pins16 = self.shadow[start:end]
        ok({"cmd": "PINSTAT", "which": pcf_id, "pcf": pcf_id, "pins": pins16})

    def cmd_pcfstat(self, which):
        if isinstance(which, int):
            ok({"cmd": "PCFSTAT", "pcf": which, "present": int(self.sw.pcf_stat(which))})
            return

        s = str(which).strip()
        if s.upper() == "ALL":
            pres = [int(self.sw.pcf_stat(i)) for i in range(16)]
            ok({"cmd": "PCFSTAT", "which": "ALL", "present": pres})
            return

        ok_num, ival = parse_int(s)
        if not ok_num:
            err("Missing or invalid PCF id for PCFSTAT", which=which)
            return

        ok({"cmd": "PCFSTAT", "pcf": ival, "present": int(self.sw.pcf_stat(ival))})

    def cmd_picostat(self):
        ok({"cmd": "PICOSTAT", "status": int(self.picostat)})

    def cmd_help(self):
        ok({"cmd": "HELP"})
        lines = [
            "Commands (raw text):",
            "  ON <pins...>            | ONX <pins...> | OFF <pins...> | ALLOFF",
            "  PINSTAT ALL|<pcf_id>    | PCFSTAT ALL|<pcf_id> | PICOSTAT | HELP",
            "",
            "Commands (JSON):",
            '  {"cmd":"ON","pins":[1,2,3]}',
            '  {"cmd":"ONX","pins":[1,2,3]}',
            '  {"cmd":"OFF","pins":[1,2,3]}',
            '  {"cmd":"ALLOFF"}',
            '  {"cmd":"PINSTAT","which":"ALL"}',
            '  {"cmd":"PINSTAT","which":2}',
            '  {"cmd":"PCFSTAT","which":"ALL"}',
            '  {"cmd":"PCFSTAT","which":2}',
            '  {"cmd":"PICOSTAT"}',
            '  {"cmd":"HELP"}',
        ]
        for ln in lines:
            sys.stdout.write(ln + "\n")
        utime.sleep(OUT_DELAY_LONG)

# -----------------------------------------------------------------------------
# Command dispatchers (raw vs JSON)
# -----------------------------------------------------------------------------
def dispatch_json(ctl: Controller, obj):
    """Handle JSON command dict."""
    if not isinstance(obj, dict):
        err("JSON must be an object")
        return

    cmd = str(obj.get("cmd", "")).upper()
    if not cmd:
        err("JSON missing 'cmd'")
        return

    # Common argument extraction
    pins = obj.get("pins", [])
    which = obj.get("which", None)

    if cmd == "ON":
        if not pins:
            err("Missing pins for ON")
            return
        ctl.cmd_on(pins, exclusive=False)

    elif cmd == "ONX":
        if not pins:
            err("Missing pins for ONX")
            return
        ctl.cmd_on(pins, exclusive=True)

    elif cmd == "OFF":
        if not pins:
            err("Missing pins for OFF")
            return
        ctl.cmd_off(pins)

    elif cmd == "ALLOFF":
        ctl.cmd_alloff()

    elif cmd == "PINSTAT":
        if which is None:
            err("Missing 'which' for PINSTAT")
            return
        ctl.cmd_pinstat(which)

    elif cmd == "PCFSTAT":
        if which is None:
            err("Missing 'which' for PCFSTAT")
            return
        ctl.cmd_pcfstat(which)

    elif cmd == "PICOSTAT":
        ctl.cmd_picostat()

    elif cmd == "HELP":
        ctl.cmd_help()

    else:
        err("Unknown command", cmd=cmd)

def dispatch_raw(ctl: Controller, raw: str):
    """Handle legacy raw text commands."""
    parts = raw.split() if raw else []
    if not parts:
        return

    cmd, args = parts[0].upper(), parts[1:]

    if cmd == "ON":
        if not args:
            err("Missing pins for ON"); return
        ctl.cmd_on(args, exclusive=False)

    elif cmd == "ONX":
        if not args:
            err("Missing pins for ONX"); return
        ctl.cmd_on(args, exclusive=True)

    elif cmd == "OFF":
        if not args:
            err("Missing pins for OFF"); return
        ctl.cmd_off(args)

    elif cmd == "ALLOFF":
        ctl.cmd_alloff()

    elif cmd == "PINSTAT":
        if not args:
            err("Missing argument for PINSTAT (ALL or <pcf_id>)"); return
        ctl.cmd_pinstat(args[0])

    elif cmd == "PCFSTAT":
        if not args:
            err("Missing argument for PCFSTAT (ALL or <pcf_id>)"); return
        ctl.cmd_pcfstat(args[0])

    elif cmd == "PICOSTAT":
        ctl.cmd_picostat()

    elif cmd == "HELP":
        ctl.cmd_help()

    else:
        err("Unknown command", cmd=cmd)

# -----------------------------------------------------------------------------
# Main loop
# -----------------------------------------------------------------------------
def main():
    ctl = Controller()
    ctl.init_blink()

    if DEBUG:
        pres = [int(ctl.sw.pcf_stat(i)) for i in range(16)]
        dlog("PCF presence: " + repr(pres))

    while True:
        try:
            # Read both raw text and JSON-capable input
            raw, obj = usbserial.listen_both()  # requires usbserial.py with listen_both()
            if obj is not None:
                dispatch_json(ctl, obj)
            else:
                dispatch_raw(ctl, raw)

            utime.sleep(OUT_DELAY_SHORT)

        except KeyboardInterrupt:
            dlog("KeyboardInterrupt - exiting main loop")
            break

        except Exception as e:
            msg = f"{type(e).__name__}: {e}"
            dlog("EXCEPTION: " + msg)
            err(msg)
            ctl.led.indicate_error(3)
            ctl.led.on()
            utime.sleep(OUT_DELAY_LONG)

if __name__ == "__main__":
    main()
