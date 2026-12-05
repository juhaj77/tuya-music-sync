"""What each Global Effects feature is doing right now - for the live dots
in the sections' headers on the Global Effects tab (ui/widgets/activity_dot.py).

ActivityMonitor reads the engine's state on the UI's own timer; it never
drives the engine or changes anything in it. Per feature an
EffectActivity: whether it's live at all (the show is running and the
feature plays in this colour mode), the colour it puts on the lamps right
now and how strongly (0..1) - or for the ones that darken (dark pulses,
the dark sweep) how deep the dip is and the colour it dips.

What each one shows:
- clock: a flash on every beat of the shared clock, the bar's first beat
  brightest - teal while it follows the beat, amber on 'flow', violet on
  'free' (the fallback tiers).
- chase / group_switch: the colour of the lamps the highlight / the active
  group is on, with a pulse each time it moves on.
- dark: the dip of a dark pulse (and the colour it dips).
- white: a white flash, warm or cool as the flash is, as bright as it is.
- strobe / flash_strobe: the burst's flashes as they go, in their colours.
- color_sweep: the sweep's colour, pulsing as it moves from lamp to lamp.
- dark_sweep: the dark spot's dip.
- sequencer: whichever of the pulses it places is acting the most.
"""
from __future__ import annotations

import colorsys
import math
import time
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from ..effects.chase import get_chase_groups, get_group_switch_groups
from .rules import sequencer_dark_only

RGB = Tuple[float, float, float]

CLOCK = "clock"
CHASE = "chase"
GROUP_SWITCH = "group_switch"
DARK = "dark"
WHITE = "white"
SEQUENCER = "sequencer"
STROBE = "strobe"
FLASH_STROBE = "flash_strobe"
COLOR_SWEEP = "color_sweep"
DARK_SWEEP = "dark_sweep"
KEYS = (CLOCK, CHASE, GROUP_SWITCH, DARK, WHITE, SEQUENCER, STROBE, FLASH_STROBE, COLOR_SWEEP, DARK_SWEEP)

# The beat clock's tiers (ClockBeat.source): as on the Global Effects tab's
# teal block, amber and violet for the fallbacks.
_TIER_COLORS: Dict[str, RGB] = {"beat": (0.31, 0.82, 0.75), "flow": (0.88, 0.66, 0.29), "free": (0.64, 0.56, 1.0)}
_WARM_WHITE: RGB = (1.0, 0.74, 0.45)
_COOL_WHITE: RGB = (0.80, 0.89, 1.0)
_VIOLET: RGB = (0.64, 0.56, 1.0)  # the pulses' block, before a pulse has shown a colour
_BLUE: RGB = (0.42, 0.65, 1.0)  # the overlays' block

_STEP_PULSE_S = 0.18  # how fast a step's pulse (chase, group switch, sweep) fades


@dataclass(frozen=True)
class EffectActivity:
    live: bool = False  # the show runs and this feature plays in it
    rgb: RGB = (1.0, 1.0, 1.0)  # the colour it puts on the lamps now (at full value)
    level: float = 0.0  # how strongly, 0..1 (for `dark`: how deep the dip)
    dark: bool = False  # it darkens rather than lights


IDLE = EffectActivity()


def white_rgb(temp: float) -> RGB:
    """A white flash's tint: 0 = warmest .. 1 = coolest."""
    t = max(0.0, min(1.0, temp))
    return tuple(w + (c - w) * t for w, c in zip(_WARM_WHITE, _COOL_WHITE))  # type: ignore[return-value]


def _full(rgb) -> Optional[RGB]:
    """`rgb` at full value (its brightest channel 1), None when it's (nearly) black."""
    top = max(rgb)
    if top < 1e-3:
        return None
    return (rgb[0] / top, rgb[1] / top, rgb[2] / top)


class ActivityMonitor:
    def __init__(self, engine):
        self.engine = engine
        # The show's colour while it's lit (what a dark pulse dips), kept through the dips.
        self._show_rgb: RGB = _BLUE
        # Per stepping feature: (where it is, when it last moved on).
        self._steps: Dict[str, Tuple[object, float]] = {}
        # Per feature, the colour it last showed - its dot keeps it faintly while it rests.
        self._last_rgb: Dict[str, RGB] = {
            CLOCK: _TIER_COLORS["beat"], CHASE: _BLUE, GROUP_SWITCH: _BLUE, DARK: _VIOLET, WHITE: _COOL_WHITE,
            SEQUENCER: _VIOLET, STROBE: _COOL_WHITE, FLASH_STROBE: _COOL_WHITE, COLOR_SWEEP: _VIOLET,
            DARK_SWEEP: _VIOLET,
        }

    def read(self, perf_now: Optional[float] = None, wall_now: Optional[float] = None) -> Dict[str, EffectActivity]:
        """Every feature's activity now (`perf_now` / `wall_now`: the engine's
        two clocks, time.perf_counter() and time.time())."""
        e = self.engine
        if not e.running:
            return {key: IDLE for key in KEYS}
        perf_now = time.perf_counter() if perf_now is None else perf_now
        wall_now = time.time() if wall_now is None else wall_now
        self._track_show_colour()
        sequencing = e.sequencer_status is not None
        out = {
            CLOCK: self._clock(wall_now),
            CHASE: self._overlay(CHASE, perf_now),
            GROUP_SWITCH: self._overlay(GROUP_SWITCH, perf_now),
            DARK: self._dark_pulse(),
            WHITE: self._white_pulse(),
            STROBE: self._strobe(perf_now, sequencing),
            FLASH_STROBE: self._flash_strobe(perf_now, sequencing),
            COLOR_SWEEP: self._color_sweep(perf_now, sequencing),
            DARK_SWEEP: self._dark_sweep(sequencing),
        }
        out[SEQUENCER] = self._sequencer(out, sequencing)
        return {key: self._remember(key, activity) for key, activity in out.items()}

    # -- the features ------------------------------------------------------------------------

    def _clock(self, wall_now: float) -> EffectActivity:
        e = self.engine
        if not e.clock_active:
            return IDLE
        beat = e.latest_clock_beat
        rgb = _TIER_COLORS.get(beat.source, _TIER_COLORS["beat"])
        position = e._beat_clock.position(wall_now)
        if position is None:
            return EffectActivity(True, rgb, 0.0)  # still finding the beat
        bpb = max(1, int(e.config.rhythm.beats_per_bar))
        level = math.exp(-5.0 * (position % 1.0))
        if int(math.floor(position)) % bpb != 0:
            level *= 0.6  # the bar's first beat stands out
        if beat.coasting:
            level *= 0.6
        return EffectActivity(True, rgb, level)

    def _overlay(self, key: str, perf_now: float) -> EffectActivity:
        """Chase / Group Switch: the colour where it is, a pulse as it moves on."""
        e = self.engine
        cfg = e.config.chase if key == CHASE else e.config.group_switch
        colors = e.latest_lamp_colors
        if not cfg.enabled or e.config.color_mapping.mode == "beat_sync_white" or not colors:
            return IDLE
        selected = e.lamp_manager.selected_device_ids()
        if key == CHASE:
            groups = get_chase_groups(e.config.per_lamp_effects, selected)
            animator = e._chase_animator
        else:
            groups = get_group_switch_groups(e.config.per_lamp_effects, selected)
            animator = e._group_switch_animator
        if len(groups) < 2:
            return IDLE
        lamps = animator.active_device_ids(groups)
        shown = [colors[lamp] for lamp in lamps if lamp in colors]
        if not shown:
            return EffectActivity(True, self._last_rgb[key], 0.0)
        brightest = max(shown, key=lambda c: max(c.r, c.g, c.b))
        rgb = _full((brightest.r, brightest.g, brightest.b)) or self._last_rgb[key]
        moved_at = self._step(key, frozenset(lamps), perf_now)
        return EffectActivity(True, rgb, 0.5 + 0.5 * math.exp(-(perf_now - moved_at) / _STEP_PULSE_S))

    def _dark_pulse(self) -> EffectActivity:
        e = self.engine
        bs = e.config.color_mapping.beat_sync
        if not bs.dark_pulse_enabled:
            return IDLE
        amount = e._smoother_beat_dark.value
        if e.config.color_mapping.mode == "beat_sync_white" and e._beat_dark_until is not None:
            amount = 1.0  # (Beat Sync White dims its white itself)
        return EffectActivity(True, self._show_rgb, _clip(amount * bs.dark_pulse_depth), dark=True)

    def _white_pulse(self) -> EffectActivity:
        e = self.engine
        bs = e.config.color_mapping.beat_sync
        if not bs.white_pulse_enabled or sequencer_dark_only(e.config.color_mapping.mode):
            return IDLE  # (Beat Sync White's white is the mode itself, not a pulse)
        targets = e.latest_lamp_white_targets
        if not targets:
            return EffectActivity(True, self._last_rgb[WHITE], 0.0)
        flash = max(targets.values(), key=lambda t: t.brightness)
        level = _clip(flash.brightness / max(0.05, bs.white_pulse_white_brightness))
        return EffectActivity(True, white_rgb(flash.temp), level)

    def _strobe(self, perf_now: float, sequencing: bool) -> EffectActivity:
        e = self.engine
        sq = e.config.sequencer
        if not sq.strobe_enabled or sequencer_dark_only(e.config.color_mapping.mode):
            return IDLE
        burst = e._strobe_burst
        if burst is e._realtime_strobe:
            burst = None  # the Real Time tab's, not the sequencer's
        return self._burst(STROBE, burst, perf_now, sequencing)

    def _flash_strobe(self, perf_now: float, sequencing: bool) -> EffectActivity:
        e = self.engine
        if not e.config.sequencer.flash_strobe_enabled or sequencer_dark_only(e.config.color_mapping.mode):
            return IDLE
        playing = [b for b in e._lamp_strobes.values() if b.start <= perf_now < b.end]
        return self._burst(FLASH_STROBE, playing[0] if playing else None, perf_now, sequencing)

    def _burst(self, key: str, burst, perf_now: float, sequencing: bool) -> EffectActivity:
        """A strobe burst as it plays: each flash in its colour, dark between."""
        if burst is None or not burst.start <= perf_now < burst.end:
            return EffectActivity(sequencing, self._last_rgb[key], 0.0)
        index = burst.index_at(perf_now)
        if burst.colors:
            rgb = _full(burst.colors[index]) or self._last_rgb[key]
        else:
            rgb = white_rgb(burst.temp)
        if not burst.is_on(perf_now):
            return EffectActivity(True, rgb, 0.1)
        level = burst.levels[min(index, len(burst.levels) - 1)] if burst.levels else 1.0  # accents, a flash's curve
        return EffectActivity(True, rgb, max(0.2, min(1.0, level)))

    def _color_sweep(self, perf_now: float, sequencing: bool) -> EffectActivity:
        e = self.engine
        sq = e.config.sequencer
        if not sq.color_sweep_enabled or sequencer_dark_only(e.config.color_mapping.mode):
            return IDLE
        sweep = e._color_sweep
        if sweep is None or "hue" not in sweep or not self._sweep_started(sweep, perf_now):
            return EffectActivity(sequencing, self._last_rgb[COLOR_SWEEP], 0.0)
        rgb = colorsys.hsv_to_rgb((sweep["hue"] % 360.0) / 360.0, _clip(sq.color_sweep_saturation), 1.0)
        moved_at = self._step(COLOR_SWEEP, (id(sweep), sweep.get("last")), perf_now)
        level = 0.65 + 0.35 * math.exp(-(perf_now - moved_at) / _STEP_PULSE_S)
        return EffectActivity(True, tuple(rgb), level)  # type: ignore[arg-type]

    def _dark_sweep(self, sequencing: bool) -> EffectActivity:
        e = self.engine
        sq = e.config.sequencer
        if not sq.dark_sweep_enabled:
            return IDLE
        amounts = [smoother.value for smoother in e._dark_sweep_amounts.values()]
        if not amounts:
            return EffectActivity(sequencing, self._show_rgb, 0.0, dark=True)
        return EffectActivity(True, self._show_rgb, _clip(max(amounts) * sq.dark_sweep_depth), dark=True)

    def _sequencer(self, out: Dict[str, EffectActivity], sequencing: bool) -> EffectActivity:
        """Whichever of the pulses it places acts the most right now."""
        e = self.engine
        if not e.config.sequencer.enabled:
            return IDLE
        keys = [STROBE, FLASH_STROBE, COLOR_SWEEP, DARK_SWEEP]
        if sequencing:
            keys += [WHITE, DARK]  # the pulses it places on the grid
        acting = [out[key] for key in keys if out[key].live]
        best = max(acting, key=lambda a: a.level, default=None)
        if best is None or best.level < 0.02:
            return EffectActivity(sequencing, self._last_rgb[SEQUENCER], 0.0)
        return EffectActivity(True, best.rgb, best.level, best.dark)

    # -- helpers -----------------------------------------------------------------------------

    def _sweep_started(self, sweep: dict, perf_now: float) -> bool:
        if "t0" in sweep:  # the Test button's, on its own timer
            return perf_now >= sweep["t0"]
        position = self.engine._seq_position
        return position is not None and position >= sweep["start"]

    def _step(self, key: str, where: object, now: float) -> float:
        """When `key` last moved on (to `where`)."""
        last = self._steps.get(key)
        if last is None or last[0] != where:
            self._steps[key] = (where, now)
            return now
        return last[1]

    def _track_show_colour(self) -> None:
        colors = self.engine.latest_lamp_colors
        if not colors:
            return
        brightest = max(colors.values(), key=lambda c: max(c.r, c.g, c.b))
        if max(brightest.r, brightest.g, brightest.b) >= 0.15:
            self._show_rgb = _full((brightest.r, brightest.g, brightest.b)) or self._show_rgb

    def _remember(self, key: str, activity: EffectActivity) -> EffectActivity:
        if activity.live and activity.level >= 0.3 and not activity.dark:
            self._last_rgb[key] = activity.rgb
        return activity


def _clip(x: float) -> float:
    return max(0.0, min(1.0, x))
