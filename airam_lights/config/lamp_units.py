"""Settings measured in lamps - and the same settings as a share of the loop.

A few settings count Chase order positions: Chase's highlight width and
steps per hit, the White chase's width, the sequencer's color / dark sweep
width. Tuned on one setup, they look different on another: a highlight 2
lamps wide is a quarter of an 8-lamp loop but half of a 4-lamp one, and 2
steps per beat on 4 lamps only ever lands on every other lamp. Each of them
can therefore also be given as a share of the loop (its "scale with the
lamp count" switch), which the effects turn into lamps from the number of
positions there are at that moment - the look stays the same on any number
of lamps. The switch is off in old configs (as before: lamps), on in the
default look (default_look.py).

Counts that set a pattern rather than a size - rotators (2 = opposite
sides, spaced evenly whatever the lamp count) and active groups - stay
counts.
"""
from __future__ import annotations

from typing import Dict, Iterable, Optional, Tuple

# The number of positions to convert with when there are none to measure
# (no lamp has a Chase order yet): the setup the default look was tuned on.
REFERENCE_POSITIONS = 8

# (section, setting) -> the switch in the same section that makes it a share
# of the loop. Sections as in AppConfig / the built-in presets.
LAMP_UNIT_SETTINGS: Dict[Tuple[str, str], str] = {
    ("chase", "width"): "scale_with_lamps",
    ("chase", "beat_multiplier"): "scale_with_lamps",
    ("white_chase", "width"): "scale_with_lamps",
    ("sequencer", "color_sweep_width"): "color_sweep_scale_with_lamps",
    ("sequencer", "dark_sweep_width"): "dark_sweep_scale_with_lamps",
}


def chase_position_count(per_lamp_effects: dict, device_ids: Optional[Iterable[str]] = None) -> int:
    """How many Chase order positions the lamps make (lamps sharing a number
    are one position) - all lamps with a Chase order, or only `device_ids`."""
    ids = None if device_ids is None else set(device_ids)
    return len({
        effect.chase_order for device_id, effect in per_lamp_effects.items()
        if effect.chase_order is not None and (ids is None or device_id in ids)
    })


def reference_positions(count: int) -> int:
    """`count`, or REFERENCE_POSITIONS when there's no loop to measure."""
    return count if count >= 2 else REFERENCE_POSITIONS


def to_share(lamps: float, positions: int) -> float:
    """A value in lamps as a share of a loop of `positions` - to 4 decimals
    (a hundredth of a percent), what the settings show."""
    return round(lamps / reference_positions(positions), 4)


def to_lamps(share: float, positions: int) -> float:
    """A share of the loop as lamps on a loop of `positions` - to 2 decimals."""
    return round(share * reference_positions(positions), 2)
