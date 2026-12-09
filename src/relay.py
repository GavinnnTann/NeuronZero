"""
relay.py
========

The **digital twin** of the electromechanical hardware.

Nothing in this module knows that Tkinter exists.  It models the physical
machine - an input rank, a weight rank whose contacts form the ladder, and an
output relay driving a lamp - and it produces a *propagation plan*: a
time-stamped script of every state change, which the GUI simply replays.

That separation is the point of the project.  The same plan could drive:

* the Tkinter animation in :mod:`visualizer` (what we do today),
* an FPGA testbench stimulus file,
* a GPIO driver clacking 19 real relays on a board (the eventual goal).

Signal chain modelled here::

    pixel bit -> input relay -> weight relay -> contact ladder
              -> output relay -> lamp

There is no summing node and no comparator relay.  The ladder's wiring *is*
the threshold: it computes the neuron in integer form - border +1, centre
-2, fire at 7 or more (see :func:`integer_form`).  The weighted sum is still
tracked, because it is what the ladder encodes and what Panel D shows, but no
wire ever carries it.

Timing is taken from real relay datasheets (:class:`RelayTiming`), not
invented for the animation: the relay stack settles in about 16 ms, which is
far too fast to watch. The plan therefore carries both the real duration and
a slow-motion factor, so the simulation can be honest about the hardware and
still legible on screen.
"""

from __future__ import annotations

import math
import subprocess
import sys
import wave
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable, Iterable, Sequence

import numpy as np

from model import (
    BORDER_INDICES,
    CENTER_INDEX,
    ForwardTrace,
    N_INPUTS,
    PIXEL_NAMES,
    PIXEL_POSITIONS,
    RELAY_NAMES,
)

# --------------------------------------------------------------------------
# Component state model
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class RelayTiming:
    """How fast one family of relay actually switches, in milliseconds.

    These are catalogue figures, not guesses.  They matter because the demo
    pacing and the physical pacing are wildly different things: a bank of
    signal relays settles in about ten milliseconds, which is far too fast to
    watch.  Keeping the physics here and the slow-motion factor separate means
    the simulation can be honest about the hardware *and* legible on screen.

    ``spread_pct`` is unit-to-unit variation in operate time.  Real coils do
    not pull in together - winding resistance, spring tension and armature
    gap all vary - and that spread is exactly what makes a relay bank sound
    like a wave rather than a single clack.
    """

    key: str
    label: str
    part: str
    operate_ms: float      # coil energised -> contact closed
    release_ms: float      # coil de-energised -> contact open
    bounce_ms: float       # contact chatter after closing
    spread_pct: float      # unit-to-unit variation in operate time
    coil_mw: float = 180.0  # power drawn by one energised coil


#: Relay families worth building this with, fastest first.
RELAY_FAMILIES: dict[str, RelayTiming] = {
    "reed": RelayTiming(
        "reed", "Reed relay", "e.g. Coto 9007-05",
        operate_ms=0.5, release_ms=0.1, bounce_ms=0.3, spread_pct=10.0,
        coil_mw=50.0),
    # The G6S datasheet gives 4 ms as the *maximum* operate and release
    # time and no typical figure, so the twin uses the maximum - the same
    # number the SPICE coil model is solved from.
    "signal": RelayTiming(
        "signal", "Signal relay", "Omron G6S-2 DC5",
        operate_ms=4.0, release_ms=4.0, bounce_ms=1.0, spread_pct=15.0,
        coil_mw=140.0),
    "power": RelayTiming(
        "power", "Power relay", "Songle SRD-05VDC-SL-C",
        operate_ms=10.0, release_ms=5.0, bounce_ms=2.0, spread_pct=20.0,
        coil_mw=360.0),
    "telephone": RelayTiming(
        "telephone", "Telephone relay", "Bell-type, as used in relay computers",
        operate_ms=15.0, release_ms=8.0, bounce_ms=3.0, spread_pct=25.0,
        coil_mw=250.0),
}

#: What the BOM specifies, so the default simulation matches the default build.
DEFAULT_TIMING = RELAY_FAMILIES["signal"]

#: Slow-motion factor that puts a signal-relay bank at roughly one second.
DEFAULT_SPEED = 100.0

#: Time for the ESP32 to clock 16 bits into two 74HCT595s at ~1 MHz.
SHIFT_REGISTER_MS = 0.016

#: Clock rates worth running a 555 at. Below ~1 Hz the demo drags; above
#: ~8 Hz the individual clacks stop being distinguishable.
CLOCK_CHOICES: tuple[float, ...] = (1.0, 2.0, 4.0, 8.0)

#: Ticks a clocked classification takes: latch, nine relay positions,
#: ladder settle, verdict, output latch.
CLOCK_TICKS = 1 + N_INPUTS + 3


def five_five_five(frequency_hz: float, capacitor_uf: float = 10.0,
                   r1_k: float = 10.0) -> tuple[float, float]:
    """Solve a 555 astable for ``(R2 kOhm, duty cycle %)`` at *frequency_hz*.

    Standard astable: ``f = 1.44 / ((R1 + 2*R2) * C)``, duty cycle
    ``(R1 + R2) / (R1 + 2*R2)``.  Returned so the BOM can print real part
    values rather than hand-waving at "a 555 and some resistors".
    """
    total_k = 1440.0 / (frequency_hz * capacitor_uf)   # R1 + 2*R2, in kOhm
    r2_k = max((total_k - r1_k) / 2.0, 0.1)
    duty = (r1_k + r2_k) / (r1_k + 2.0 * r2_k) * 100.0
    return r2_k, duty


def unit_jitter(index: int, spread_pct: float) -> float:
    """A deterministic per-unit multiplier around 1.0, within ``spread_pct``.

    Deterministic so a recording is reproducible, but uncorrelated enough
    between neighbours to look like real scatter rather than a ramp.
    """
    phase = math.sin((index + 1) * 12.9898) * 43758.5453
    fraction = phase - math.floor(phase)          # [0, 1)
    return 1.0 + (fraction - 0.5) * 2.0 * (spread_pct / 100.0)


class RelayState(Enum):
    """Mechanical state of a single relay.

    ``PULLING`` is a transient used purely so the visualiser can draw the
    armature mid-flight and flash the contact - a real relay takes 5-15 ms to
    pull in, which is what makes the clack.
    """

    IDLE = "idle"            # coil de-energised, contact open
    PULLING = "pulling"      # coil energised, armature in flight
    ENERGIZED = "energized"  # coil energised, contact closed
    INHIBITED = "inhibited"  # coil energised but weight is negative (subtracts)


@dataclass
class Relay:
    """One electromechanical relay = one learned weight.

    In the physical build each relay's contact switches a precision resistor
    into the summing bus.  The resistor value encodes ``|weight|`` and the
    contact chosen (normally-open vs normally-closed, or which polarity rail
    it switches) encodes the *sign*.

    Attributes
    ----------
    index:
        0..8, matching the pixel index it is wired to.
    name:
        ``K1`` .. ``K9``.
    weight:
        The learned weight this relay embodies.
    input_bit:
        The pixel value currently applied to the coil.
    state:
        See :class:`RelayState`.
    """

    index: int
    name: str
    pixel_name: str
    position: tuple[int, int]
    weight: float
    input_bit: int = 0
    state: RelayState = RelayState.IDLE

    @property
    def energized(self) -> bool:
        """True when the coil is pulled in (contact closed)."""
        return self.state in (RelayState.PULLING, RelayState.ENERGIZED,
                              RelayState.INHIBITED)

    @property
    def contribution(self) -> float:
        """Current injected into the summing bus: ``bit * weight``."""
        return self.weight * self.input_bit

    @property
    def polarity(self) -> str:
        """``"excite"`` for a positive weight, ``"inhibit"`` for a negative one."""
        return "excite" if self.weight >= 0 else "inhibit"

    def apply_bit(self, bit: int) -> None:
        """Present a pixel value to the coil without energising it yet."""
        self.input_bit = int(bit)

    def energize(self) -> None:
        """Pull the armature in (only happens when the pixel bit is 1)."""
        if self.input_bit:
            self.state = (RelayState.ENERGIZED if self.weight >= 0
                          else RelayState.INHIBITED)
        else:
            self.state = RelayState.IDLE

    def release(self) -> None:
        """Drop the armature out and open the contact."""
        self.state = RelayState.IDLE


@dataclass
class SummingBus:
    """The neuron's running sum, tracked as the weight relays settle.

    No wire carries this number: the contact ladder counts border misses on
    two rails instead. It is kept because it is what the ladder's wiring
    encodes, and it is what Panel D shows alongside the relays.

    Relays do not pull in together - see :attr:`RelayTiming.spread_pct` - so
    contacts land out of index order and the accumulation is tracked as a
    *set* of settled relays rather than a prefix.  ``running`` remembers what
    the bus read as each one landed, which is what Panel D displays.
    """

    total: float = 0.0
    settled: set[int] = field(default_factory=set)
    running: dict[int, float] = field(default_factory=dict)
    active: bool = False

    def reset(self) -> None:
        self.total = 0.0
        self.settled = set()
        self.running = {}
        self.active = False

    def accumulate(self, index: int, running_sum: float) -> None:
        """Record that relay *index* has now been summed in."""
        self.settled.add(index)
        self.running[index] = running_sum
        self.total = running_sum
        self.active = True

    @property
    def settled_count(self) -> int:
        return len(self.settled)


@dataclass
class LadderVerdict:
    """What the contact ladder decided - the threshold, with no relay of its own.

    Current reaches the output coil only if at most one border contact is
    open and the centre relay's NC contact is still closed. That wiring is
    the comparison: there is no comparator coil, so there is no delay and no
    sound, and the verdict exists the moment the contacts settle. Digitally
    it is a single ``>``, and mathematically ``sigmoid(z) > 0.5``.
    """

    threshold: float = 0.0
    logit: float = 0.0
    fired: bool = False
    evaluated: bool = False

    def reset(self) -> None:
        self.logit = 0.0
        self.fired = False
        self.evaluated = False

    def evaluate(self, logit: float) -> bool:
        """Latch the comparison result; ``logit = weighted_sum + bias``."""
        self.logit = logit
        self.fired = logit > 0.0
        self.evaluated = True
        return self.fired


@dataclass
class OutputLamp:
    """The final indicator: lit means "this is a 0"."""

    lit: bool = False
    latched: bool = False
    probability: float = 0.0

    def reset(self) -> None:
        self.lit = False
        self.latched = False
        self.probability = 0.0

    def latch(self, fired: bool, probability: float) -> None:
        self.lit = fired
        self.latched = True
        self.probability = probability


# --------------------------------------------------------------------------
# The propagation plan (a timed script of hardware events)
# --------------------------------------------------------------------------

#: Sound cue names understood by :class:`RelaySoundEngine`.
SOUND_CLICK = "click"          # an ordinary relay pulling in
SOUND_TICK = "tick"            # quiet latch / clock tick
SOUND_RELEASE = "release"      # relays dropping out


@dataclass(frozen=True)
class RelayEvent:
    """One scheduled hardware state change.

    Attributes
    ----------
    time_ms:
        Offset from the start of the classification.
    stage:
        Index of the owning stage (1..5).
    kind:
        ``stage_begin`` | ``input_tap`` | ``coil`` | ``sum_step`` |
        ``threshold`` | ``output`` | ``settle``.
    target:
        Component index where meaningful (pixel/relay index), else ``-1``.
    sound:
        Cue to play, or ``None`` for a silent event.
    detail:
        Short human-readable description, shown in the status bar / log.
    payload:
        Extra numbers the visualiser needs (running sum, logit, ...).
    """

    time_ms: int
    stage: int
    kind: str
    target: int = -1
    sound: str | None = None
    detail: str = ""
    payload: dict = field(default_factory=dict, compare=False)


@dataclass(frozen=True)
class Stage:
    """One of the five macro stages of a classification."""

    index: int
    name: str
    description: str


#: The five stages, in order. Their durations come from the relay's operate
#: and bounce times, so stages 2 and 3 overlap - see :meth:`build_plan`.
STAGES: tuple[Stage, ...] = (
    Stage(1, "INPUT LATCH",
          "3x3 bitmap latched; input LEDs illuminate"),
    Stage(2, "COIL ENERGIZE",
          "Weight relays energise for every lit pixel"),
    Stage(3, "SUMMATION",
          "Contacts settle into the ladder - border +1 each, centre -2"),
    Stage(4, "THRESHOLD",
          "The ladder's wiring is the threshold: 7 or more, or no current"),
    Stage(5, "OUTPUT LATCH",
          "Output relay pulls in and lights the lamp"),
)


@dataclass
class PropagationPlan:
    """A complete, ordered script for one classification.

    ``total_ms`` is wall-clock time *as displayed*; ``real_ms`` is what the
    hardware would actually take.  The ratio is :attr:`speed`, the slow-motion
    factor - keeping both means the UI can show "11 ms, shown at 100x" rather
    than quietly implying the machine is slow.
    """

    events: tuple[RelayEvent, ...]
    total_ms: int
    trace: ForwardTrace
    timing: RelayTiming = DEFAULT_TIMING
    speed: float = DEFAULT_SPEED
    real_ms: float = 0.0
    clock_hz: float | None = None

    def __iter__(self):
        return iter(self.events)

    def __len__(self) -> int:
        return len(self.events)

    def format_pace(self) -> str:
        """``"11.4 ms real  -  shown at 100x"``, for the status bar."""
        if self.clock_hz:
            return (f"{CLOCK_TICKS} ticks at {self.clock_hz:g} Hz"
                    f"  =  {self.real_ms / 1000:.2f} s ({self.timing.label})")
        if self.speed == 1.0:
            return f"{self.real_ms:.1f} ms real time"
        return (f"{self.real_ms:.1f} ms real ({self.timing.label})"
                f"  -  shown at {self.speed:g}x")


# --------------------------------------------------------------------------
# The machine itself
# --------------------------------------------------------------------------


class RelayNetwork:
    """Stateful model of the whole relay accelerator.

    The GUI owns one of these, hands it a :class:`~model.ForwardTrace`, gets
    back a :class:`PropagationPlan`, and then calls :meth:`apply` for each
    event as its timer fires.  ``RelayNetwork`` mutates its components and the
    view redraws from them - no animation logic lives in the widgets.
    """

    def __init__(self, weights: Sequence[float], bias: float) -> None:
        self.bias = float(bias)
        self.relays: list[Relay] = [
            Relay(
                index=i,
                name=RELAY_NAMES[i],
                pixel_name=PIXEL_NAMES[i],
                position=PIXEL_POSITIONS[i],
                weight=float(weights[i]),
            )
            for i in range(N_INPUTS)
        ]
        #: Input-conditioning relays: one per pixel, ahead of the weight
        #: bank. They buffer the register from the coil bank and isolate
        #: the drive electronics from the summing side. They carry no
        #: weight and change no arithmetic - they are the first rank of
        #: real hardware the signal passes through.
        self.input_relays: list[Relay] = [
            Relay(index=i, name=f"KI{i + 1}", pixel_name=PIXEL_NAMES[i],
                  position=PIXEL_POSITIONS[i], weight=1.0)
            for i in range(N_INPUTS)
        ]
        self.input_taps: list[bool] = [False] * N_INPUTS
        self.bus = SummingBus()
        self.verdict = LadderVerdict(threshold=-float(bias))
        self.output_lamp = OutputLamp()
        self.current_stage: int = 0

    # -- parameter updates (used by the in-app "Retrain" button) ----------

    def update_parameters(self, weights: Sequence[float], bias: float) -> None:
        """Adopt freshly trained parameters without rebuilding the network."""
        self.bias = float(bias)
        self.verdict.threshold = -float(bias)
        for relay, w in zip(self.relays, weights):
            relay.weight = float(w)
        self.reset()

    # -- state ------------------------------------------------------------

    def reset(self) -> None:
        """Drop every relay out and clear the sum, verdict and lamp."""
        for relay in list(self.relays) + list(self.input_relays):
            relay.apply_bit(0)
            relay.release()
        self.input_taps = [False] * N_INPUTS
        self.bus.reset()
        self.verdict.reset()
        self.output_lamp.reset()
        self.current_stage = 0

    def load_inputs(self, bits: Sequence[int]) -> None:
        """Present a bitmap to the coils *without* energising anything."""
        for relay, bit in zip(self.relays, bits):
            relay.apply_bit(int(bit))
        for relay, bit in zip(self.input_relays, bits):
            relay.apply_bit(int(bit))

    @property
    def energized_relays(self) -> list[Relay]:
        return [r for r in self.relays if r.energized]

    @property
    def all_relays(self) -> list[Relay]:
        """Every physical relay on the board, in signal order."""
        return list(self.input_relays) + list(self.relays)

    @property
    def relay_count(self) -> int:
        """Input rank + weight rank + the output relay; the ladder has no coil."""
        return len(self.input_relays) + len(self.relays) + 1

    # -- plan construction ------------------------------------------------

    def build_clocked_plan(self, trace: ForwardTrace, *,
                           clock_hz: float = 4.0,
                           timing: RelayTiming = DEFAULT_TIMING,
                           speed: float = 1.0) -> PropagationPlan:
        """Compile *trace* into a script paced by an external clock.

        This is the Z3 / Harvard Mark I arrangement: a free-running oscillator
        (a 555 here) drives a ring counter that strobes one stage per tick, so
        the machine has a constant audible heartbeat whether or not it is
        doing anything.

        The sequencer walks **all nine relay positions**, not just the lit
        ones.  A dark pixel becomes a rest rather than a skipped beat, which
        keeps the rhythm even - and is what a commutator or stepper actually
        does, since it has no idea which positions will be energised.

        Note the clock only *sequences*; it cannot make a relay switch faster
        or slower.  Each coil still closes ``operate_ms`` after its tick, so
        the tick and the clack are two distinct sounds a few milliseconds
        apart.  The clock period must comfortably exceed operate + bounce -
        at 4 Hz that is 250 ms against 5 ms, a margin of 50x.
        """
        events: list[RelayEvent] = []
        bits = trace.inputs
        period_ms = 1000.0 / clock_hz

        def at(real_ms: float) -> int:
            return int(round(real_ms * speed))

        def tick_at(index: int) -> float:
            return index * period_ms

        # A tick on every beat, so the machine ticks even while idle.
        for n in range(CLOCK_TICKS):
            stage = (1 if n == 0 else
                     2 if n <= N_INPUTS else
                     4 if n <= N_INPUTS + 2 else 5)
            events.append(RelayEvent(
                time_ms=at(tick_at(n)), stage=stage, kind="clock",
                target=n, sound=SOUND_TICK,
                detail=f"clock tick {n + 1}/{CLOCK_TICKS}",
                payload={"tick": n},
            ))

        # -- tick 0: latch the frame --------------------------------------
        events.append(RelayEvent(at(0.0), 1, "stage_begin",
                                 detail=STAGES[0].description))
        for i in range(N_INPUTS):
            if bits[i]:
                events.append(RelayEvent(
                    time_ms=at(SHIFT_REGISTER_MS), stage=1, kind="input_tap",
                    target=i,
                    detail=f"{PIXEL_NAMES[i]} = 1  (row {PIXEL_POSITIONS[i][0]}, "
                           f"col {PIXEL_POSITIONS[i][1]})",
                ))
                events.append(RelayEvent(
                    time_ms=at(SHIFT_REGISTER_MS
                               + timing.operate_ms
                               * unit_jitter(i + 300, timing.spread_pct)),
                    stage=1, kind="input_coil", target=i, sound=SOUND_CLICK,
                    detail=f"KI{i + 1} pulls in  -  input rank buffers "
                           f"{PIXEL_NAMES[i]}",
                ))

        # -- ticks 1..9: step the sequencer across the relay bank ---------
        events.append(RelayEvent(at(tick_at(1)), 2, "stage_begin",
                                 detail=STAGES[1].description))
        events.append(RelayEvent(at(tick_at(1)), 3, "stage_begin",
                                 detail=STAGES[2].description))

        running = 0.0
        for i in range(N_INPUTS):
            beat = tick_at(1 + i)
            if not bits[i]:
                events.append(RelayEvent(
                    time_ms=at(beat), stage=2, kind="rest", target=i,
                    detail=f"{RELAY_NAMES[i]} stays open  -  {PIXEL_NAMES[i]} = 0",
                ))
                continue
            relay = self.relays[i]
            closes = beat + timing.operate_ms * unit_jitter(i, timing.spread_pct)
            events.append(RelayEvent(
                time_ms=at(closes), stage=2, kind="coil", target=i,
                sound=SOUND_CLICK,
                detail=f"{relay.name} pulls in on beat {i + 1}  -  "
                       f"w = {relay.weight:+.3f} ({relay.polarity})",
                payload={"weight": relay.weight},
            ))
            running += float(trace.contributions[i])
            events.append(RelayEvent(
                time_ms=at(closes + timing.bounce_ms), stage=3,
                kind="sum_step", target=i, sound=None,   # the clack is the sound
                detail=f"+ {trace.contributions[i]:+.3f}  ->  Σ = {running:+.3f}",
                payload={"running_sum": running,
                         "contribution": float(trace.contributions[i])},
            ))

        if not bits.any():
            events.append(RelayEvent(
                time_ms=at(tick_at(N_INPUTS)), stage=3, kind="sum_step",
                target=N_INPUTS - 1,
                detail="no contacts closed  ->  Σ = +0.000",
                payload={"running_sum": 0.0, "contribution": 0.0},
            ))

        # -- tick 10: the ladder has settled; tick 11: its verdict ---------
        # No comparator relay, so no operate time and no sound: the verdict
        # is whatever the settled contacts already say.
        events.append(RelayEvent(at(tick_at(N_INPUTS + 1)), 4, "stage_begin",
                                 detail=STAGES[3].description))
        threshold_beat = tick_at(N_INPUTS + 2)
        events.append(RelayEvent(
            time_ms=at(threshold_beat), stage=4, kind="threshold",
            detail=(f"sum {trace.weighted_sum:+.3f} vs threshold "
                    f"{trace.sum_threshold:+.3f}  ->  "
                    f"{'FIRE' if trace.fired else 'HOLD'}"),
            payload={"logit": trace.logit, "fired": trace.fired},
        ))

        # -- tick 12: latch the output ------------------------------------
        output_beat = tick_at(N_INPUTS + 3)
        events.append(RelayEvent(at(output_beat), 5, "stage_begin",
                                 detail=STAGES[4].description))
        verdict = (f'OUTPUT = 1  —  digit "{trace.target}"' if trace.fired
                   else f'OUTPUT = 0  —  not a "{trace.target}"')
        events.append(RelayEvent(
            time_ms=at(output_beat
                       + timing.operate_ms * unit_jitter(202, timing.spread_pct)),
            stage=5, kind="output",
            sound=SOUND_CLICK if trace.fired else None,
            detail=f"{verdict}   sigmoid = {trace.probability:.4f}",
            payload={"fired": trace.fired, "probability": trace.probability},
        ))
        total_real = output_beat + period_ms
        events.append(RelayEvent(
            at(total_real), 5, "settle",
            detail=f"Classification: "
                   f"{'digit' if trace.fired else 'not a'} {trace.target}"))

        events.sort(key=lambda e: (e.time_ms, e.stage))
        return PropagationPlan(events=tuple(events), total_ms=at(total_real),
                               trace=trace, timing=timing, speed=speed,
                               real_ms=total_real, clock_hz=clock_hz)

    def build_plan(self, trace: ForwardTrace, *,
                   timing: RelayTiming = DEFAULT_TIMING,
                   speed: float | None = None,
                   clock_hz: float | None = None) -> PropagationPlan:
        """Compile *trace* into a timed script, paced by real relay physics.

        Every timestamp is derived from *timing* - the coil's operate time,
        its contact bounce, and the unit-to-unit spread that makes a bank of
        relays land as a ragged wave instead of a single clack - and then
        multiplied by *speed*, the slow-motion factor.  ``speed = 1`` runs at
        true hardware pace (about 10 ms for signal relays, a blur); the
        default 100x stretches that to roughly a second.

        Note that stages 2 and 3 deliberately **overlap**.  In real hardware
        the summing node is electrical: the instant a contact settles its
        current joins the bus, so a relay's clack and its contribution are the
        same event.  Pretending otherwise would teach the wrong thing.

        Passing *clock_hz* hands off to :meth:`build_clocked_plan`, which
        paces the machine off an external oscillator instead.
        """
        if clock_hz:
            # A clocked machine is already slow enough to watch, so it runs
            # at true pace unless the caller insists otherwise.
            return self.build_clocked_plan(
                trace, clock_hz=clock_hz, timing=timing,
                speed=1.0 if speed is None else speed)

        speed = DEFAULT_SPEED if speed is None else speed
        events: list[RelayEvent] = []
        bits = trace.inputs
        active = [i for i in range(N_INPUTS) if bits[i]]

        def at(real_ms: float) -> int:
            """Real milliseconds -> display milliseconds."""
            return int(round(real_ms * speed))

        # -- Stage 1: clock the frame into the input register -------------
        events.append(RelayEvent(at(0.0), 1, "stage_begin", sound=SOUND_TICK,
                                 detail=STAGES[0].description))
        for n, i in enumerate(active):
            # Bits appear as they are shifted out of the 74HCT595 pair.
            shift_at = SHIFT_REGISTER_MS * (n + 1) / max(len(active), 1)
            events.append(RelayEvent(
                time_ms=at(shift_at), stage=1, kind="input_tap", target=i,
                detail=f"{PIXEL_NAMES[i]} = 1  (row {PIXEL_POSITIONS[i][0]}, "
                       f"col {PIXEL_POSITIONS[i][1]})",
            ))

        # The input rank is real hardware: its coils take the same operate
        # time as any other relay, so the weight bank cannot start until the
        # input contacts have closed.
        input_closes: dict[int, float] = {
            i: SHIFT_REGISTER_MS
               + timing.operate_ms * unit_jitter(i + 300, timing.spread_pct)
            for i in active
        }
        for i in sorted(active, key=lambda k: input_closes[k]):
            events.append(RelayEvent(
                time_ms=at(input_closes[i]), stage=1, kind="input_coil",
                target=i, sound=SOUND_CLICK,
                detail=f"KI{i + 1} pulls in  -  input rank buffers "
                       f"{PIXEL_NAMES[i]}",
            ))
        latched = (max(input_closes.values()) + timing.bounce_ms
                   if input_closes else SHIFT_REGISTER_MS)

        # -- Stage 2 + 3: coils pull in, and each contact joins the bus ---
        events.append(RelayEvent(at(latched), 2, "stage_begin",
                                 detail=STAGES[1].description))

        closes: dict[int, float] = {
            i: latched + timing.operate_ms * unit_jitter(i, timing.spread_pct)
            for i in active
        }
        # Contacts land in time order, not index order, so the bus accumulates
        # in whatever order the coils happen to win.
        order = sorted(active, key=lambda i: closes[i])

        for i in order:
            relay = self.relays[i]
            events.append(RelayEvent(
                time_ms=at(closes[i]), stage=2, kind="coil", target=i,
                sound=SOUND_CLICK,
                detail=f"{relay.name} pulls in after "
                       f"{closes[i] - latched:.2f} ms  -  w = {relay.weight:+.3f} "
                       f"({relay.polarity})",
                payload={"weight": relay.weight},
            ))

        if order:
            events.append(RelayEvent(
                at(closes[order[0]]), 3, "stage_begin",
                detail=STAGES[2].description))

        running = 0.0
        for i in order:
            running += float(trace.contributions[i])
            # The current joins the bus once the contact has stopped chattering.
            events.append(RelayEvent(
                time_ms=at(closes[i] + timing.bounce_ms), stage=3,
                kind="sum_step", target=i, sound=SOUND_TICK,
                detail=f"+ {trace.contributions[i]:+.3f}  ->  Σ = {running:+.3f}",
                payload={"running_sum": running,
                         "contribution": float(trace.contributions[i])},
            ))

        if order:
            settled = closes[order[-1]] + timing.bounce_ms
        else:
            # A blank frame still takes a settle time: the ladder has to be
            # read with every contact at rest.
            settled = latched + timing.operate_ms
            events.append(RelayEvent(
                at(settled), 3, "stage_begin", detail=STAGES[2].description))
            events.append(RelayEvent(
                time_ms=at(settled), stage=3, kind="sum_step",
                target=N_INPUTS - 1, sound=SOUND_TICK,
                detail="no contacts closed  ->  Σ = +0.000",
                payload={"running_sum": 0.0, "contribution": 0.0},
            ))

        # -- Stage 4: the settled ladder is the verdict --------------------
        # There is no comparator coil to wait for: the moment the last
        # contact stops bouncing, current either reaches the output coil or
        # it does not.
        events.append(RelayEvent(at(settled), 4, "stage_begin",
                                 detail=STAGES[3].description))
        threshold_at = settled
        events.append(RelayEvent(
            time_ms=at(threshold_at), stage=4, kind="threshold",
            detail=(f"sum {trace.weighted_sum:+.3f} vs threshold "
                    f"{trace.sum_threshold:+.3f}  ->  "
                    f"{'FIRE' if trace.fired else 'HOLD'}"),
            payload={"logit": trace.logit, "fired": trace.fired},
        ))

        # -- Stage 5: latch the output lamp -------------------------------
        events.append(RelayEvent(at(threshold_at), 5, "stage_begin",
                                 detail=STAGES[4].description))
        # Spell the verdict out: a bare "OUTPUT = 0" reads as the output *bit*
        # being low, when it actually means the digit was recognised.
        verdict = (f'OUTPUT = 1  —  digit "{trace.target}"' if trace.fired
                   else f'OUTPUT = 0  —  not a "{trace.target}"')
        output_at = threshold_at + timing.operate_ms * unit_jitter(202, timing.spread_pct)
        events.append(RelayEvent(
            time_ms=at(output_at), stage=5, kind="output",
            sound=SOUND_CLICK if trace.fired else None,
            detail=f"{verdict}   sigmoid = {trace.probability:.4f}",
            payload={"fired": trace.fired, "probability": trace.probability},
        ))
        total_real = output_at + timing.bounce_ms
        events.append(RelayEvent(
            at(total_real), 5, "settle",
            detail=f"Classification: "
                   f"{'digit' if trace.fired else 'not a'} {trace.target}"))

        events.sort(key=lambda e: (e.time_ms, e.stage))
        return PropagationPlan(events=tuple(events), total_ms=at(total_real),
                               trace=trace, timing=timing, speed=speed,
                               real_ms=total_real)

    # -- plan execution ---------------------------------------------------

    def apply(self, event: RelayEvent) -> None:
        """Mutate the hardware state to reflect *event*.

        Deliberately total and side-effect-only: the visualiser calls this and
        then redraws from component state, so a redraw at any moment shows a
        physically consistent machine.
        """
        self.current_stage = max(self.current_stage, event.stage)

        if event.kind == "input_tap":
            self.input_taps[event.target] = True
        elif event.kind == "input_coil":
            self.input_relays[event.target].energize()
        elif event.kind == "coil":
            self.relays[event.target].energize()
        elif event.kind == "sum_step":
            self.bus.accumulate(event.target, event.payload["running_sum"])
        elif event.kind == "threshold":
            self.verdict.evaluate(event.payload["logit"])
        elif event.kind == "output":
            self.output_lamp.latch(event.payload["fired"],
                                   event.payload["probability"])

    def snapshot(self) -> dict:
        """A plain-data view of the machine (handy for logging / testing)."""
        return {
            "stage": self.current_stage,
            "taps": list(self.input_taps),
            "relays": [
                {"name": r.name, "bit": r.input_bit, "weight": r.weight,
                 "state": r.state.value, "contribution": r.contribution}
                for r in self.relays
            ],
            "bus": {"total": self.bus.total, "settled": self.bus.settled_count},
            "verdict": {"logit": self.verdict.logit,
                        "threshold": self.verdict.threshold,
                        "fired": self.verdict.fired},
            "output": {"lit": self.output_lamp.lit,
                       "probability": self.output_lamp.probability},
        }


@dataclass(frozen=True)
class BoardStats:
    """What the physical board costs and how fast it answers.

    Power is reported for the *energised* relays of the frame on screen, not
    the worst case, because that is the number a visitor is looking at.  The
    peak is given too, since that is what the supply has to survive.
    """

    relays: int
    energised: int
    power_w: float
    peak_power_w: float
    operate_ms: float
    bounce_ms: float
    real_ms: float
    shown_ms: float
    timing_label: str

    def rows(self) -> list[tuple[str, str]]:
        """Label/value pairs, ready to draw in a stats panel."""
        # Eight short cells rather than seven long ones: the stats strip is
        # 133 px per column, so a value like "3.24 W (peak 3.60 W)" would run
        # straight through its neighbour. Peak power gets its own cell.
        return [
            ("Relays", f"{self.relays}"),
            ("Energised", f"{self.energised}/{self.relays}"),
            ("Coil power", f"{self.power_w:.2f} W"),
            ("Peak", f"{self.peak_power_w:.2f} W"),
            ("Operate", f"{self.operate_ms:.1f} ms"),
            ("Bounce", f"{self.bounce_ms:.1f} ms"),
            ("Classify", f"{self.real_ms:.1f} ms"),
            ("Shown in", f"{self.shown_ms / 1000:.2f} s"),
        ]


def board_stats(network: "RelayNetwork", timing: RelayTiming,
                real_ms: float, shown_ms: float) -> BoardStats:
    """Measure the board as it currently stands."""
    energised = sum(1 for r in network.all_relays if r.energized)
    energised += int(network.output_lamp.lit)
    return BoardStats(
        relays=network.relay_count,
        energised=energised,
        power_w=energised * timing.coil_mw / 1000.0,
        peak_power_w=network.relay_count * timing.coil_mw / 1000.0,
        operate_ms=timing.operate_ms,
        bounce_ms=timing.bounce_ms,
        real_ms=real_ms,
        shown_ms=shown_ms,
        timing_label=timing.label,
    )


# --------------------------------------------------------------------------
# Synthetic relay sounds
# --------------------------------------------------------------------------


class RelaySoundEngine:
    """Generates and plays short synthetic relay clicks.

    No audio library is required.  A relay click is physically an impulse - the
    armature slamming into the pole piece - so it synthesises convincingly as
    filtered noise plus a couple of damped resonances:

    ``click(t) = e^(-t/tau) * (noise * a + sum_k sin(2*pi*f_k*t) * b_k)``

    followed by a quieter *contact bounce* a few milliseconds later.

    Three cues are produced:

    ===========  =========================================================
    ``click``     a relay pulling in
    ``tick``      a quiet latch / clock tick
    ``release``   the softer sound of relays dropping out on Clear
    ===========  =========================================================

    Playback uses :mod:`winsound` on Windows and ``afplay``/``aplay``
    elsewhere; if neither exists the engine silently becomes a no-op so the
    animation still runs.
    """

    SAMPLE_RATE = 44_100

    def __init__(self, directory: Path | str | None = None, *,
                 enabled: bool = True) -> None:
        self.enabled = enabled
        self.directory = Path(directory) if directory else Path(__file__).resolve().parent.parent / "sounds"
        self.files: dict[str, Path] = {}
        self._player: Callable[[Path], None] | None = None
        self._failed = False
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            self._synthesise_all()
            self._player = self._select_player()
        except Exception:
            # Audio is a nicety; never let it break the demo.
            self._failed = True

    # -- synthesis --------------------------------------------------------

    def _synthesise_all(self) -> None:
        """Render the three WAV cues to disk (once per launch)."""
        specs = {
            SOUND_CLICK: dict(duration=0.045, tau=0.0065, freqs=(2450.0, 3900.0),
                              noise=0.55, amplitude=0.42, bounce=0.011,
                              bounce_gain=0.30),
            SOUND_TICK: dict(duration=0.022, tau=0.0032, freqs=(5200.0,),
                             noise=0.72, amplitude=0.16, bounce=0.0,
                             bounce_gain=0.0),
            SOUND_RELEASE: dict(duration=0.055, tau=0.0090, freqs=(1300.0, 2100.0),
                                noise=0.60, amplitude=0.26, bounce=0.014,
                                bounce_gain=0.22),
        }
        for name, spec in specs.items():
            path = self.directory / f"relay_{name}.wav"
            if not path.exists():
                self._write_wav(path, self._render_click(**spec))
            self.files[name] = path

    def _render_click(self, *, duration: float, tau: float,
                      freqs: Iterable[float], noise: float, amplitude: float,
                      bounce: float, bounce_gain: float) -> np.ndarray:
        """Build one click waveform as float32 in [-1, 1]."""
        rng = np.random.default_rng(1234)
        n = int(duration * self.SAMPLE_RATE)
        t = np.arange(n, dtype=np.float64) / self.SAMPLE_RATE

        envelope = np.exp(-t / tau)
        body = rng.normal(0.0, 1.0, n) * noise
        for k, f in enumerate(freqs):
            body += np.sin(2.0 * math.pi * f * t) * (1.0 / (k + 1))
        wave_data = envelope * body

        # Contact bounce: the armature rattles once before settling.
        if bounce > 0.0 and bounce_gain > 0.0:
            offset = int(bounce * self.SAMPLE_RATE)
            if 0 < offset < n:
                echo = np.zeros(n)
                echo[offset:] = wave_data[: n - offset] * bounce_gain
                wave_data = wave_data + echo

        # A 1 ms fade-in removes the DC step that would otherwise pop.
        attack = max(int(0.001 * self.SAMPLE_RATE), 1)
        wave_data[:attack] *= np.linspace(0.0, 1.0, attack)

        peak = float(np.max(np.abs(wave_data))) or 1.0
        return (wave_data / peak * amplitude).astype(np.float32)

    def _write_wav(self, path: Path, samples: np.ndarray) -> None:
        """Write float samples as a 16-bit mono PCM WAV file."""
        pcm = np.clip(samples, -1.0, 1.0)
        pcm = (pcm * 32767.0).astype("<i2")
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(self.SAMPLE_RATE)
            handle.writeframes(pcm.tobytes())

    # -- playback ---------------------------------------------------------

    def _select_player(self) -> Callable[[Path], None] | None:
        """Pick a non-blocking playback backend for this platform."""
        if sys.platform.startswith("win"):
            import winsound  # stdlib on Windows

            def play_windows(path: Path) -> None:
                winsound.PlaySound(
                    str(path),
                    winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
                )

            return play_windows

        command = "afplay" if sys.platform == "darwin" else "aplay"

        def play_posix(path: Path) -> None:
            subprocess.Popen(
                [command, str(path)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )

        return play_posix

    def play(self, cue: str | None) -> None:
        """Play a cue by name; unknown cues, disabled audio and errors no-op."""
        if not cue or not self.enabled or self._failed or self._player is None:
            return
        path = self.files.get(cue)
        if path is None or not path.exists():
            return
        try:
            self._player(path)
        except Exception:
            self._failed = True    # stop trying after the first hard failure

    def set_enabled(self, enabled: bool) -> None:
        """Toggle audio at runtime (wired to the GUI's Sound checkbox)."""
        self.enabled = bool(enabled)


# --------------------------------------------------------------------------
# Console rendering (used by `python main.py --demo`, and handy for tests)
# --------------------------------------------------------------------------


def describe_plan(plan: PropagationPlan) -> str:
    """Render a propagation plan as a readable timeline."""
    lines = [
        f"Propagation plan - {len(plan)} events over {plan.total_ms} ms",
        "  t(ms)  stage  event         detail",
        "  -----  -----  ------------  " + "-" * 44,
    ]
    for event in plan:
        lines.append(
            f"  {event.time_ms:5d}  {event.stage:5d}  {event.kind:<12}  {event.detail}"
        )
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Building it for real: topology and bill of materials
# --------------------------------------------------------------------------


def contact_ladder(bits: Sequence[int]) -> bool:
    """Classify using **contacts only** - no summing node, no comparator.

    The trained neuron turns out to compute a threshold function that a plain
    contact network implements exactly, which matters enormously for a
    physical build: it removes the precision resistors, the dual rail and the
    calibration, and it cannot drift.

    Two rails run through the eight border relays:

    * **A** - "no border pixel missed so far"
    * **B** - "exactly one missed so far"

    Each border relay is a DPDT wired as::

        pole 1:  common = A_in   NO = A_out   NC = B_out
        pole 2:  common = B_in   NO = B_out   (NC unused)

    Energised (pixel = 1) both rails pass straight through.  Released
    (pixel = 0) the A rail spills into B - one miss recorded - and any current
    already on B is dropped, because that would be a second miss.  Current
    reaching either rail at the end therefore means "at most one border pixel
    missing", i.e. at least seven of eight.

    The centre relay's **NC** contact is then put in series, so a lit centre
    breaks the circuit.  The result is ``(border >= 7) and (centre == 0)``,
    which is the neuron's :func:`integer_form` - border +1, centre -2, fire
    at 7 or more - verified over all 512 states by
    ``python src/relay.py --verify-ladder``.
    """
    flat = [int(b) & 1 for b in bits]
    return bool(ladder_rails(flat)[-1]) and not flat[CENTER_INDEX]


def ladder_rails(closed: Sequence[int | bool]) -> list[str]:
    """Which rail is live after each border stage.

    ``"A"`` - no border contact open so far; ``"B"`` - exactly one; ``""`` -
    two or more, so nothing gets through. *closed* is indexed by pixel. A
    relay that has not pulled in yet counts as open, which is exactly what
    the copper sees while the coils are still charging - so the rails go
    live one by one as the weight rank lands.
    """
    rails = []
    on_a, on_b = True, False          # current enters on the A rail
    for index in BORDER_INDICES:
        if not closed[index]:
            on_a, on_b = False, on_a   # A spills into B; old B is dropped
        rails.append("A" if on_a else "B" if on_b else "")
    return rails


def integer_form(weights: Sequence[float], bias: float) -> tuple[list[int], int]:
    """The neuron in the integers the ladder is wired for: (weights, fire_at).

    Dividing by the mean border weight puts every border pixel at +1. The
    centre then rounds to the nearest integer, and the threshold to the
    first integer the sum must reach. For the trained weights that is border
    +1, centre -2, fire at 7 or more: the ladder's own function, since a lit
    centre leaves at most 8 - 2 = 6.

    This is derived from the weights, not typed in - but the ladder's
    topology is not generated from it. If a retrain ever changes the
    function these integers compute, ``python main.py --self-test`` fails on
    the relay netlist.
    """
    unit = sum(float(weights[i]) for i in BORDER_INDICES) / len(BORDER_INDICES)
    ints = [int(round(float(w) / unit)) for w in weights]
    # Fires when the sum strictly exceeds -bias.
    fire_at = math.floor(-float(bias) / unit) + 1
    return ints, fire_at


@dataclass(frozen=True)
class BomLine:
    """One line of the bill of materials."""

    quantity: int
    part: str
    detail: str


#: Contact-network build: deterministic, no calibration, no analogue stage.
LADDER_BOM: tuple[BomLine, ...] = (
    BomLine(9, "DPDT signal relay, 5 V",
            "INPUT RANK: one per pixel; the host drives these, and their NO "
            "contacts energise the weight coils below. Omron G6S-2 DC5 - "
            "the G6S has no single-pole version, so pole 2 idles"),
    BomLine(8, "DPDT signal relay, 5 V",
            "border pixels P0-P3,P5-P8; both poles used (G6S-2 DC5)"),
    BomLine(1, "DPDT signal relay, 5 V",
            "centre pixel P4; only its pole-1 NC contact is used"),
    BomLine(1, "DPDT signal relay, 5 V",
            "output latch / lamp driver; pole 2 spare for a readback"),
    BomLine(2, "74HCT595 shift register",
            "serial drive only; 3 host pins -> 16 channels. HCT because the "
            "ESP32's 3.3 V high is below a 5 V HC input's threshold"),
    BomLine(2, "TBD62083APG DMOS sink array",
            "coil drivers for the input rank; pin for pin with a ULN2803A "
            "but 3.25 ohm max instead of 0.9 V; clamps only the coils they "
            "sink"),
    BomLine(10, "1N4148 diode",
            "flyback clamps for the ten coils a contact switches"),
    BomLine(1, "5 V supply, 2 A",
            "19 coils x 28 mA = 534 mA worst case, + the display's ~250 mA"),
    BomLine(1, "Indicator LED + 330 R",
            'lit = the frame reads as the digit "0"'),
    BomLine(4, "100 nF ceramic + 1x 470 uF",
            "decoupling; the bulk cap absorbs coil inrush"),
    BomLine(1, "Perfboard / PCB + sockets",
            "19 relay footprints, 2 DIP-18, 2 DIP-16"),
)

#: Literal analogue build: one resistor per weight summed on a current node.
ANALOGUE_BOM: tuple[BomLine, ...] = (
    BomLine(9, "SPDT signal relay, 5 V",
            "one per weight; the contact switches its resistor onto the bus"),
    BomLine(8, "10 k 0.1 % resistor",
            "border weights - all eight are equal to within 0.76 %"),
    BomLine(1, "4.42 k 0.1 % resistor",
            "centre weight, returned to -V: 2.24x the border conductance"),
    BomLine(1, "10 k 10-turn trimpot",
            "threshold; sets the bias current, needs calibration"),
    BomLine(1, "Sensitive comparator relay",
            "reed or polarised relay - see the warning below"),
    BomLine(1, "SPDT relay, 5 V", "output latch"),
    BomLine(1, "Dual rail supply, +/-5 V 2 A", "the centre weight subtracts"),
)


#: Optional master clock, the way relay computers actually did it.
CLOCK_BOM: tuple[BomLine, ...] = (
    BomLine(1, "NE555 timer", "astable; free-runs whether or not it is computing"),
    BomLine(1, "74HC161 4-bit counter",
            "counts the beats; reloads after the 13th"),
    BomLine(1, "74HC154 4-to-16 decoder",
            "one output per beat. A CD4017 decodes only ten, and a "
            "classification takes thirteen"),
    BomLine(1, "10 k resistor (R1)", "555 astable, with R2 set by frequency"),
    BomLine(1, "10 uF capacitor", "555 timing cap; see the table below for R2"),
    BomLine(1, "Tick relay (SPDT)",
            "clacks on every beat with its contacts unused - the heartbeat"),
    BomLine(1, "Enable relay (SPDT)",
            "holds the output off until all nine inputs are set; needed "
            "because the ladder is combinational"),
)


def bill_of_materials(weights: Sequence[float] | None = None,
                      bias: float | None = None) -> str:
    """Print both build options, with the numbers that drive the choice."""
    lines = ["RELAY BILL OF MATERIALS", "=" * 68, ""]

    if weights is not None and bias is not None:
        border = [float(weights[i]) for i in BORDER_INDICES]
        mean_border = sum(border) / len(border)
        centre = float(weights[CENTER_INDEX])
        threshold = -float(bias)
        spread = (max(border) / min(border) - 1.0) * 100.0
        margin = (7 * mean_border - 6 * mean_border) / (6.5 * mean_border) * 100.0
        lines += [
            "What the trained neuron actually asks for",
            "-" * 68,
            f"  border weights   {mean_border:+.4f} mean, spread {spread:.2f} %"
            "  -> all eight are the same part",
            f"  centre weight    {centre:+.4f}"
            f"  -> {abs(centre) / mean_border:.2f}x a border weight, inverted",
            f"  threshold        {threshold:+.4f}, between 6w = {6 * mean_border:.2f}"
            f" and 7w = {7 * mean_border:.2f}",
            "  decision rule    (border >= 7) AND (centre == 0)",
            f"  analogue margin  {margin:.1f} % between fire and hold",
            "",
        ]

    for title, bom, note in (
        ("OPTION 1 - CONTACT LADDER  (recommended)", LADDER_BOM,
         "No summing node, no precision resistors, no calibration, and it\n"
         "cannot drift. Verified identical to the neuron on all 512 states."),
        ("OPTION 2 - ANALOGUE SUMMING  (literal translation)", ANALOGUE_BOM,
         "Faithful to the maths, but the comparator must resolve a ~15 %\n"
         "current difference, which is inside the pull-in tolerance and\n"
         "hysteresis of an ordinary relay. Expect to calibrate, and expect\n"
         "drift with coil temperature."),
    ):
        total = sum(line.quantity for line in bom
                    if "relay" in line.part.lower())
        lines += [title, "-" * 68]
        for line in bom:
            lines.append(f"  {line.quantity:>2} x  {line.part:<30} {line.detail}")
        lines.append(f"       relays in total: {total}")
        lines.append("")
        lines += [f"  {part}" for part in note.splitlines()]
        lines.append("")

    # -- the optional master clock ---------------------------------------
    lines += ["OPTIONAL - 555 MASTER CLOCK", "-" * 68]
    for line in CLOCK_BOM:
        lines.append(f"  {line.quantity:>2} x  {line.part:<30} {line.detail}")
    lines += [
        "",
        "  555 astable with C = 10 uF, R1 = 10 k:",
        "",
        f"    {'clock':>6}  {'R2':>9}  {'duty':>6}  {'per classification':>19}",
        "    " + "-" * 46,
    ]
    for hz in CLOCK_CHOICES:
        r2_k, duty = five_five_five(hz)
        lines.append(f"    {hz:>4.0f} Hz  {r2_k:>7.1f} k  {duty:>5.0f}%"
                     f"  {CLOCK_TICKS / hz:>16.1f} s")
    lines += [
        "",
        "  The duty cycle does not matter: the counter advances on the rising",
        "  edge only. (A 1N4148 across R2 would not give 50 % anyway: it",
        "  changes the frequency too - the 4 Hz values become about 5.3 Hz.)",
        "",
        "  The clock only sequences - it cannot make a coil switch faster or",
        "  slower. Its period must clear operate + bounce, which at 4 Hz is",
        "  250 ms against 5 ms: a margin of 50x, so no race is possible.",
        "",
        "  Worth knowing before you commit: a tick relay running continuously",
        "  at 4 Hz reaches a signal relay's ~10^7 mechanical life in about",
        f"  {10_000_000 / (4 * 86_400):.0f} days of non-stop operation. Fine for a demo,",
        "  not for a permanent installation - gate it with the classify button,",
        "  or use a solenoid or buzzer for the heartbeat instead.",
        "",
    ]

    lines += [
        "Notes",
        "-" * 68,
        "  * DPDT is required for the ladder. The common blue SRD-05VDC-SL-C",
        "    is SPDT, so it would take two per stage (16 relays) - a 2 Form C",
        "    signal relay is cheaper and quieter.",
        "  * The input rank costs relays, not host pins. The host drives nine",
        "    coils either way - with the rank they are the latches rather than",
        "    the weights - so the drive requirement is nine channels whether",
        "    or not you build it.",
        "  * Nine is more than the CYD (ESP32-2432S028R) breaks out, so on",
        "    that board the shift registers are not optional. An ESP32-S3 has",
        "    the pins to drive the sink drivers directly: circuit_export.py",
        "    --drive direct generates that variant.",
        "  * The input rank computes nothing - the ladder answers identically",
        "    without it, and --no-input-rank generates that build. What it",
        "    buys is a visible, audible input-latch stage: the frame lands",
        "    with nine clacks before the weight rank moves.",
        "  * Coil current is the whole power budget: 28 mA per G6S-2,",
        "    but ~71 mA for a power relay like the SRD-05VDC - size the supply",
        "    after you choose the part.",
        "  * The sink drivers clamp only the coils they sink. Every coil a",
        "    relay contact switches - the weight rank and the output relay -",
        "    needs its own flyback diode, or it arcs across that contact on",
        "    every release.",
        "  * Not a ULN2803A: its 0.9 V saturation leaves the input rank 9 %",
        "    above must-operate at 5 V, and a warm coil on a 4.75 V supply",
        "    never pulls in. The TBD62083APG keeps 11 % in that corner:",
        "    python src/circuit_export.py --simulate --vcc 4.75 --coil-rise 30",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    import argparse

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    from model import NeuronInference, all_patterns, is_zero_pattern

    parser = argparse.ArgumentParser(description="Relay hardware model")
    parser.add_argument("--bom", action="store_true",
                        help="print the bill of materials for a physical build")
    parser.add_argument("--verify-ladder", action="store_true",
                        help="check the contact ladder against all 512 states")
    args = parser.parse_args()

    inference, _ = NeuronInference.load_or_train(verbose=False)

    if args.verify_ladder:
        wrong = [row for row in all_patterns().astype(int)
                 if contact_ladder(row) != bool(inference.trace(row).fired)]
        truth = [row for row in all_patterns().astype(int)
                 if contact_ladder(row) != is_zero_pattern(row)]
        print(f"contact ladder vs trained neuron : {512 - len(wrong)}/512 agree")
        print(f"contact ladder vs ground truth   : {512 - len(truth)}/512 agree")
        raise SystemExit(0 if not wrong and not truth else 1)

    if args.bom:
        print(bill_of_materials(inference.weights, inference.bias))
        raise SystemExit(0)

    # Default: build a network from the trained model and script a run.
    network = RelayNetwork(inference.weights, inference.bias)
    forward = inference.trace([1, 1, 1, 1, 0, 1, 1, 1, 1])
    network.load_inputs(forward.inputs)
    print(describe_plan(network.build_plan(forward)))
