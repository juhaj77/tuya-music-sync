"""Settings that count lamps, given as a share of the loop instead
(config/lamp_units.py): the default look comes out the same on any number of
lamps, old configs keep their lamps, presets land in the user's units."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from airam_lights.config.builtin_presets import apply_builtin_preset  # noqa: E402
from airam_lights.config.lamp_units import chase_position_count, to_lamps, to_share  # noqa: E402
from airam_lights.config.schema import AppConfig, ChaseEffectConfig, DeviceConfig, PerLampEffect  # noqa: E402
from airam_lights.dsp.beat_clock import ClockBeat  # noqa: E402
from airam_lights.effects.chase import ChaseAnimator, highlight_width, steps_per_hit  # noqa: E402
from airam_lights.effects.pulse_sequencer import sweep_width_spots  # noqa: E402

SIZES = (2, 3, 4, 5, 6, 8, 12, 16)


def _beat(index: int) -> ClockBeat:
    return ClockBeat(is_beat=True, beat_count=index + 1, aligned_index=index, bar_position=index % 4,
                     locked=True, period_s=0.5)


def _weights_over_beats(cfg: ChaseEffectConfig, n: int, beats: int):
    """Each position's highlight weight after every clock beat."""
    chase = ChaseAnimator(cfg)
    out = []
    for b in range(beats):
        chase.tick(0.5, n, now_s=b * 0.5, clock_beat=_beat(b))
        out.append(chase._target_weights(n))
    return out


@pytest.mark.parametrize("n", SIZES)
def test_the_default_chase_visits_every_lamp_on_any_loop(n):
    cfg = AppConfig.with_defaults().chase
    assert cfg.scale_with_lamps and cfg.sync_mode == "clock"
    weights = _weights_over_beats(cfg, n, 4 * n)
    for i in range(n):
        assert max(w[i] for w in weights) > 0.9, (n, i)  # the highlight lands on every lamp
    # A quarter of the loop per beat: one lap a bar wherever the loop divides by 4.
    if n % 4 == 0:
        assert steps_per_hit(cfg, n) == n / 4
    assert highlight_width(cfg, n) == pytest.approx(0.2812 * n)


def test_on_the_authors_eight_lamps_it_is_their_show():
    """The shares were taken from 2.25 lamps wide and 2 steps a beat on 8."""
    relative = AppConfig.with_defaults().chase
    absolute = ChaseEffectConfig.from_dict(relative.to_dict())
    absolute.scale_with_lamps, absolute.width, absolute.beat_multiplier = False, 2.25, 2.0
    for a, b in zip(_weights_over_beats(relative, 8, 8), _weights_over_beats(absolute, 8, 8)):
        assert a == pytest.approx(b, abs=0.01)


def test_clock_moves_stay_whole_steps():
    cfg = ChaseEffectConfig(scale_with_lamps=True, beat_multiplier=0.25, sync_mode="clock")
    assert [steps_per_hit(cfg, n) for n in (2, 3, 6, 10, 16)] == [1.0, 1.0, 2.0, 3.0, 4.0]
    cfg.sync_mode = "beat"  # a hit may move part of a step, as Steps per hit always could
    assert steps_per_hit(cfg, 6) == pytest.approx(1.5)


def test_lamp_values_stay_lamps_in_old_configs():
    cfg = AppConfig.from_dict({"chase": {"width": 2.0, "beat_multiplier": 1.0},
                               "sequencer": {"color_sweep_width": 3, "dark_sweep_width": 2}})
    assert not cfg.chase.scale_with_lamps and highlight_width(cfg.chase, 16) == 2.0
    assert steps_per_hit(cfg.chase, 16) == 1.0
    sq = cfg.sequencer
    assert not sq.color_sweep_scale_with_lamps and sweep_width_spots(sq, "color_sweep", 16) == 3
    assert sweep_width_spots(sq, "dark_sweep", 4) == 2


def test_the_default_sweeps_are_half_and_three_eighths_of_the_loop():
    sq = AppConfig.with_defaults().sequencer
    spots = {n: (sweep_width_spots(sq, "color_sweep", n), sweep_width_spots(sq, "dark_sweep", n)) for n in SIZES}
    assert spots[8] == (4, 3)  # the author's 4 and 3 spots
    assert spots[4] == (2, 2) and spots[16] == (8, 6) and spots[2] == (1, 1)


def test_conversions_round_to_what_the_settings_show():
    assert to_share(2.25, 8) == 0.2812 and to_share(1.0, 6) == 0.1667
    assert to_lamps(0.2812, 8) == 2.25
    assert to_share(2.0, 0) == 0.25  # no loop to measure: the 8 positions the look was made on


def _with_lamps(cfg: AppConfig, n: int) -> AppConfig:
    for i in range(n):
        cfg.devices.append(DeviceConfig(id=f"l{i}", name=f"L{i}", ip="", local_key=""))
        cfg.per_lamp_effects[f"l{i}"] = PerLampEffect(device_id=f"l{i}", chase_order=i)
    return cfg


def test_a_preset_lands_in_the_users_units():
    """'Chase focus' moves one lamp a beat: on a scaled Chase of 6 lamps that
    is a sixth of the loop - still one lamp - and the switch stays on."""
    cfg = _with_lamps(AppConfig.with_defaults(), 6)
    assert chase_position_count(cfg.per_lamp_effects) == 6
    apply_builtin_preset(cfg, "Chase focus")
    assert cfg.chase.scale_with_lamps and cfg.chase.beat_multiplier == 0.1667
    assert steps_per_hit(cfg.chase, 6) == 1.0
    plain = _with_lamps(AppConfig(), 6)  # not scaled: the preset's lamps as they are
    apply_builtin_preset(plain, "Chase focus")
    assert not plain.chase.scale_with_lamps and plain.chase.beat_multiplier == 1.0


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from airam_lights.ui.main_window import MainWindow

    w = MainWindow()
    w.show()
    qapp.processEvents()
    yield w
    w.controller.shutdown()
    w.close()


def test_switching_the_unit_keeps_the_look(window, qapp, monkeypatch):
    """Scale with the lamp count off and on again: the values go to lamps on
    the lamps selected now and back, and the sliders show each unit."""
    config = window.controller.config
    _with_lamps(config, 8)
    monkeypatch.setattr(window.controller.lamp_manager, "selected_device_ids", lambda: [f"l{i}" for i in range(8)])
    window.tabs.setCurrentIndex(3)
    qapp.processEvents()
    overlays = window.tabs.widget(3).overlays
    box = overlays.chase_scale_checkbox
    assert box.isChecked() and overlays.chase_width_slider.value() == pytest.approx(28.12)
    box.setChecked(False)
    qapp.processEvents()
    assert not config.chase.scale_with_lamps
    assert (config.chase.width, config.chase.beat_multiplier) == (2.25, 2.0)
    assert overlays.chase_width_slider.value() == pytest.approx(2.25)
    assert overlays.chase_clock_steps_spin.value() == 2
    box.setChecked(True)
    qapp.processEvents()
    assert (config.chase.width, config.chase.beat_multiplier) == (0.2812, 0.25)
    assert "8 Chase positions" in overlays.chase_scale_label.text()

    pulses = window.tabs.widget(3).pulses
    sweep = pulses.seq_sweep_scale_checkbox
    assert sweep.isChecked() and pulses.seq_sweep_width_spin.value() == 50.0
    sweep.setChecked(False)
    qapp.processEvents()
    assert not config.sequencer.color_sweep_scale_with_lamps and config.sequencer.color_sweep_width == 4.0
    assert pulses.seq_sweep_width_spin.value() == 4
