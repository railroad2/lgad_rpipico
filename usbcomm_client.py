# usbcomm_client.py (improved by chatgpt)
# Robust host-side client for Pico over USB CDC
# - Sends CRLF to satisfy readline/LF readers
# - Collects multi-line replies with idle-timeout
# - More robust Pico port detection
# - Fixes get_pin_status bug (was using undefined pinstat)

import sys
import serial
from serial.tools import list_ports
import argparse


class usbcomm:
    ser = None

    def __init__(self):
        pass

    def connect(self, port: str, baud: int = 115200, timeout: float = 1.0):
        """Open serial port to Pico."""
        self.ser = serial.Serial(port=port, baudrate=baud, timeout=timeout)

    def listports(self):
        """Return a list of all serial device names."""
        return [i.device for i in list_ports.comports()]

    def findpico(self):
        """
        Try to find Pico/MicroPython device(s) using multiple hints.
        Returns a list of candidate device names.
        """
        pico = []
        for i in list_ports.comports():
            m = (i.manufacturer or "").lower()
            d = (i.description or "").lower()
            v = (i.vid or 0, i.pid or 0)  # vendor/product ids if available

            # Heuristics: manufacturer/description strings, or known VID/PID pairs
            if (
                "micropython" in m
                or "raspberry" in m
                or "pico" in d
                or "rp2" in d
                or v in {(0x2E8A, 0x0005), (0x2E8A, 0x000A)}  # Raspberry Pi USB CDC/UF2 (examples)
            ):
                pico.append(i.device)

        return pico

    def send_data(self, data: str, read_timeout: float = 0.2, idle_loops: int = 3) -> str:
        """
        Send a command line to Pico and collect multi-line response.
        - Appends CRLF to the command for maximum compatibility.
        - Reads until 'idle_loops' consecutive timeouts occur.
        """
        if not self.ser:
            raise RuntimeError("Serial port not connected")

        # Normalize to str and ensure CRLF
        line = f"{data}\r\n"
        self.ser.write(line.encode())
        self.ser.flush()

        # Collect reply lines until idle
        old_timeout = self.ser.timeout
        self.ser.timeout = read_timeout

        lines = []
        idle = 0
        while idle < idle_loops:
            chunk = self.ser.read_until()  # reads until '\n' or timeout
            if chunk:
                try:
                    s = chunk.decode(errors="replace").rstrip("\r\n")
                except Exception:
                    s = repr(chunk)
                lines.append(s)
                idle = 0
            else:
                idle += 1

        # Restore previous timeout
        self.ser.timeout = old_timeout
        return "\n".join(lines)

    def get_pin_status(self, pcfid: int = 0):
        """Query pin status of a PCF; returns raw text response."""
        return self.send_data(f"PINSTAT {pcfid}")

    def disconnect(self):
        if self.ser:
            try:
                self.ser.close()
            finally:
                self.ser = None


def main():
    parser = argparse.ArgumentParser(description="Send data to Pico over USB CDC")
    parser.add_argument("status", type=str, nargs=1, help="Command verb, e.g., ON/OFF/PINSTAT/PCFSTAT/PICOSTAT/HELP")
    parser.add_argument("pin", type=str, nargs=argparse.REMAINDER, help="Arguments (e.g., pin numbers)")
    args = parser.parse_args()

    comm = usbcomm()
    ports = comm.findpico()
    if not ports:
        # Fallback to all ports and hope for the best, because of course.
        all_ports = comm.listports()
        if not all_ports:
            print("ERROR: No serial ports found", file=sys.stderr)
            sys.exit(2)
        port = all_ports[0]
        print(f"WARNING: Pico not detected; falling back to {port}", file=sys.stderr)
    else:
        port = ports[0]

    try:
        comm.connect(port)
    except Exception as e:
        print(f"ERROR: Failed to open {port}: {e}", file=sys.stderr)
        sys.exit(3)

    try:
        data = " ".join([*args.status, *args.pin]).strip()
        if not data:
            print("ERROR: Empty command", file=sys.stderr)
            sys.exit(4)

        print("Send", data)
        ret = comm.send_data(data)
        print(ret)
    finally:
        comm.disconnect()


if __name__ == "__main__":
    main()

