"""UI side of the settings that can be given in lamps or as a share of the
loop (config/lamp_units.py): a "Scale with the lamp count" checkbox, and
showing a slider / spin box in whichever unit is on. Switching the unit
converts the value with the lamps there are now, so the look doesn't jump."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox

from ...config.lamp_units import chase_position_count, to_lamps, to_share
from .param_slider import FloatSlider

SHARE_SUFFIX = " % of the loop"  # spin boxes, which size to their text
SLIDER_SHARE_SUFFIX = " %"  # a FloatSlider's box is narrow - the switch's tooltip / a note says "of the loop"


def scale_checkbox(checked: bool, what: str) -> QCheckBox:
    """The switch; `what` names the settings it turns into shares."""
    box = QCheckBox("Scale with the lamp count")
    box.setChecked(checked)
    box.setToolTip(
        f"{what} as a share of the loop (the Chase order positions) instead of lamps, so the look stays "
        "the same with any number of lamps - 25 % is 2 lamps of 8, 1 of 4, 4 of 16. Switching converts "
        "the value with the lamps selected now."
    )
    return box


def positions_now(config, selected_ids) -> int:
    """The Chase order positions the selected lamps make."""
    return chase_position_count(config.per_lamp_effects, selected_ids)


def convert(value: float, scaled: bool, positions: int) -> float:
    """`value` given in the other unit, in the unit `scaled` says."""
    return to_share(value, positions) if scaled else to_lamps(value, positions)


def show_slider(slider: FloatSlider, value: float, scaled: bool, lamps_range: tuple, lamps_suffix: str,
                decimals: int = 2, share_min: float = 1.0) -> None:
    """`slider` showing `value` (a share when `scaled`, else lamps) in its unit.
    A share shows as a percent with 2 decimals - the 4 decimals to_share() keeps."""
    if scaled:
        slider.set_range(share_min, 100.0, value * 100.0, 2, SLIDER_SHARE_SUFFIX)
    else:
        slider.set_range(lamps_range[0], lamps_range[1], value, decimals, lamps_suffix)


def slider_value(slider: FloatSlider, scaled: bool) -> float:
    """The setting's value from a slider shown by show_slider()."""
    return slider.value() / 100.0 if scaled else slider.value()


def show_spin(spin: QDoubleSpinBox, value: float, scaled: bool, lamps_range: tuple, lamps_suffix: str) -> None:
    """A spin box showing `value` in whole lamps, or as a percent (2 decimals,
    in steps of 5)."""
    blocked = spin.blockSignals(True)
    if scaled:
        spin.setDecimals(2)
        spin.setRange(1.0, 100.0)
        spin.setSingleStep(5.0)
        spin.setSuffix(SHARE_SUFFIX)
        spin.setValue(value * 100.0)
    else:
        spin.setDecimals(0)
        spin.setRange(*lamps_range)
        spin.setSingleStep(1.0)
        spin.setSuffix(lamps_suffix)
        spin.setValue(max(lamps_range[0], min(lamps_range[1], round(value))))
    spin.blockSignals(blocked)


def spin_value(spin: QDoubleSpinBox, scaled: bool) -> float:
    """The setting's value from a spin box shown by show_spin()."""
    return spin.value() / 100.0 if scaled else float(spin.value())
