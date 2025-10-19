#!/usr/bin/env python3
"""
Bluetooth serial keepalive helper.

Run this script before the ESP32 sketch finishes setup() to keep Windows from
tearing down the Bluetooth SPP link. By default it auto-detects Bluetooth COM
ports, opens the first match, and keeps it open while periodically writing a
newline until you press Ctrl+C.
"""

import argparse
import itertools
import sys
import time
from typing import Iterable, List, Sequence

import serial
from serial.tools import list_ports


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Send periodic newline pings to one or more serial ports."
    )
    parser.add_argument(
        "--ports",
        nargs="+",
        default=None,
        help="Ports to try (order matters). Default: auto-detect Bluetooth ports.",
    )
    parser.add_argument(
        "--baud",
        type=int,
        default=115200,
        help="Baud rate to use when opening the port. Default: 115200.",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=1.0,
        help="Seconds between keepalive writes. Default: 1.0.",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=0.0,
        help="Optional total run time in seconds; 0 = run until Ctrl+C.",
    )
    parser.add_argument(
        "--cycle",
        action="store_true",
        help="Cycle through all candidate ports instead of holding the first open.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress per-iteration logging; only print warnings/errors.",
    )
    return parser.parse_args(argv)


def detect_bluetooth_ports() -> List[str]:
    candidates: List[str] = []
    for info in list_ports.comports():
        description = (info.description or "").lower()
        hwid = (info.hwid or "").lower()
        if "bluetooth" in description or "rfcomm" in description or "bth" in hwid:
            candidates.append(info.device)
    return candidates


def iter_ports(ports: Sequence[str]) -> Iterable[str]:
    # Cycle through provided list; filter empty names
    pruned = [port for port in ports if port]
    return itertools.cycle(pruned) if pruned else []


def open_serial(port: str, baud: int):
    ser = serial.Serial(
        port,
        baud,
        timeout=0.2,
        write_timeout=0.3,
        dsrdtr=False,
        rtscts=False,
    )
    ser.setDTR(True)
    ser.setRTS(True)
    ser.reset_input_buffer()
    ser.reset_output_buffer()
    return ser


def pump_keepalive(ser: serial.Serial, interval: float, duration: float, quiet: bool) -> None:
    start = time.monotonic()
    try:
        while True:
            ser.write(b"\n")
            ser.flush()
            if not quiet:
                pending = ser.in_waiting
                if pending:
                    reply = ser.read(min(64, pending)).decode("utf-8", errors="replace")
                    print(f"[{ser.port}] echoed: {reply.strip()}")
                else:
                    print(f"[{ser.port}] keepalive sent.")
            if 0 < duration <= (time.monotonic() - start):
                break
            time.sleep(max(0.05, interval))
    except serial.SerialException as exc:
        if not quiet:
            print(f"[{ser.port}] serial error: {exc}")


def ping_once(port: str, baud: int, quiet: bool) -> None:
    try:
        with open_serial(port, baud) as ser:
            ser.write(b"\n")
            ser.flush()
            if not quiet:
                print(f"[{port}] keepalive sent.")
    except serial.SerialException as exc:
        if not quiet:
            print(f"[{port}] open failed: {exc}")


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)

    if args.ports is not None:
        ports = list(dict.fromkeys(args.ports))
    else:
        ports = detect_bluetooth_ports()
        if "COM5" not in ports:
            ports.insert(0, "COM5")
        ports = list(dict.fromkeys(ports))
    if not ports:
        print("No candidate ports found. Use --ports to specify manually.", file=sys.stderr)
        return 2

    if not args.quiet:
        print("Keepalive candidate ports:", ", ".join(ports))

    if args.cycle:
        start = time.monotonic()
        sequence = iter_ports(ports)
        if not sequence:
            print("No usable ports in cycle list.", file=sys.stderr)
            return 2
        try:
            while True:
                port = next(sequence)
                ping_once(port, args.baud, args.quiet)
                if 0 < args.duration <= (time.monotonic() - start):
                    break
                time.sleep(max(0.05, args.interval))
        except KeyboardInterrupt:
            if not args.quiet:
                print("Interrupted, exiting.")
        return 0

    # Hold the first viable port open
    start = time.monotonic()
    last_error: serial.SerialException | None = None
    try:
        while True:
            for port in ports:
                try:
                    with open_serial(port, args.baud) as ser:
                        if not args.quiet:
                            print(f"Holding {port} open for keepalive pings. Ctrl+C to stop.")
                        pump_keepalive(ser, args.interval, args.duration, args.quiet)
                        return 0
                except serial.SerialException as exc:
                    last_error = exc
                    if not args.quiet:
                        print(f"[{port}] open failed (will retry): {exc}")
                    continue

            if 0 < args.duration <= (time.monotonic() - start):
                break
            time.sleep(max(0.1, args.interval))
    except KeyboardInterrupt:
        if not args.quiet:
            print("Interrupted, exiting.")
        return 0

    if last_error:
        print(f"Failed to open any port before timeout: {last_error}", file=sys.stderr)
    else:
        print("No ports could be opened before timeout.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
