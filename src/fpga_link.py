"""
fpga_link.py
============

The host end of the wire to the real board.

Two layers, deliberately separated:

``RelayLinkProtocol``
    Pure bytes in, bytes out. No serial port, no hardware, no I/O at all -
    which is what lets the protocol be verified against an Icarus simulation
    of the actual RTL (see ``fpga/scripts/protocol_check.py``). The same class
    encodes the simulation stimulus and decodes the simulated replies, so the
    Python and the Verilog are checked against each other rather than against
    two separate hand-written specs.

``RelayHardwareLink``
    Wraps that in a transport, with timeouts and resynchronisation. Two
    backends: a virtual COM port via pyserial, or FTDI's D2XX directly -
    which Digilent boards need, because their JTAG driver claims the FT2232H
    and no COM port is created for the UART channel at all.

Protocol (see :mod:`fpga_export` for the RTL that speaks the other end)::

    host -> FPGA   0xAA, pixel[7:0], {7'b0, pixel[8]}
    FPGA -> host   0x55, is_zero, acc[7:0], acc[15:8], acc[23:16], checksum

``acc`` is the raw fixed-point accumulator, sign-extended to 24 bits. Getting
it back means the host can check the board's *arithmetic* against the model,
not merely agree on a yes/no answer - which is how you catch a quantisation
mistake instead of just a wiring one.
"""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from typing import Iterable, Sequence

from model import N_INPUTS

#: Framing bytes, matched to the constants compiled into the RTL.
SYNC_HOST = 0xAA
SYNC_DEVICE = 0x55

REQUEST_LEN = 3
REPLY_LEN = 6

#: Width the accumulator is sign-extended to on the wire.
ACC_WIRE_BITS = 24

DEFAULT_BAUD = 115_200


class LinkError(RuntimeError):
    """Raised when the board answers with something unusable."""


@dataclass(frozen=True)
class HardwareReply:
    """One classification as the board reported it."""

    is_zero: bool
    accumulator: int          # signed, raw fixed-point
    raw: bytes

    def dequantised(self, frac_bits: int = 12) -> float:
        """The accumulator as a float, comparable with ``ForwardTrace.logit``."""
        return self.accumulator / (1 << frac_bits)

    @property
    def label(self) -> str:
        return "0" if self.is_zero else "NOT 0"


class RelayLinkProtocol:
    """Encode requests and decode replies. Stateless and I/O-free."""

    @staticmethod
    def encode(bits: Sequence[int]) -> bytes:
        """Turn a 9-element binary vector into the 3-byte request frame."""
        flat = [int(b) & 1 for b in bits]
        if len(flat) != N_INPUTS:
            raise ValueError(f"expected {N_INPUTS} bits, got {len(flat)}")
        word = 0
        for index, bit in enumerate(flat):
            word |= bit << index
        return bytes((SYNC_HOST, word & 0xFF, (word >> 8) & 0x01))

    @staticmethod
    def encode_many(patterns: Iterable[Sequence[int]]) -> bytes:
        """Concatenate request frames - used to build simulation stimulus."""
        return b"".join(RelayLinkProtocol.encode(p) for p in patterns)

    @staticmethod
    def checksum(payload: bytes) -> int:
        """XOR of the four payload bytes, exactly as the RTL computes it."""
        result = 0
        for byte in payload:
            result ^= byte
        return result & 0xFF

    @staticmethod
    def decode(frame: bytes) -> HardwareReply:
        """Parse one 6-byte reply frame, verifying sync and checksum."""
        if len(frame) != REPLY_LEN:
            raise LinkError(f"reply must be {REPLY_LEN} bytes, got {len(frame)}")
        if frame[0] != SYNC_DEVICE:
            raise LinkError(f"bad sync byte 0x{frame[0]:02X}, "
                            f"expected 0x{SYNC_DEVICE:02X}")

        payload = frame[1:5]
        expected = RelayLinkProtocol.checksum(payload)
        if frame[5] != expected:
            raise LinkError(f"checksum mismatch: got 0x{frame[5]:02X}, "
                            f"computed 0x{expected:02X}")

        raw = payload[1] | (payload[2] << 8) | (payload[3] << 16)
        # Two's complement over the wire width.
        if raw & (1 << (ACC_WIRE_BITS - 1)):
            raw -= 1 << ACC_WIRE_BITS

        return HardwareReply(is_zero=bool(payload[0] & 1), accumulator=raw,
                             raw=bytes(frame))

    @staticmethod
    def decode_stream(data: bytes) -> list[HardwareReply]:
        """Decode a run of back-to-back reply frames.

        Used by the simulation check, where every byte the DUT emitted was
        captured and there is no resynchronisation to do.
        """
        if len(data) % REPLY_LEN:
            raise LinkError(f"{len(data)} bytes is not a whole number of "
                            f"{REPLY_LEN}-byte replies")
        return [RelayLinkProtocol.decode(data[i:i + REPLY_LEN])
                for i in range(0, len(data), REPLY_LEN)]


# --------------------------------------------------------------------------
# Transports
# --------------------------------------------------------------------------
#
# Two ways to reach the board, because Digilent boards need both:
#
# * **Virtual COM port** (pyserial) - what you get on a plain FTDI cable, or
#   on a Digilent board once "Load VCP" is ticked in Device Manager.
# * **D2XX** (ftd2xx) - Digilent program the FT2232H's EEPROM with their own
#   descriptors and ship the D2XX driver for JTAG, so out of the box channel B
#   often exposes *no* COM port at all. D2XX talks to it directly.
#
# Port identifiers:  "COM5"  -> VCP,  "ftdi:210328B99660B" -> D2XX by serial.

FTDI_PREFIX = "ftdi:"


class _SerialTransport:
    """pyserial-backed transport (a virtual COM port)."""

    def __init__(self, port: str, baud: int, timeout: float) -> None:
        try:
            import serial
        except ImportError as error:
            raise LinkError("pyserial is not installed "
                            "(pip install pyserial)") from error
        try:
            self._port = serial.Serial(port, baud, timeout=timeout,
                                       write_timeout=timeout)
        except Exception as error:
            raise LinkError(f"cannot open {port}: {error}") from error

    def write(self, data: bytes) -> None:
        self._port.write(data)
        self._port.flush()

    def read(self, count: int) -> bytes:
        return self._port.read(count)

    def reset_input(self) -> None:
        try:
            self._port.reset_input_buffer()
        except Exception:
            pass

    def close(self) -> None:
        try:
            self._port.close()
        except Exception:
            pass

    @property
    def is_open(self) -> bool:
        return bool(getattr(self._port, "is_open", False))


class _D2xxTransport:
    """FTDI D2XX transport, for boards that expose no COM port."""

    def __init__(self, identifier: str, baud: int, timeout: float) -> None:
        try:
            import ftd2xx
            from ftd2xx import defines
        except ImportError as error:
            raise LinkError("ftd2xx is not installed (pip install ftd2xx)") from error

        serial_number = identifier[len(FTDI_PREFIX):]
        try:
            self._device = ftd2xx.openEx(serial_number.encode("ascii"))
            self._device.setBaudRate(baud)
            self._device.setDataCharacteristics(defines.BITS_8,
                                                defines.STOP_BITS_1,
                                                defines.PARITY_NONE)
            self._device.setFlowControl(defines.FLOW_NONE, 0, 0)
            # D2XX timeouts are in milliseconds.
            self._device.setTimeouts(int(timeout * 1000), int(timeout * 1000))
            # The FT2232H buffers reads until its latency timer expires -
            # 16 ms by default, which would dominate a 9-byte round trip and
            # make the board feel far slower than it is. 1 ms is the minimum.
            try:
                self._device.setLatencyTimer(1)
            except Exception:
                pass
            self._device.purge(defines.PURGE_RX | defines.PURGE_TX)
        except Exception as error:
            raise LinkError(f"cannot open {identifier}: {error}") from error
        self._open = True

    def write(self, data: bytes) -> None:
        self._device.write(data)

    def read(self, count: int) -> bytes:
        # D2XX read() returns up to `count` bytes, or fewer on timeout.
        return self._device.read(count)

    def reset_input(self) -> None:
        try:
            from ftd2xx import defines
            self._device.purge(defines.PURGE_RX)
        except Exception:
            pass

    def close(self) -> None:
        try:
            self._device.close()
        except Exception:
            pass
        self._open = False

    @property
    def is_open(self) -> bool:
        return self._open


class RelayHardwareLink:
    """A connection to the board, over a COM port or straight through D2XX.

    Both backends are imported lazily, so the desktop app still runs (with
    hardware mode disabled) on a machine that has neither.

    Usage::

        with RelayHardwareLink("ftdi:210328B99660B") as link:
            reply = link.classify([1, 1, 1, 1, 0, 1, 1, 1, 1])
    """

    def __init__(self, port: str, *, baud: int = DEFAULT_BAUD,
                 timeout: float = 0.5) -> None:
        self.port = port
        self.baud = baud
        self.timeout = timeout
        self._transport = None

    # -- discovery --------------------------------------------------------

    @staticmethod
    def pyserial_available() -> bool:
        """Is a virtual-COM-port backend installed?"""
        return importlib.util.find_spec("serial") is not None

    @staticmethod
    def d2xx_available() -> bool:
        """Is the FTDI D2XX backend installed (needed for Digilent boards)?"""
        return importlib.util.find_spec("ftd2xx") is not None

    @staticmethod
    def available_ports() -> list[tuple[str, str]]:
        """Every reachable device, as ``(identifier, description)``.

        COM ports come first, then FTDI channels seen through D2XX. On a
        Digilent board only channel **B** is the UART - channel A is the JTAG
        engine Vivado uses, and opening it would fight the programmer - so
        channel A is deliberately left out.
        """
        found: list[tuple[str, str]] = []

        try:
            from serial.tools import list_ports
            for port in list_ports.comports():
                found.append((port.device, port.description or port.device))
        except Exception:
            pass

        try:
            import ftd2xx
            count = ftd2xx.createDeviceInfoList()
            for index in range(count):
                detail = ftd2xx.getDeviceInfoDetail(index)
                serial_number = detail.get("serial", b"").decode("ascii", "replace")
                description = detail.get("description", b"").decode("ascii", "replace")
                if not serial_number or serial_number.endswith("A"):
                    continue          # channel A is JTAG, not the UART
                found.append((f"{FTDI_PREFIX}{serial_number}",
                              f"{description} (D2XX)"))
        except Exception:
            pass

        return found

    # -- lifecycle --------------------------------------------------------

    def open(self) -> None:
        """Open the link. Raises :class:`LinkError` with a readable message."""
        if self.port.startswith(FTDI_PREFIX):
            self._transport = _D2xxTransport(self.port, self.baud, self.timeout)
        else:
            self._transport = _SerialTransport(self.port, self.baud, self.timeout)
        self.reset_input()

    def close(self) -> None:
        if self._transport is not None:
            self._transport.close()
            self._transport = None

    @property
    def is_open(self) -> bool:
        return self._transport is not None and self._transport.is_open

    def __enter__(self) -> "RelayHardwareLink":
        self.open()
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def reset_input(self) -> None:
        """Drop anything already buffered - stale bytes desynchronise framing."""
        if self._transport is not None:
            self._transport.reset_input()

    # -- the round trip ---------------------------------------------------

    def classify(self, bits: Sequence[int]) -> HardwareReply:
        """Send one frame and wait for the board's answer."""
        if not self.is_open:
            raise LinkError("link is not open")

        request = RelayLinkProtocol.encode(bits)
        try:
            self._transport.write(request)
        except Exception as error:
            raise LinkError(f"write failed: {error}") from error

        return RelayLinkProtocol.decode(self._read_frame())

    def _read_frame(self) -> bytes:
        """Read one reply, skipping bytes until the sync byte turns up.

        Resynchronising rather than trusting the stream matters on a real
        cable: a reset mid-reply, or a terminal left open on the same port,
        otherwise leaves every later frame off by a byte or two.
        """
        for _ in range(REPLY_LEN * 8):        # generous, but bounded
            head = self._transport.read(1)
            if not head:
                raise LinkError(f"timed out waiting for the board on {self.port}")
            if head[0] == SYNC_DEVICE:
                rest = b""
                while len(rest) < REPLY_LEN - 1:
                    chunk = self._transport.read(REPLY_LEN - 1 - len(rest))
                    if not chunk:
                        raise LinkError("reply truncated - check the baud rate")
                    rest += chunk
                return head + rest
        raise LinkError("no sync byte in the reply stream - wrong port or baud?")


# --------------------------------------------------------------------------
# `python src/fpga_link.py` - list ports, or round-trip against a real board
# --------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    from model import NeuronInference, bits_to_ascii, quantise

    parser = argparse.ArgumentParser(description="Talk to the relay neuron board")
    parser.add_argument("--port", help="serial port (omit to just list ports)")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD)
    parser.add_argument("--bits", default="111101111",
                        help="9-bit pattern to classify (default: the ideal '0')")
    parser.add_argument("--sweep", action="store_true",
                        help="run all 512 input states through the board and "
                             "compare every verdict and accumulator")
    args = parser.parse_args()

    if not args.port:
        ports = RelayHardwareLink.available_ports()
        if not ports:
            print("No serial ports found."
                  if RelayHardwareLink.pyserial_available()
                  else "pyserial is not installed (pip install pyserial)")
        for device, description in ports:
            print(f"  {device:<10} {description}")
        raise SystemExit(0)

    inference, _ = NeuronInference.load_or_train(verbose=False)
    fixed = quantise(inference)

    if args.sweep:
        # The board's entire state space is only 512 frames, so "tested" can
        # mean exhaustively tested rather than spot-checked.
        import time

        from model import all_patterns

        every = all_patterns().astype(int).tolist()
        mismatches: list[tuple[str, int, int, int, int]] = []
        started = time.perf_counter()

        with RelayHardwareLink(args.port, baud=args.baud) as link:
            for index, bits in enumerate(every):
                expected_acc, expected_fired = fixed.classify(bits)
                reply = link.classify(bits)
                if (reply.is_zero != expected_fired
                        or reply.accumulator != expected_acc):
                    mismatches.append((
                        "".join(str(b) for b in bits), int(reply.is_zero),
                        reply.accumulator, int(expected_fired), expected_acc))
                if (index + 1) % 64 == 0:
                    print(f"  {index + 1:3d}/512 ...", flush=True)

        elapsed = time.perf_counter() - started
        print(f"\n{len(every)} frames in {elapsed:.2f} s "
              f"({elapsed / len(every) * 1000:.2f} ms per round trip)")
        if mismatches:
            print(f"FAIL: {len(mismatches)} mismatches")
            for bits, hw_z, hw_a, md_z, md_a in mismatches[:10]:
                print(f"  {bits}  hw={hw_z} acc={hw_a:+d}  "
                      f"model={md_z} acc={md_a:+d}")
            raise SystemExit(1)
        print("PASS - the board matches the PyTorch model on all 512 states,")
        print("       verdict and accumulator, over the real UART.")
        raise SystemExit(0)

    pattern = [int(c) for c in args.bits.strip()]
    trace = inference.trace(pattern)
    expected_acc, expected_fired = fixed.classify(pattern)

    print(bits_to_ascii(pattern))
    with RelayHardwareLink(args.port, baud=args.baud) as link:
        reply = link.classify(pattern)

    print(f"\n  board    is_zero={int(reply.is_zero)}  acc={reply.accumulator:+d}"
          f"  ({reply.dequantised():+.4f})")
    print(f"  model    is_zero={int(expected_fired)}  acc={expected_acc:+d}"
          f"  ({trace.logit:+.4f})")
    agree = (reply.is_zero == expected_fired
             and reply.accumulator == expected_acc)
    print(f"\n  {'MATCH' if agree else 'MISMATCH'}")
    raise SystemExit(0 if agree else 1)
