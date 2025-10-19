#!/usr/bin/env python3
"""
Simple keyboard controller for the ESP32 robot over Bluetooth classic (SPP).

1. Pair your computer with the ESP32 device name announced in Robot.ino.
2. Identify the outbound COM port (Windows) or /dev/tty.* device (macOS/Linux) created
   for the Bluetooth serial profile.
3. Run this script, passing the port name and (optionally) a baud rate.
4. Use the indicated keys to drive the robot; press 'q' to quit.
5. Alternatively, set DEFAULT_PORT/DEFAULT_BAUD below to skip command-line flags.
"""

import argparse
import importlib.util
import os
import runpy
import sys
import threading
import time
from typing import Dict, Optional, Tuple, cast

import serial

# Default connection parameters — adjust these to match your setup.
DEFAULT_PORT: Optional[str] = "COM4"  # Example: "COM8" on Windows or "/dev/rfcomm0" on Linux
DEFAULT_BAUD: int = 115200
DEFAULT_ECHO: bool = False

# Keepalive interval: seconds between idle "ping" writes to prevent the Bluetooth link
# from timing out. Set to 0 to disable keepalive traffic.
KEEPALIVE_INTERVAL_SECONDS: float = 1.5

COMMAND_KEYS = {
    "w": "forward",
    "s": "reverse",
    "a": "turn left",
    "d": "turn right",
    "j": "slow down",
    "k": "speed up",
    " ": "stop",
}

RECONNECT_DELAY_SECONDS = 2.0

HANDSHAKE_PASSWORD = "robot"
HANDSHAKE_REQUEST = "?"
HANDSHAKE_RESPONSE = f"!{HANDSHAKE_PASSWORD}"
HANDSHAKE_ACK = "HANDSHAKE_OK"
HANDSHAKE_FAIL = "HANDSHAKE_FAIL"
HANDSHAKE_WAIT_SECONDS = 3.0
DEFAULT_KEEPALIVE_SCRIPT = os.path.join(os.path.dirname(__file__), "keepalive_probe.py")
DEFAULT_KEEPALIVE_DURATION = 3.0
DEFAULT_KEEPALIVE_INTERVAL = 0.8


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Send single-character drive commands to the ESP32 robot over Bluetooth serial."
    )
    port_required = DEFAULT_PORT is None
    port_help = (
        "Serial port associated with the ESP32 Bluetooth SPP connection (e.g. COM8 or /dev/rfcomm0)."
    )
    if DEFAULT_PORT:
        port_help += f" Default: {DEFAULT_PORT}."
    else:
        port_help += " Required if DEFAULT_PORT is not set."
    parser.add_argument(
        "--port",
        default=DEFAULT_PORT,
        required=port_required,
        help=port_help,
    )
    parser.add_argument(
        "--baud",
        type=int,
        default=DEFAULT_BAUD,
        help=f"Baud rate for the serial link (must match Serial.begin in the sketch). Default: {DEFAULT_BAUD}.",
    )
    parser.add_argument(
        "--echo",
        dest="echo",
        action="store_true",
        help="Echo the command that is sent for easier debugging.",
    )
    parser.add_argument(
        "--no-echo",
        dest="echo",
        action="store_false",
        help="Disable command echo (overrides --echo).",
    )
    parser.set_defaults(echo=DEFAULT_ECHO)
    parser.add_argument(
        "--pre-keepalive",
        action="store_true",
        help="Run the keepalive_probe helper before starting the controller.",
    )
    parser.add_argument(
        "--keepalive-script",
        default=DEFAULT_KEEPALIVE_SCRIPT,
        help="Path to keepalive_probe.py (default: bundled script).",
    )
    parser.add_argument(
        "--keepalive-duration",
        type=float,
        default=DEFAULT_KEEPALIVE_DURATION,
        help="Seconds to run the keepalive helper before connecting.",
    )
    parser.add_argument(
        "--keepalive-interval",
        type=float,
        default=DEFAULT_KEEPALIVE_INTERVAL,
        help="Interval between keepalive writes during the pre-run helper.",
    )
    parser.add_argument(
        "--keepalive-ports",
        nargs="+",
        default=None,
        help="Ports to pass to keepalive helper (falls back to detection if omitted).",
    )
    return parser.parse_args()


def _windows_key_reader():
    import msvcrt

    while True:
        ch = msvcrt.getwch()
        # Skip special key prefixes (arrows, function keys, etc.)
        if ch in ("\x00", "\xe0"):
            if msvcrt.kbhit():
                msvcrt.getwch()
            continue
        if ch in ("\x03", "\x1a"):  # Ctrl+C, Ctrl+Z
            raise KeyboardInterrupt
        yield ch


def _posix_key_reader():
    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        while True:
            rlist, _, _ = select.select([sys.stdin], [], [], 0.1)
            if sys.stdin in rlist:
                ch = sys.stdin.read(1)
                if ch == "\x03":  # Ctrl+C
                    raise KeyboardInterrupt
                yield ch
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


def key_stream():
    if sys.platform.startswith("win"):
        yield from _windows_key_reader()
    else:
        yield from _posix_key_reader()


def print_prompt() -> None:
    print("> ", end="", flush=True)


def ensure_connection(
    port_state: Dict[str, object],
    port_lock: threading.Lock,
    reconnect_lock: threading.Lock,
    args: argparse.Namespace,
    stop_event: threading.Event,
    *,
    retry_message: bool,
) -> Tuple[Optional[serial.Serial], bool]:
    while not stop_event.is_set():
        with port_lock:
            handshake_event = cast(
                threading.Event,
                port_state.setdefault("handshake_event", threading.Event()),
            )
            port = cast(Optional[serial.Serial], port_state.get("port"))
            if port and port.is_open:
                return port, False

        if not reconnect_lock.acquire(blocking=False):
            if stop_event.wait(0.1):
                return None, False
            continue

        try:
            with port_lock:
                port = cast(Optional[serial.Serial], port_state.get("port"))
                if port and port.is_open:
                    return port, False
                if port:
                    try:
                        port.close()
                    except serial.SerialException:
                        pass
                port_state["port"] = None
                port_state["announce_reconnect"] = False
                port_state["last_write"] = time.monotonic()
                handshake_event = cast(
                    threading.Event,
                    port_state.setdefault("handshake_event", threading.Event()),
                )
                handshake_event.clear()

            if retry_message:
                print("\nBluetooth link lost. Attempting to reconnect...")

            while not stop_event.is_set():
                try:
                    new_port = serial.Serial(
                        args.port,
                        args.baud,
                        timeout=0.1,
                        write_timeout=0.5,
                        rtscts=False,
                        dsrdtr=False,
                    )
                    new_port.setDTR(True)
                    new_port.setRTS(True)
                    new_port.reset_input_buffer()
                    new_port.reset_output_buffer()
                    try:
                        new_port.write(b"\n")
                        new_port.flush()
                    except serial.SerialException:
                        pass
                except serial.SerialException as exc:
                    if retry_message:
                        print(
                            f"Reconnect failed: {exc}; retrying in {RECONNECT_DELAY_SECONDS:.1f}s."
                        )
                    if stop_event.wait(RECONNECT_DELAY_SECONDS):
                        return None, False
                    continue

                with port_lock:
                    port_state["port"] = new_port
                    if port_state.get("has_connected"):
                        port_state["announce_reconnect"] = True
                    else:
                        port_state["has_connected"] = True
                        port_state["announce_reconnect"] = False
                    port_state["last_write"] = time.monotonic()
                    handshake_event = cast(
                        threading.Event,
                        port_state.setdefault("handshake_event", threading.Event()),
                    )
                    handshake_event.clear()
                return new_port, True
        finally:
            reconnect_lock.release()

    return None, False


def serial_reader(
    port_state: Dict[str, object],
    port_lock: threading.Lock,
    reconnect_lock: threading.Lock,
    args: argparse.Namespace,
    stop_event: threading.Event,
) -> None:
    connected_once = False
    while not stop_event.is_set():
        port, _ = ensure_connection(
            port_state,
            port_lock,
            reconnect_lock,
            args,
            stop_event,
            retry_message=connected_once,
        )
        if port is None:
            break

        if not connected_once:
            connected_once = True

        with port_lock:
            handshake_event = cast(
                threading.Event,
                port_state.setdefault("handshake_event", threading.Event()),
            )
            should_announce = cast(bool, port_state.get("announce_reconnect", False))
            if should_announce:
                port_state["announce_reconnect"] = False

        if should_announce:
            print("\nSerial link re-established. Ready for commands.")
            print_prompt()

        try:
            data = port.readline()
        except serial.SerialException as exc:
            if stop_event.is_set():
                break
            print(f"\nSerial read error: {exc}")
            with port_lock:
                current = cast(Optional[serial.Serial], port_state.get("port"))
                if current is port:
                    port_state["port"] = None
                    port_state["announce_reconnect"] = False
                    port_state["last_write"] = time.monotonic()
            continue

        if data:
            try:
                decoded = data.decode("utf-8", errors="replace").rstrip()
            except UnicodeDecodeError:
                decoded = repr(data)
            if decoded:
                if decoded == HANDSHAKE_REQUEST:
                    try:
                        port.write(f"{HANDSHAKE_RESPONSE}\n".encode("utf-8"))
                        port.flush()
                    except serial.SerialException as exc:
                        if stop_event.is_set():
                            break
                        print(f"\nHandshake response failed: {exc}")
                        with port_lock:
                            current = cast(Optional[serial.Serial], port_state.get("port"))
                            if current is port:
                                port_state["port"] = None
                                port_state["announce_reconnect"] = False
                                port_state["last_write"] = time.monotonic()
                    else:
                        with port_lock:
                            port_state["last_write"] = time.monotonic()
                    continue

                if decoded == HANDSHAKE_ACK:
                    with port_lock:
                        handshake_event = cast(
                            threading.Event,
                            port_state.setdefault("handshake_event", threading.Event()),
                        )
                        handshake_event.set()
                        port_state["last_write"] = time.monotonic()
                    print("\r[ESP32] Handshake complete.")
                    print_prompt()
                    continue

                if decoded == HANDSHAKE_FAIL:
                    with port_lock:
                        handshake_event = cast(
                            threading.Event,
                            port_state.setdefault("handshake_event", threading.Event()),
                        )
                        handshake_event.clear()
                        port_state["last_write"] = time.monotonic()
                    print("\r[ESP32] Handshake failed (bad password).")
                    print_prompt()
                    continue

                print(f"\r[ESP32] {decoded}")
                print_prompt()
        else:
            time.sleep(0.02)


def keepalive_sender(
    port_state: Dict[str, object],
    port_lock: threading.Lock,
    reconnect_lock: threading.Lock,
    args: argparse.Namespace,
    stop_event: threading.Event,
) -> None:
    if KEEPALIVE_INTERVAL_SECONDS <= 0:
        return

    connected_once = False
    while not stop_event.is_set():
        if stop_event.wait(KEEPALIVE_INTERVAL_SECONDS):
            break

        with port_lock:
            last_write = cast(float, port_state.get("last_write", 0.0))
            handshake_event = cast(
                threading.Event,
                port_state.setdefault("handshake_event", threading.Event()),
            )
        now = time.monotonic()
        if not handshake_event.is_set():
            continue
        if now - last_write < KEEPALIVE_INTERVAL_SECONDS:
            continue

        port, _ = ensure_connection(
            port_state,
            port_lock,
            reconnect_lock,
            args,
            stop_event,
            retry_message=connected_once,
        )
        if port is None:
            break

        connected_once = True

        try:
            port.write(b"\n")
            port.flush()
        except serial.SerialException:
            if stop_event.is_set():
                break
            with port_lock:
                current = cast(Optional[serial.Serial], port_state.get("port"))
                if current is port:
                    port_state["port"] = None
                    port_state["announce_reconnect"] = False
                    port_state["last_write"] = time.monotonic()
            continue

        with port_lock:
            port_state["last_write"] = time.monotonic()


def main():
    args = parse_args()

    if args.port is None:
        print("No serial port configured. Set DEFAULT_PORT at the top of the script or pass --port.")
        return 1

    stop_event = threading.Event()
    port_lock = threading.Lock()
    reconnect_lock = threading.Lock()
    port_state: Dict[str, object] = {
        "port": None,
        "announce_reconnect": False,
        "has_connected": False,
        "last_write": time.monotonic(),
        "handshake_event": threading.Event(),
    }

    port, _ = ensure_connection(
        port_state,
        port_lock,
        reconnect_lock,
        args,
        stop_event,
        retry_message=False,
    )
    if port is None:
        print("Unable to establish Bluetooth serial connection; exiting.")
        return 1

    print("Connected to ESP32 Bluetooth serial port.")
    print("Controls:", ", ".join(f"{k.upper()}={v}" for k, v in COMMAND_KEYS.items()))
    print("Press 'q' to quit.\n")
    print_prompt()

    connected_once_main = True

    reader_thread = threading.Thread(
        target=serial_reader,
        args=(port_state, port_lock, reconnect_lock, args, stop_event),
        daemon=True,
    )
    reader_thread.start()

    keepalive_thread: Optional[threading.Thread] = None
    if KEEPALIVE_INTERVAL_SECONDS > 0:
        keepalive_thread = threading.Thread(
            target=keepalive_sender,
            args=(port_state, port_lock, reconnect_lock, args, stop_event),
            daemon=True,
        )
        keepalive_thread.start()

    handshake_event = cast(
        threading.Event, port_state.setdefault("handshake_event", threading.Event())
    )

    try:
        for key in key_stream():
            if stop_event.is_set():
                break

            if key.lower() == "q":
                print("\nExiting.")
                break

            if key in ("\r", "\n"):
                print_prompt()
                continue

            command = key.lower()
            if command not in COMMAND_KEYS:
                print(
                    f"\rIgnored {repr(key)} (valid keys: {', '.join(COMMAND_KEYS.keys())}, q to quit)"
                )
                print_prompt()
                continue

            port, _ = ensure_connection(
                port_state,
                port_lock,
                reconnect_lock,
                args,
                stop_event,
                retry_message=connected_once_main,
            )
            if port is None:
                break

            if not handshake_event.is_set():
                print("\rWaiting for ESP32 handshake...", end="", flush=True)
                if not handshake_event.wait(timeout=HANDSHAKE_WAIT_SECONDS):
                    print("\rHandshake not complete yet; retrying command.")
                    print_prompt()
                    continue
                print("\r", end="", flush=True)
                print_prompt()

            try:
                port.write(command.encode("utf-8"))
                port.flush()
            except serial.SerialException as exc:
                print(f"\nSerial write error: {exc}")
                with port_lock:
                    current = port_state.get("port")
                    if current is port:
                        port_state["port"] = None
                        port_state["announce_reconnect"] = False
                        port_state["last_write"] = time.monotonic()
                        handshake_event.clear()
                continue

            if args.echo:
                print(f"\rSent '{command}' ({COMMAND_KEYS[command]})")
            with port_lock:
                port_state["last_write"] = time.monotonic()
            print_prompt()
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
    finally:
        stop_event.set()
        reader_thread.join(timeout=1.0)
        if keepalive_thread is not None:
            keepalive_thread.join(timeout=1.0)
        with port_lock:
            current_port = cast(Optional[serial.Serial], port_state.get("port"))
            port_state["port"] = None
            port_state["announce_reconnect"] = False
        if current_port:
            try:
                current_port.close()
            except serial.SerialException:
                pass

    return 0


if __name__ == "__main__":
    sys.exit(main())
