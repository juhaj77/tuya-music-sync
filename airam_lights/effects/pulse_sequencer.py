"""Pulse sequencer: places true-white flashes and dark "breaths" on musical
positions, the way a lighting operator or drummer would, instead of rolling
a probability on every detected beat.

It reads the shared beat clock's position (beats counted from a bar start,
see BeatClock.position()) and works on a 16th-note grid, so pulses can land
between beats - on the "and", on syncopations - not only on the beats
themselves. On top of that grid:

- Patterns: which 16ths of the bar get a white flash (downbeats, every beat,
  off-beats, a 3-3-2 syncopation, a gallop, straight 16ths) and which get a
  dark pulse (a breath right before the downbeat, before the phrase, before
  the backbeats).
- Thinning: the white flashes can be thinned out the way a drummer
  would - the light 16ths first, the downbeat last (white_accent_focus),
  sparser at the start of a phrase and filling in toward its end
  (white_build), and with the choice of steps repeated bar after bar like
  a groove instead of rolled anew every time (white_repeat).
- Group walk: every white flash goes to the next lamp group (forward,
  ping-pong or random), so the white "dances" around the room; with
  `double_chance` a group sometimes gets a second flash an 8th later. It
  walks Group Switch's groups or the Chase order - or the two by turns, a
  phrase each (walk_positions "alternate"), so each phrase moves anew.
- Phrases: bars are grouped into phrases of `phrase_bars` (4 or 8 - how
  most pop/dance music is built). The last half bar of a phrase is a fill
  (flashes get denser), followed by a dark breath and a big all-groups
  flash on the phrase's first beat: tension, then release.
- Dynamics: the music's loudness relative to the last ~30 s (a percentile,
  so it works at any volume) picks the "auto" patterns - sparse in quiet
  parts, busy in the loud ones - and a sudden jump from quiet to loud (a
  drop) re-aligns the phrase to start right there, with the big flash.
- Strobe (optional): now and then the end of a bar - half a beat up to the
  whole bar - becomes a burst of fast cool-white flashes on every lamp at
  once: a roll into the next phrase or bar. Rare by default: only on the
  chosen bars, only when the music is loud enough, with a chance roll and a
  minimum number of bars between two of them - all adjustable up to twice
  per bar. The flash rate is a subdivision of the beat (see strobe_plan),
  so the roll sits on the grid at any tempo.
- Flash strobe (optional): now and then one of the group walk's white
  flashes becomes a short strobe on just that group - on a beat, up to the
  bar line at most, its flashes following the white flash's own attack,
  hold and release - so a strobe shows up along the way as the white walks
  round the room.
- Color sweep (optional): now and then a colour of its own runs once round
  the lamps in Chase order, fast - over a beat, say - ending on a bar line
  (or starting on any beat), never while the strobe runs.
- Dark sweep (optional): the same, placed by its own settings, with a dark
  spot instead of a colour - each lamp dips toward black in turn. Never at
  the same time as a color sweep.
- Dark only (tick(dark_only=True), for Beat Sync White, which is all white
  already): just the dark pulses and the dark sweeps - no white flashes,
  strobes or color sweeps, so nothing white keeps a dark pulse off its step
  either.

Pure logic: returns events, never touches lamps. The engine turns events
into lamp commands (see VisualizationEngine._apply_sequencer_event).
"""
from __future__ import annotations

import collections
import math
import random
from dataclasses import dataclass
from typing import Deque, Dict, List, Mapping, Optional, Set, Tuple, Union

from ..config.schema import PulseSequencerConfig

STEPS_PER_BEAT = 4  # 16th notes

# White patterns as sets of 16th positions within one beat (sub) or within
# the bar (bar steps) - resolved per bar length in _white_steps().
WHITE_PATTERNS = ("off", "auto", "downbeats", "beats", "offbeats", "syncopated", "gallop", "sixteenths")
DARK_PATTERNS = ("off", "auto", "before_downbeat", "before_phrase", "before_backbeats", "stutter")
GROUP_WALKS = ("forward", "backward", "pingpong", "random", "all")
# What the white walk steps through (PulseSequencerConfig.walk_positions):
# Group Switch's groups; the Chase order, position by position; or the two
# by turns, a phrase each - "alternate" (see PulseSequencer.walk_now).
WALK_LAYOUTS = ("groups", "chase_order")
WALK_POSITIONS = WALK_LAYOUTS + ("alternate",)
# Where a strobe may end: on the bar line into a new phrase; also into the
# phrase's second half; on any bar line; also at the middle of each bar.
STROBE_PLACEMENTS = ("phrase", "half_phrase", "bars", "half_bars")
# How a colour strobe's colours follow one another: a new one every flash,
# by the golden ratio round the palette; or in order round it, in time with
# the beat (PulseSequencerConfig.strobe_color_beats / _glide / _start).
STROBE_COLOR_FLOWS = ("jump", "beat")
# What gives the strobe's flashes their accents (PulseSequencerConfig.
# strobe_accents): nothing (every flash alike); the metre - the beats over
# the 16ths between them, the bar's first beat strongest; the groove - where
# the music itself has been hitting in the last bars (dsp/groove.py).
STROBE_ACCENTS = ("off", "meter", "groove")
# Where a "beat" colour flow starts each burst: where the last one left
# off; or from the palette's first colour every time.
STROBE_COLOR_STARTS = ("continue", "first")
# Which white flashes may become a flash strobe: the one on the bar's last
# beat (a roll into the next bar); a flash on any beat but the downbeat.
FLASH_STROBE_PLACEMENTS = ("bar_end", "beats")
# Where a color sweep may happen: ending on the bar line into a new phrase;
# ending on any bar line; starting on any beat.
COLOR_SWEEP_PLACEMENTS = ("phrase", "bars", "beats")
COLOR_SWEEP_DIRECTIONS = ("forward", "backward")
# The sweep's colour: its own hue (color_sweep_hue_deg), or "dynamic" - one
# of SWEEP_PALETTE picked per sweep (see dynamic_sweep_hue).
COLOR_SWEEP_COLORS = ("custom", "dynamic")
# The brightest colours the bulbs make: the primaries and secondaries.
SWEEP_PALETTE = (0.0, 60.0, 120.0, 180.0, 240.0, 300.0)  # red, yellow, green, cyan, blue, magenta
# Loudness levels, quietest first (see LoudnessTracker.level).
LEVELS = ("calm", "groove", "high", "peak")
# Flashes per beat a strobe may use: 8ths, 8th triplets, 16ths, 16th
# triplets, 32nds - the fastest that fits under the ceiling is picked.
STROBE_SUBDIVISIONS = (2, 3, 4, 6, 8)

# "auto" picks by how loud the music is right now compared to the last ~30 s.
_AUTO_WHITE = {"calm": "downbeats", "groove": "beats", "high": "syncopated", "peak": "gallop"}
_AUTO_DARK = {
    "calm": ("before_phrase", "before_downbeat"),
    "groove": ("before_downbeat", "before_backbeats"),
    "high": ("before_downbeat", "before_backbeats", "stutter"),
    "peak": ("before_downbeat", "before_backbeats", "stutter"),
}

_INTENSITY_WINDOW_S = 30.0
_SHORT_TIME_CONSTANT_S = 0.6


@dataclass
class PulseEvent:
    kind: str  # "white" | "dark" | "strobe" | "sweep" | "dark_sweep"
    group: Optional[int] = None  # index into the lamp groups; None = every lamp
    # White/dark: multiplier on the configured pulse duration. Strobe and
    # sweeps: the length in beats (a sweep starts on its own `step`).
    length: float = 1.0
    reason: str = ""  # for diagnostics/tests: "pattern", "double", "fill", "phrase", "drop", ...
    # Where in the music it happens (e.g. for the warm/cool choice of a white flash).
    step: int = 0  # 16th on the clock's grid (BeatClock.position() * STEPS_PER_BEAT)
    # Beats from `step` until it actually starts. A strobe is announced one
    # 16th early, so every lamp gets the whole burst in advance and they all
    # start it at the same instant, on the grid.
    lead: float = 0.0
    bar_step: int = 0  # 16th within the bar, 0 = the downbeat
    steps_per_bar: int = 16
    phrase_bar: int = 0  # bar within the phrase, 0 = the phrase's first bar
    phrase_bars: int = 1
    # Shape of a white flash relative to the white pulse settings (see
    # PulseSequencerConfig.pulse_dynamics): brightness, attack, hold (the
    # pulse's duration) and release multipliers.
    brightness: float = 1.0
    attack: float = 1.0
    hold: float = 1.0
    release: float = 1.0
    # White: the release curve white_pulse_release_curve "dynamic" uses (see
    # release_curve_for) - one of RELEASE_CURVES.
    release_curve: str = "linear"
    # White: above 0, play this flash as a strobe on its group instead (see
    # PulseSequencerConfig.flash_strobe_enabled), for as long as the flash
    # itself would last - but at most this many beats (up to the bar line).
    strobe_beats: float = 0.0
    # White: what `group` indexes - one of WALK_LAYOUTS (with walk_positions
    # "alternate" it changes from phrase to phrase).
    walk: str = "groups"


def sweep_width_spots(config: PulseSequencerConfig, prefix: str, positions: int) -> int:
    """How many neighbouring positions a color / dark sweep (`prefix`
    "color_sweep" / "dark_sweep") lights at once on a loop of `positions`:
    its width in spots, or with `prefix`_scale_with_lamps that share of the
    loop, rounded - at least one."""
    width = float(getattr(config, f"{prefix}_width"))
    if getattr(config, f"{prefix}_scale_with_lamps"):
        width *= max(1, positions)
    return max(1, int(math.floor(width + 0.5)))


def metric_weight(bar_step: int, steps_per_bar: int) -> float:
    """How heavy a position in the bar is, 1.0 (the downbeat) .. 0.0 (a
    16th between beats): the downbeat, then the bar's middle beat (beat 3 in
    4/4), the other beats, the 8th-note "ands", the 16ths - the metric
    hierarchy a drummer accents by."""
    beats_per_bar = max(1, steps_per_bar // STEPS_PER_BEAT)
    if bar_step == 0:
        return 1.0
    beat, sub = divmod(bar_step, STEPS_PER_BEAT)
    if sub == 0:
        return 0.65 if beats_per_bar % 2 == 0 and beat == beats_per_bar // 2 else 0.35
    if sub == STEPS_PER_BEAT // 2:
        return 0.15
    return 0.0


def _blend(amount: float, value: float) -> float:
    """1.0 (no variation) .. `value` (full variation)."""
    return 1.0 + (value - 1.0) * amount


def flash_shape(reason: str, bar_step: int, steps_per_bar: int, intensity: float, amount: float) -> tuple:
    """(brightness, attack, hold, release) multipliers for a white flash:
    - the weight of its position in the bar: the downbeat long and bright, a
      16th between beats short, crisp and a little dimmer;
    - the loudness (0..1 percentile): quiet parts dimmer and softer (slower
      attack), loud parts full and sharp;
    - fills: short and snappy, getting brighter toward the phrase start;
    - the phrase start: full brightness, held longer, slow fade out."""
    amount = max(0.0, min(1.0, amount))
    if amount == 0.0:
        return 1.0, 1.0, 1.0, 1.0
    loud = max(0.0, min(1.0, intensity))
    attack = _blend(amount, 1.6 - 1.2 * loud)  # quiet 1.6x softer .. loud 0.4x sharper
    if reason == "phrase":
        return 1.0, attack, _blend(amount, 1.6), _blend(amount, 3.0)
    if reason == "fill":
        progress = bar_step / max(1, steps_per_bar - 1)  # the fill sits in the bar's second half
        return _blend(amount, 0.6 + 0.4 * progress), _blend(amount, 0.5), _blend(amount, 0.5), _blend(amount, 0.5)
    weight = metric_weight(bar_step, steps_per_bar)
    brightness = _blend(amount, (0.55 + 0.45 * weight) * (0.7 + 0.3 * loud))
    length = _blend(amount, 0.5 + 1.5 * weight)  # 16th 0.5x .. downbeat 2x
    return brightness, attack, length, length


def white_chance(
    density: float, weight: float, focus: float, build: float, phrase_bar: int, phrase_bars: int
) -> float:
    """Chance a white pattern step at metric `weight` (see metric_weight)
    actually flashes. `focus` 0..1 thins from the light end of the metric
    hierarchy: at 1 a step keeps only its weight's share of `density`, so the
    16ths drop out first and the downbeat stays. `build` 0..1 adds focus at
    the start of a phrase, fading out bar by bar toward its last bar - the
    phrase starts sparse and fills in, building up to the fill."""
    focus = max(0.0, min(1.0, focus))
    build = max(0.0, min(1.0, build))
    if build > 0.0 and phrase_bars > 1:
        remaining = 1.0 - phrase_bar / (phrase_bars - 1)
        focus += build * (1.0 - focus) * remaining
    return density * (1.0 - focus * (1.0 - weight))


def release_level(progress: float, curve: str) -> float:
    """How bright (1..0) a white flash still is `progress` (0..1) of the way
    through its release. linear: a straight fade. ease_in: starts slowly -
    the flash lingers near full, then drops away at the end. ease_out:
    drops fast, then fades out on a long soft tail (like a struck drum or
    cymbal). ease_in_out: an S-curve - lingers, falls, then a soft landing.
    Anything else counts as linear."""
    x = max(0.0, min(1.0, progress))
    if curve == "ease_in":
        return 1.0 - x * x
    if curve == "ease_out":
        return (1.0 - x) * (1.0 - x)
    if curve == "ease_in_out":
        return 1.0 - x * x * (3.0 - 2.0 * x)
    return 1.0 - x


def pulse_envelope(t: float, attack: float, hold: float, release: float, curve: str) -> float:
    """How bright (0..1) a white flash is `t` seconds in: up over
    `attack`, full for `hold`, then down over `release` along `curve` (see
    release_level). Never quite dark during the attack, so a flash that
    has started always shows."""
    if attack > 0.0 and t < attack:
        return max(0.05, t / attack)
    if t < attack + hold:
        return 1.0
    if release > 0.0:
        return max(0.0, release_level((t - attack - hold) / release, curve))
    return 0.0


def _release_area(progress: float, curve: str) -> float:
    """The integral of release_level from 0 to `progress` (0..1): how much
    light the release has given so far, as a share of a full-brightness
    release. Over the whole release (progress 1): linear and ease_in_out
    1/2, ease_in 2/3, ease_out 1/3."""
    x = max(0.0, min(1.0, progress))
    if curve == "ease_in":
        return x - x ** 3 / 3.0
    if curve == "ease_out":
        return (1.0 - (1.0 - x) ** 3) / 3.0
    if curve == "ease_in_out":
        return x - x ** 3 + x ** 4 / 2.0
    return x - x * x / 2.0


def light_share(t: float, attack: float, hold: float, release: float, curve: str) -> float:
    """How much of a white flash's light (the area under pulse_envelope)
    has been given `t` seconds in, 0..1 - so 0.5 is the moment half its
    light is out. The attack ramp gives attack/2, the hold its length, the
    release release * its curve's area (see _release_area): all exact, no
    sampling. A hybrid flash's temperature follows this, so the change
    happens while the flash is bright enough to see it."""
    total = attack / 2.0 + hold + release * _release_area(1.0, curve)
    if total <= 0.0:
        return 1.0 if t > 0.0 else 0.0
    if t <= 0.0:
        return 0.0
    if attack > 0.0 and t < attack:
        area = t * t / (2.0 * attack)
    elif t < attack + hold:
        area = attack / 2.0 + (t - attack)
    elif release > 0.0:
        area = attack / 2.0 + hold + release * _release_area((t - attack - hold) / release, curve)
    else:
        area = total
    return max(0.0, min(1.0, area / total))


def release_curve_for(reason: str, bar_step: int, steps_per_bar: int, intensity: float) -> str:
    """The release curve that suits a sequencer flash (white_pulse_release_curve
    "dynamic"), the way an instrument's sound decays:
    - the phrase-start flash: ease_in_out - the long, graceful release of the
      tension the phrase built up;
    - fill flashes and doubles: ease_out - percussive, a snare roll's hits;
    - quiet parts (loudness below 0.3): ease_in_out - soft breaths;
    - the heavy beats (the downbeat, the bar's middle beat): ease_in - the
      light hangs on like a held bass note, then clears for the next beat;
    - everything lighter (beats, "ands", 16ths): ease_out - a hi-hat's or
      a kick's quick decay."""
    if reason == "phrase":
        return "ease_in_out"
    if reason in ("fill", "double"):
        return "ease_out"
    if intensity < 0.3:
        return "ease_in_out"
    if metric_weight(bar_step, steps_per_bar) >= 0.65:
        return "ease_in"
    return "ease_out"


def _hue_distance(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def dynamic_sweep_hue(current_hue: Optional[float], last_hue: Optional[float], rng: random.Random) -> float:
    """A color sweep's colour with color_sweep_color "dynamic": one of the
    two SWEEP_PALETTE colours farthest from the colour the lamps show now
    (`current_hue`), so the sweep stands out from the show - never the same
    as the previous sweep's (`last_hue`), so they vary."""
    choices = [h for h in SWEEP_PALETTE if last_hue is None or _hue_distance(h, last_hue) > 1.0]
    if current_hue is not None:
        choices.sort(key=lambda h: -_hue_distance(h, current_hue))
        choices = choices[:2]
    return rng.choice(choices)


def strobe_steps(beats: float, steps_per_bar: int) -> int:
    """A strobe's length on the 16th grid: half a beat at least, the whole bar at most."""
    return max(STEPS_PER_BEAT // 2, min(max(1, steps_per_bar), int(round(beats * STEPS_PER_BEAT))))


def strobe_plan(
    beat_period_s: Optional[float], beats: float, max_hz: float, duty: float = 0.5,
    command_rate_hz: Optional[float] = None,
) -> Optional[tuple]:
    """How a strobe lasting `beats` beats is played at this tempo: (number of
    flashes, seconds from one flash to the next, seconds the white is on in
    each) - or None when no musical rate fits.

    The rate is a subdivision of the beat (STROBE_SUBDIVISIONS) that fills
    the burst with a whole number of flashes: the fastest one not above
    `max_hz`, nor above what the lamp command rate allows - a flash is two
    commands (on, off), and neither the on nor the off part may be shorter
    than one command interval. At 128 BPM with the defaults that's 16ths:
    4 flashes in a beat, 8.5 per second."""
    if not beat_period_s or beat_period_s <= 0.0 or beats <= 0.0:
        return None
    duty = max(0.2, min(0.8, duty))
    ceiling = max_hz
    if command_rate_hz:
        ceiling = min(ceiling, command_rate_hz * min(duty, 1.0 - duty))
    best = None
    for per_beat in STROBE_SUBDIVISIONS:
        flashes = beats * per_beat
        whole = abs(flashes - round(flashes)) < 1e-6 and round(flashes) >= 2
        if whole and per_beat / beat_period_s <= ceiling + 1e-9:
            best = per_beat
    if best is None:
        return None
    period = beat_period_s / best
    return int(round(beats * best)), period, period * duty


def strobe_accent_weights(
    start_pos: float, flashes: int, flash_beats: float, steps_per_bar: int, groove: Optional[List[float]] = None,
) -> List[float]:
    """How strong each flash of a strobe is in the music, 0..1, by where it
    falls in the bar: its metric weight (the downbeat 1, the bar's middle
    beat, the other beats, the "ands", the 16ths 0 - see metric_weight), or
    with `groove` (per 16th of the bar, how hard the music hits there,
    0..1 - see dsp.groove.GrooveMemory) the music's own rhythm. `start_pos`:
    the first flash's place on the clock, in beats from a bar start;
    `flash_beats`: from one flash to the next. A flash between the 16ths
    (triplets, 32nds) counts half as much as the 16th nearest to it."""
    steps_per_bar = max(1, steps_per_bar)
    weights = []
    for i in range(flashes):
        pos = (start_pos + i * flash_beats) * STEPS_PER_BEAT
        step = int(math.floor(pos + 0.5))
        bar_step = step % steps_per_bar
        if groove is not None and len(groove) == steps_per_bar:
            weight = groove[bar_step]
        else:
            weight = metric_weight(bar_step, steps_per_bar)
        weights.append(weight if abs(pos - step) < 0.1 else 0.5 * weight)
    return weights


def accent_strobe(
    weights: List[float], period_s: float, on_s: float, min_gap_s: float, brightness: float, length: float,
) -> tuple:
    """A strobe's accents (PulseSequencerConfig.strobe_accent_brightness /
    _length): per flash (level, seconds on), from its `weights` (see
    strobe_accent_weights).

    `brightness` 0..1: how much dimmer the weak flashes are - a flash keeps
    1 - brightness x (1 - weight) of its brightness, so at 1 the weakest go
    dark and are left out (a rest: only the music's hits flash).

    `length` 0..1: how much the on-time follows the weight - from the
    burst's own on-time `on_s` toward the shortest the lamps take for a
    weak flash (`min_gap_s`, one command interval) and, for the strongest,
    two flash periods: a strong flash holds on into the slot after it,
    which then rests (on the downbeat an 8th-note flash among 16ths). It
    never holds on over a flash at least as strong as itself, and always
    goes off a command interval before the next flash or the burst's end
    (the bar line), so the lamps can take every command."""
    n = len(weights)
    levels = [max(0.0, min(1.0, 1.0 - brightness * (1.0 - w))) for w in weights]
    lengths = [0.0] * n
    short = min_gap_s
    long = 2.0 * period_s - min_gap_s
    i = 0
    while i < n:
        if levels[i] < 0.03:  # too faint to show: a rest
            i += 1
            continue
        want = on_s + length * (short + (long - short) * weights[i] - on_s)
        j = i + 1
        while j < n and want > (j - i) * period_s - min_gap_s:
            if weights[j] >= weights[i] and levels[j] >= 0.03:
                break  # the next flash is as strong: it keeps its own slot
            j += 1
        lengths[i] = max(min_gap_s, min(want, (j - i) * period_s - min_gap_s))
        i = j
    return tuple(levels), tuple(lengths)


def phrase_progress(phrase_bar: int, phrase_bars: int, bar_step: int, steps_per_bar: int) -> float:
    """0 at the start of a phrase .. ~1 at its very end - except the phrase's
    first step itself, which counts as the peak (1.0): the release of the
    tension the phrase built up."""
    if bar_step == 0 and phrase_bar == 0:
        return 1.0
    total = max(1, phrase_bars) * max(1, steps_per_bar)
    return (phrase_bar * steps_per_bar + bar_step) / total


class LoudnessTracker:
    """How loud the music is right now compared to the last ~30 s, as a
    percentile (0 = the quietest it's been, 1 = the loudest) - so it works
    at any playback volume. `level` names the range: calm/groove/high/peak."""

    def __init__(self):
        self._short: Optional[float] = None
        self._history: Deque[tuple] = collections.deque()
        self.intensity = 0.5
        self.level = "groove"

    def update(self, energy: float, now_s: float, dt: float) -> None:
        alpha = 1.0 - math.exp(-max(dt, 0.0) / _SHORT_TIME_CONSTANT_S)
        self._short = energy if self._short is None else self._short + alpha * (energy - self._short)
        self._history.append((now_s, self._short))
        while self._history and self._history[0][0] < now_s - _INTENSITY_WINDOW_S:
            self._history.popleft()
        if len(self._history) >= 10:
            below = sum(1 for _, e in self._history if e < self._short)
            self.intensity = below / len(self._history)
        self.level = _intensity_level(self.intensity)


def _intensity_level(intensity: float) -> str:
    if intensity < 0.3:
        return "calm"
    if intensity < 0.7:
        return "groove"
    if intensity < 0.9:
        return "high"
    return "peak"


class PulseSequencer:
    def __init__(self, config: PulseSequencerConfig, rng: Optional[random.Random] = None):
        self.config = config
        self._rng = rng or random.Random()
        self.reset()

    def reset(self) -> None:
        self._last_step: Optional[int] = None
        self._group_index = -1
        self._group_direction = 1
        self._pending_doubles: Dict[int, int] = {}  # absolute step -> group
        # With white_repeat: this phrase's rolls, kept so every bar repeats them.
        self._rolls: Dict[tuple, float] = {}
        # The 16ths [from, until) a strobe covers - no white flashes there.
        self._strobe_from_step = 0
        self._strobe_until_step = 0
        self._last_strobe_start: Optional[int] = None  # the 16th the previous strobe started on
        self._last_flash_strobe: Optional[int] = None  # the 16th the previous flash strobe started on
        # The 16ths [from, until) a color or dark sweep covers, and where the
        # previous one of each kind ("sweep", "dark_sweep") started.
        self._sweep_from_step = 0
        self._sweep_until_step = 0
        self._last_sweep_starts: Dict[str, int] = {}
        self._phrase_origin_bar = 0
        self._phrase_count = 0  # phrase starts played since the reset (walk_positions "alternate")
        self._loudness = LoudnessTracker()
        self._bar_intensities: List[float] = []  # this bar's intensity samples, for drop detection
        self._dark_only = False  # see tick()
        self.intensity = 0.5
        self.level = "groove"
        self.phrase_bar = 0

    def update_config(self, config: PulseSequencerConfig) -> None:
        self.config = config

    @property
    def white_pattern_now(self) -> str:
        """The white pattern playing now ("auto" resolved by the loudness)."""
        pattern = self.config.white_pattern
        return _AUTO_WHITE[self.level] if pattern == "auto" else pattern

    @property
    def walk_now(self) -> str:
        """What the white walk steps through in this phrase, one of
        WALK_LAYOUTS: walk_positions, or with "alternate" the groups and the
        Chase order by turns, a phrase each - the switch lands on the phrase
        start, so the new phrase brings a new movement."""
        walk = self.config.walk_positions
        if walk == "alternate":
            return WALK_LAYOUTS[self._phrase_count % 2]
        return walk if walk in WALK_LAYOUTS else "groups"

    @property
    def dark_patterns_now(self) -> tuple:
        """The dark patterns playing now ("auto" resolved by the loudness)."""
        pattern = self.config.dark_pattern
        return _AUTO_DARK[self.level] if pattern == "auto" else (pattern,)

    # -- main entry point ---------------------------------------------------------------

    def tick(
        self, position: Optional[float], energy: float, now_s: float, dt: float,
        num_groups: Union[int, Mapping[str, int]], beats_per_bar: int, dark_only: bool = False,
    ) -> List[PulseEvent]:
        """position: BeatClock.position() (None when not locked -> no events).
        energy: broadband loudness level (0..1) for the dynamics. num_groups:
        how many positions the white walk has - one number, or one per walk
        layout ({"groups": .., "chase_order": ..}), which walk_positions
        "alternate" needs since the layout changes with the phrase. dark_only:
        only the dark pulses and dark sweeps (Beat Sync White) - the phrases, fills, drops
        and loudness levels go on as usual, so switching it on or off mid-song
        keeps the place in the music. Returns the events for every 16th step
        crossed since the previous tick."""
        self._dark_only = dark_only
        if dark_only:
            self._pending_doubles.clear()  # a double decided before is a white flash too
        self._track_intensity(energy, now_s, dt)
        if position is None:
            # No bar lines while the clock isn't locked: nothing would ever
            # empty the bar's samples, so don't collect them meanwhile.
            self._last_step = None
            self._bar_intensities = []
            return []
        self._bar_intensities.append(self.intensity)
        step = int(math.floor(position * STEPS_PER_BEAT))
        if self._last_step is None or step < self._last_step or step - self._last_step > STEPS_PER_BEAT:
            # First tick, or the grid jumped (re-lock, bar start re-estimated): resync silently.
            self._last_step = step
            self._pending_doubles.clear()
            self._strobe_from_step = self._strobe_until_step = 0
            self._sweep_from_step = self._sweep_until_step = 0
            return []
        events: List[PulseEvent] = []
        for s in range(self._last_step + 1, step + 1):
            step_events = self._events_for_step(s, num_groups, max(1, beats_per_bar))
            steps_per_bar = max(1, beats_per_bar) * STEPS_PER_BEAT
            for e in step_events:
                e.step = s
                e.bar_step = s % steps_per_bar
                e.steps_per_bar = steps_per_bar
                e.phrase_bar = self.phrase_bar
                e.phrase_bars = max(1, int(self.config.phrase_bars))
            events.extend(step_events)
        self._last_step = step
        return events

    # -- dynamics ------------------------------------------------------------------------------

    def _track_intensity(self, energy: float, now_s: float, dt: float) -> None:
        self._loudness.update(energy, now_s, dt)
        self.intensity = self._loudness.intensity
        self.level = self._loudness.level

    # -- one 16th step -----------------------------------------------------------------------

    def _events_for_step(self, step: int, walk_sizes: Union[int, Mapping[str, int]], bpb: int) -> List[PulseEvent]:
        cfg = self.config
        steps_per_bar = bpb * STEPS_PER_BEAT
        bar = step // steps_per_bar
        bar_step = step % steps_per_bar
        events: List[PulseEvent] = []

        if bar_step == 0:
            self._on_bar_start(bar)
        phrase_bars = max(1, int(cfg.phrase_bars))
        self.phrase_bar = (bar - self._phrase_origin_bar) % phrase_bars
        last_bar_of_phrase = self.phrase_bar == phrase_bars - 1
        phrase_start = self.phrase_bar == 0 and bar_step == 0
        in_fill = cfg.fills and last_bar_of_phrase and phrase_bars > 1 and bar_step >= steps_per_bar // 2
        if phrase_start:
            self._rolls.clear()  # a new phrase, a new variation of the groove
            self._phrase_count += 1
            if cfg.walk_positions == "alternate":
                # The other layout: its walk starts from its beginning, and a
                # double still due was meant for a position of the old one.
                self._group_index = -1
                self._group_direction = 1
                self._pending_doubles.clear()

        # -- strobe (announced one 16th before it starts) ----------------------------
        strobe = None if self._dark_only else self._strobe_for_step(step, steps_per_bar, phrase_bars)
        if strobe is not None:
            events.append(strobe)
        strobing = self._strobe_from_step <= step < self._strobe_until_step
        # The strobe stops at the bar line so the downbeat lands clean: a white
        # flash right there (the phrase start's above all) would read as one
        # more strobe flash that came late, so that step stays without one.
        strobe_just_ended = self._strobe_from_step < self._strobe_until_step == step

        # -- color / dark sweep (on top of the colour, so the pulses keep going) -------------
        # (A dark sweep dims Beat Sync White's white too; a color sweep has no colour to show there.)
        for kind in ("sweep", "dark_sweep"):
            if self._dark_only and kind == "sweep":
                continue
            sweep = self._sweep_for_step(kind, step, bar_step, steps_per_bar, phrase_bars)
            if sweep is not None:
                events.append(sweep)

        # -- white (the strobe has the white LEDs to itself while it runs) -------------
        white_group: Optional[int] = None
        white_reason = ""
        if cfg.white_pattern != "off" and not self._dark_only and not strobing and not strobe_just_ended:
            if phrase_start and cfg.phrase_accent:
                white_reason = "phrase"
            elif in_fill and self._fill_step(bar_step, steps_per_bar):
                white_reason = "fill"
            elif bar_step in self._white_steps(steps_per_bar) and self._roll("white", bar_step) < white_chance(
                cfg.white_density, metric_weight(bar_step, steps_per_bar), cfg.white_accent_focus,
                cfg.white_build, self.phrase_bar, phrase_bars,
            ):
                white_reason = "pattern"
            if not white_reason and step in self._pending_doubles:
                white_group = self._pending_doubles[step]
                white_reason = "double"
        self._pending_doubles.pop(step, None)
        if white_reason:
            flash_strobe = 0
            walk, num_groups = self._walk(walk_sizes)
            if white_reason == "phrase" or cfg.group_walk == "all" or num_groups < 2:
                white_group = None
            elif white_reason != "double":
                white_group = self._next_group(num_groups)
                if white_reason == "pattern":
                    flash_strobe = self._flash_strobe_steps(step, bar_step, steps_per_bar)
                # (No second flash into a flash strobe: the group is still strobing.)
                if white_reason == "pattern" and not flash_strobe and self._roll("double", bar_step) < cfg.double_chance:
                    self._pending_doubles[step + STEPS_PER_BEAT // 2] = white_group
            event = PulseEvent("white", white_group, 1.0, white_reason)
            event.walk = walk
            event.strobe_beats = flash_strobe / STEPS_PER_BEAT
            event.release_curve = release_curve_for(white_reason, bar_step, steps_per_bar, self.intensity)
            if cfg.pulse_dynamics:
                event.brightness, event.attack, event.hold, event.release = flash_shape(
                    white_reason, bar_step, steps_per_bar, self.intensity, cfg.pulse_dynamics_amount
                )
            events.append(event)

        # -- dark (never on the same step as a white flash) --------------------------------
        if cfg.dark_pattern != "off" and not white_reason:
            dark = self._dark_for_step(bar_step, steps_per_bar, last_bar_of_phrase, in_fill)
            if dark is not None and (dark.reason == "phrase" or self._rng.random() < cfg.dark_density):
                events.append(dark)
        return events

    def _roll(self, kind: str, bar_step: int) -> float:
        """A random 0..1 for a decision at this step of the bar - with
        white_repeat the same one in every bar of the phrase."""
        if not self.config.white_repeat:
            return self._rng.random()
        key = (kind, bar_step)
        if key not in self._rolls:
            self._rolls[key] = self._rng.random()
        return self._rolls[key]

    def _on_bar_start(self, bar: int) -> None:
        # A drop: the bar that just ended was clearly quiet, now it's clearly
        # loud -> the phrase (and its big opening flash) starts right here.
        samples = self._bar_intensities
        ended = sum(samples) / len(samples) if samples else None
        if self.config.drop_detection and ended is not None and ended < 0.35 and self.intensity > 0.8:
            self._phrase_origin_bar = bar
        self._bar_intensities = []

    def _strobe_for_step(self, step: int, steps_per_bar: int, phrase_bars: int) -> Optional[PulseEvent]:
        """A strobe starting on the next 16th (it's decided one 16th early)
        and running up to a bar line - or, with placement "half_bars", up to
        the middle of the bar. Every condition has to hold: the spot is one
        the placement allows, the previous strobe is over and far enough
        back, the music is loud enough, and the chance roll comes up.

        A strobe as long as the bar starts on the downbeat, so it's decided
        on the last 16th of the bar before."""
        cfg = self.config
        if not cfg.strobe_enabled:
            return None
        length_steps = strobe_steps(cfg.strobe_beats, steps_per_bar)
        start = step + 1
        end = start + length_steps
        placement = cfg.strobe_placement
        half_bar = steps_per_bar // 2
        if end % steps_per_bar == 0:
            # Ends on a bar line - of which bar of the phrase?
            phrase_bar = (end // steps_per_bar - 1 - self._phrase_origin_bar) % phrase_bars
            if phrase_bar == phrase_bars - 1:
                spot = "phrase"
            elif placement == "half_phrase" and phrase_bars >= 2 and phrase_bar == phrase_bars // 2 - 1:
                spot = "half_phrase"
            elif placement in ("bars", "half_bars"):
                spot = "bar"
            else:
                return None
        elif (
            placement == "half_bars"
            and half_bar % STEPS_PER_BEAT == 0  # the middle of the bar is on a beat (not in 3/4)
            and end % steps_per_bar == half_bar
            and length_steps <= half_bar
        ):
            spot = "half_bar"
        else:
            return None
        if start < self._strobe_until_step:
            return None  # the previous one is still running
        last = self._last_strobe_start
        if last is not None and 0 <= start - last < max(0, int(cfg.strobe_min_gap_bars)) * steps_per_bar:
            return None
        min_level = cfg.strobe_min_level if cfg.strobe_min_level in LEVELS else LEVELS[0]
        if LEVELS.index(self.level) < LEVELS.index(min_level):
            return None
        if self._rng.random() >= cfg.strobe_chance:
            return None
        self._last_strobe_start = start
        self._strobe_from_step = start
        self._strobe_until_step = end
        return PulseEvent(
            "strobe", None, length_steps / STEPS_PER_BEAT, spot, lead=1.0 / STEPS_PER_BEAT
        )

    def _sweep_for_step(
        self, kind: str, step: int, bar_step: int, steps_per_bar: int, phrase_bars: int
    ) -> Optional[PulseEvent]:
        """A color sweep (`kind` "sweep") or dark sweep ("dark_sweep")
        starting on this 16th, by its own settings: with placement "phrase"
        or "bars" one that ends on the bar line (into a new phrase / any
        bar), with "beats" one that starts on a beat and ends by the bar line
        at the latest - the downbeat always lands clean. Every condition has
        to hold: the spot is one the placement allows, no strobe is decided
        for that stretch, no sweep of either kind is running (they share the
        info panel's Sweep lane), the previous one of this kind is far enough
        back, the music is loud enough, and the chance roll comes up. A strobe
        decided later still comes: it takes over (see the engine)."""
        cfg = self.config
        prefix = "color_sweep" if kind == "sweep" else kind
        if not getattr(cfg, f"{prefix}_enabled"):
            return None
        length = max(1, min(steps_per_bar, int(round(getattr(cfg, f"{prefix}_beats") * STEPS_PER_BEAT))))
        end = step + length
        placement = getattr(cfg, f"{prefix}_placement")
        if placement == "beats":
            if bar_step % STEPS_PER_BEAT or bar_step + length > steps_per_bar:
                return None
        elif end % steps_per_bar:
            return None
        elif placement != "bars" and (end // steps_per_bar - self._phrase_origin_bar) % phrase_bars:
            return None  # "phrase": not the bar line into a new phrase
        if step < self._strobe_until_step and self._strobe_from_step < end:
            return None  # the strobe has (or is about to have) the stage
        if step < self._sweep_until_step:
            return None  # a sweep is still running
        last = self._last_sweep_starts.get(kind)
        if last is not None and 0 <= step - last < max(0, int(getattr(cfg, f"{prefix}_min_gap_bars"))) * steps_per_bar:
            return None
        min_level = getattr(cfg, f"{prefix}_min_level")
        min_level = min_level if min_level in LEVELS else LEVELS[0]
        if LEVELS.index(self.level) < LEVELS.index(min_level):
            return None
        if self._rng.random() >= getattr(cfg, f"{prefix}_chance"):
            return None
        self._last_sweep_starts[kind] = step
        self._sweep_from_step = step
        self._sweep_until_step = end
        return PulseEvent(kind, None, length / STEPS_PER_BEAT, placement)

    def _flash_strobe_steps(self, step: int, bar_step: int, steps_per_bar: int) -> int:
        """How many 16ths a flash strobe the walk's white flash on this step
        may last at most (up to the bar line - its real length is the
        flash's own, see the engine) - 0 for a plain flash. Every condition
        has to hold: the flash is on a beat the placement allows (never the
        downbeat), the previous flash strobe is far enough back, the bar's
        strobe isn't about to start, the music is loud enough, and the
        chance roll comes up. Never past the bar line, so the downbeat lands
        clean. A bar's strobe decided later still comes: it takes over from
        a flash strobe still running (see LampWorker._run_strobe)."""
        cfg = self.config
        if not cfg.flash_strobe_enabled or bar_step == 0 or bar_step % STEPS_PER_BEAT:
            return 0
        to_bar_line = steps_per_bar - bar_step
        if cfg.flash_strobe_placement == "bar_end" and to_bar_line != STEPS_PER_BEAT:
            return 0
        length = to_bar_line
        if self._strobe_from_step > step and step + length > self._strobe_from_step:
            return 0  # the bar's strobe is about to start
        last = self._last_flash_strobe
        if last is not None and 0 <= step - last < max(0, int(cfg.flash_strobe_min_gap_bars)) * steps_per_bar:
            return 0
        min_level = cfg.flash_strobe_min_level if cfg.flash_strobe_min_level in LEVELS else LEVELS[0]
        if LEVELS.index(self.level) < LEVELS.index(min_level):
            return 0
        if self._rng.random() >= cfg.flash_strobe_chance:
            return 0
        self._last_flash_strobe = step
        return length

    def _white_steps(self, steps_per_bar: int) -> Set[int]:
        pattern = self.config.white_pattern
        if pattern == "auto":
            pattern = _AUTO_WHITE[self.level]
        every = range(steps_per_bar)
        if pattern == "downbeats":
            return {0}
        if pattern == "beats":
            return {s for s in every if s % STEPS_PER_BEAT == 0}
        if pattern == "offbeats":
            return {s for s in every if s % STEPS_PER_BEAT == 2}
        if pattern == "syncopated":  # 3-3-2 over every two beats (tresillo)
            return {s for s in every if s % 8 in (0, 3, 6)}
        if pattern == "gallop":  # 8th + two 16ths
            return {s for s in every if s % STEPS_PER_BEAT in (0, 2, 3)}
        if pattern == "sixteenths":
            return set(every)
        return set()

    @staticmethod
    def _fill_step(bar_step: int, steps_per_bar: int) -> bool:
        """Fill in the second half of a phrase's last bar: 8ths first, then
        16ths in the last beat - the density rises toward the phrase start.
        The very last 16th is left for the dark breath."""
        if bar_step == steps_per_bar - 1:
            return False
        if bar_step >= steps_per_bar - STEPS_PER_BEAT:
            return True
        return bar_step % 2 == 0

    def _dark_for_step(self, bar_step: int, steps_per_bar: int, last_bar_of_phrase: bool, in_fill: bool) -> Optional[PulseEvent]:
        pattern = self.config.dark_pattern
        patterns = _AUTO_DARK[self.level] if pattern == "auto" else (pattern,)
        length = self.config.dark_length
        last_step = bar_step == steps_per_bar - 1
        if last_step and last_bar_of_phrase and self.config.phrase_accent:
            # The breath before the phrase starts: a bit longer, and always there.
            return PulseEvent("dark", None, 1.5 * length, "phrase")
        if "before_phrase" in patterns and last_step and last_bar_of_phrase:
            return PulseEvent("dark", None, 1.5 * length, "before_phrase")
        if "before_downbeat" in patterns and last_step:
            return PulseEvent("dark", None, length, "before_downbeat")
        if "before_backbeats" in patterns and bar_step % (2 * STEPS_PER_BEAT) == STEPS_PER_BEAT - 1:
            return PulseEvent("dark", None, length, "before_backbeat")
        if "stutter" in patterns and in_fill and bar_step % 2 == 1:
            return PulseEvent("dark", None, 0.6 * length, "stutter")
        return None

    def _walk(self, walk_sizes: Union[int, Mapping[str, int]]) -> Tuple[str, int]:
        """(layout, its number of positions) for a white flash now. With one
        layout set up and not the other (no Chase order, say), "alternate"
        stays on the one there is, rather than flash every lamp for a phrase."""
        walk = self.walk_now
        if not isinstance(walk_sizes, Mapping):
            return walk, max(1, int(walk_sizes))
        if self.config.walk_positions == "alternate" and walk_sizes.get(walk, 0) < 2:
            other = WALK_LAYOUTS[1 - WALK_LAYOUTS.index(walk)]
            if walk_sizes.get(other, 0) >= 2:
                walk = other
        return walk, max(1, int(walk_sizes.get(walk, 0)))

    def _next_group(self, num_groups: int) -> int:
        walk = self.config.group_walk
        if walk == "random":
            choices = [g for g in range(num_groups) if g != self._group_index] or [0]
            self._group_index = self._rng.choice(choices)
        elif walk == "pingpong" and num_groups > 1:
            nxt = self._group_index + self._group_direction
            if nxt < 0 or nxt >= num_groups:
                self._group_direction = -self._group_direction
                nxt = self._group_index + self._group_direction
            self._group_index = max(0, min(num_groups - 1, nxt))
        elif walk == "backward":
            # Starts from the last group, so the first lap covers them all.
            self._group_index = (self._group_index - 1) % num_groups if self._group_index >= 0 else num_groups - 1
        else:
            self._group_index = (self._group_index + 1) % num_groups
        return self._group_index
