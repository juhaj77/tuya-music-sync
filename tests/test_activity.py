"""The Global Effects tab's live dots: what engine/activity.py reads off the
engine for each feature, and how the tab shows it (ui/widgets/activity_dot.py)."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_strobe import PERIOD, TICK, _make_engine  # noqa: E402

from airam_lights.engine import activity  # noqa: E402
from airam_lights.engine.activity import ActivityMonitor, white_rgb  # noqa: E402


def _watch(engine, clock, seconds):
    """Runs the engine tick by tick, reading the dots after every tick."""
    monitor = ActivityMonitor(engine)
    seen = []
    for _ in range(int(seconds / TICK)):
        engine.tick_visual()
        seen.append((clock.now, monitor.read(clock.now, clock.now)))
        clock.now += TICK
    return seen


def test_nothing_is_live_while_the_show_is_stopped(monkeypatch):
    engine, clock, _ = _make_engine(monkeypatch)
    engine.running = False
    states = ActivityMonitor(engine).read(clock.now, clock.now)
    assert set(states) == set(activity.KEYS)
    assert all(not state.live and state.level == 0.0 for state in states.values())


def test_the_clock_flashes_on_the_beat_and_most_on_the_bar_line(monkeypatch):
    engine, clock, _ = _make_engine(monkeypatch)
    monitor = ActivityMonitor(engine)
    beats = []
    for i in range(int(12.0 / TICK)):
        engine.tick_visual()
        clock_state = monitor.read(clock.now, clock.now)[activity.CLOCK]
        position = engine._beat_clock.position(clock.now)
        clock.now += TICK
        if i < int(4.0 / TICK):
            continue  # the clock locking on
        assert clock_state.live
        if position is not None and position % 1.0 < TICK / PERIOD and not engine.latest_clock_beat.coasting:
            beats.append((int(position) % 4 == 0, clock_state.level))  # the first tick of a beat
        if position is not None and 0.4 < position % 1.0 < 0.6:
            assert clock_state.level < 0.15  # dark between the beats
    downbeats = [level for down, level in beats if down]
    others = [level for down, level in beats if not down]
    assert downbeats and others
    assert min(downbeats) > 0.7 and max(others) <= 0.6 < min(downbeats)


def test_the_strobe_dot_flashes_with_the_burst_in_its_colours(monkeypatch):
    engine, clock, lamps = _make_engine(monkeypatch, strobe_color=True, strobe_palette=["#ff0000"])
    seen = _watch(engine, clock, 20.0)
    assert lamps.strobes
    burst = lamps.strobes[-1][1]["a"]
    during = [states for now, states in seen if burst.start <= now < burst.end]
    assert during
    levels = {states[activity.STROBE].level for states in during}
    assert levels == {1.0, 0.1}  # on and off with the flashes
    for states in during:
        assert states[activity.STROBE].rgb == pytest.approx((1.0, 0.0, 0.0))
        # The sequencer's dot shows what it plays - the strobe has the stage.
        assert states[activity.SEQUENCER].level == states[activity.STROBE].level
    quiet = [states[activity.STROBE] for now, states in seen if now > burst.end + 0.5]
    assert quiet and all(s.live and s.level == 0.0 for s in quiet)  # on, waiting for the next one
    assert all(s.rgb == pytest.approx((1.0, 0.0, 0.0)) for s in quiet)  # still showing its colour, faintly


def test_the_white_dot_lights_with_each_white_flash(monkeypatch):
    engine, clock, _ = _make_engine(monkeypatch, strobe_enabled=False)
    seen = _watch(engine, clock, 10.0)
    whites = [states[activity.WHITE] for _, states in seen[len(seen) // 2:]]
    assert all(w.live for w in whites)
    lit = [w for w in whites if w.level > 0.5]
    assert lit and any(w.level < 0.1 for w in whites)  # flashes, not a steady glow
    tints = {white_rgb(0.0), white_rgb(1.0)}
    for w in lit:
        assert min(abs(sum(a - b for a, b in zip(w.rgb, tint))) for tint in tints) < 0.5  # warm or cool white


def test_the_chase_dot_shows_its_lamps_colour_and_pulses_as_it_moves_on(monkeypatch):
    engine, clock, _ = _make_engine(monkeypatch, strobe_enabled=False, enabled=False)
    engine.config.chase.enabled = True
    engine.config.chase.sync_mode = "clock"
    seen = _watch(engine, clock, 10.0)
    chase = [states[activity.CHASE] for _, states in seen[len(seen) // 2:]]
    assert all(c.live for c in chase)
    assert all(max(c.rgb) == pytest.approx(1.0) for c in chase)  # the lamps' colour, at full value
    levels = [c.level for c in chase]
    assert max(levels) == pytest.approx(1.0) and min(levels) < 0.8  # a pulse each step, fading between


def test_switched_off_features_arent_live(monkeypatch):
    engine, clock, _ = _make_engine(monkeypatch)
    engine.config.sequencer.color_sweep_enabled = False
    engine.config.sequencer.dark_sweep_enabled = False
    engine.config.chase.enabled = False
    seen = _watch(engine, clock, 4.0)
    for _, states in seen:
        for key in (activity.CHASE, activity.GROUP_SWITCH, activity.DARK, activity.COLOR_SWEEP, activity.DARK_SWEEP):
            assert not states[key].live


def test_a_dark_sweep_goes_dark(monkeypatch):
    engine, clock, _ = _make_engine(monkeypatch, strobe_enabled=False, dark_sweep_enabled=True)
    monitor = ActivityMonitor(engine)
    for _ in range(int(4.0 / TICK)):
        engine.tick_visual()
        clock.now += TICK
    engine.trigger_dark_sweep_test(repeats=1)
    deepest = 0.0
    for _ in range(int(2.0 / TICK)):
        engine.tick_visual()
        state = monitor.read(clock.now, clock.now)[activity.DARK_SWEEP]
        assert state.dark
        deepest = max(deepest, state.level)
        clock.now += TICK
    assert deepest > 0.8


# -- the tab ------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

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


def _effects_tab(window, qapp):
    window.tabs.setCurrentIndex(3)
    qapp.processEvents()
    return window.tabs.widget(3)


def test_every_feature_has_a_dot_left_of_its_switch(window, qapp):
    tab = _effects_tab(window, qapp)
    assert set(tab.activity_sections) == set(activity.KEYS)
    for key, section in tab.activity_sections.items():
        dot = section.activity
        assert dot is not None and dot.toolTip().startswith("Live:")
        layout = section._header_layout
        if section.toggle is not None:
            assert layout.indexOf(dot) == layout.indexOf(section.toggle) - 1  # just left of the switch
        else:
            assert layout.indexOf(dot) == layout.count() - 1  # at the right end
    assert tab._activity_timer.isActive()  # live while the tab shows
    window.tabs.setCurrentIndex(0)
    qapp.processEvents()
    assert not tab._activity_timer.isActive()


def test_the_dots_show_off_standby_and_live(window, qapp, monkeypatch):
    tab = _effects_tab(window, qapp)
    sections = tab.activity_sections
    config = window.controller.config
    config.chase.enabled = False
    tab.overlays.chase_enabled_checkbox.setChecked(False)
    tab.refresh_activity()
    assert sections[activity.CHASE].activity.state == "off"  # switched off: an empty ring
    assert sections[activity.CLOCK].activity.state == "standby"  # the show isn't running
    # The show running: what the monitor reads goes on the dots.
    engine = window.controller.engine
    monkeypatch.setattr(engine, "running", True)
    monkeypatch.setattr(
        tab._activity, "read",
        lambda *a: {**{k: activity.IDLE for k in activity.KEYS},
                    activity.CLOCK: activity.EffectActivity(True, (0.0, 1.0, 0.5), 0.75)},
    )
    tab.refresh_activity()
    dot = sections[activity.CLOCK].activity
    assert (dot.state, dot.rgb, dot.level) == ("live", (0.0, 1.0, 0.5), 0.75)
    dot.grab()  # paints
