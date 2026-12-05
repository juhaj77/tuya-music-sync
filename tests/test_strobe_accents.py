"""The strobe's accents (PulseSequencerConfig.strobe_accents): flashes that
stand out by the metre or by the music's own groove - brighter and held
longer on the accents, dimmer and shorter (or left out) between."""
from __future__ import annotations

import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_strobe import PERIOD, TICK, _FakeDevice, _make_engine, _run_engine, _start_worker, _stop  # noqa: E402

from airam_lights.color.models import Color, StrobeBurst  # noqa: E402
from airam_lights.config.schema import PulseSequencerConfig  # noqa: E402
from airam_lights.dsp.groove import GrooveMemory  # noqa: E402
from airam_lights.effects.pulse_sequencer import accent_strobe, metric_weight, strobe_accent_weights  # noqa: E402

GAP = 0.05  # one command interval at 20 commands/s


# -- the weights ----------------------------------------------------------------------------


def test_meter_weights_follow_the_bar():
    # A whole 4/4 bar of 16ths from the downbeat.
    weights = strobe_accent_weights(0.0, 16, 0.25, 16)
    assert weights == [metric_weight(step, 16) for step in range(16)]
    assert weights[0] == 1.0 and weights[8] == 0.65 and weights[4] == 0.35 and weights[2] == 0.15 and weights[1] == 0.0
    # The last beat of a bar (a 1-beat burst into the bar line): the beat, then 16th, and, 16th.
    assert strobe_accent_weights(3.0, 4, 0.25, 16) == [0.35, 0.0, 0.15, 0.0]
    # Off the 16th grid (triplets, 32nds): half of the 16th nearest - 1.9 beats is nearest the middle beat.
    assert strobe_accent_weights(1.9, 1, 1.0 / 3.0, 16) == [pytest.approx(0.5 * 0.65)]


def test_groove_weights_are_the_musics_own():
    groove = [0.0] * 16
    groove[3] = 1.0  # a hit on the 16th before the second beat
    assert strobe_accent_weights(0.0, 8, 0.25, 16, groove) == [0, 0, 0, 1.0, 0, 0, 0, 0]
    assert strobe_accent_weights(0.0, 2, 0.25, 16, [1.0] * 3) == [1.0, 0.0]  # a groove of another bar length: the metre


# -- the shape ------------------------------------------------------------------------------


def test_no_accent_amounts_leave_every_flash_alike():
    weights = strobe_accent_weights(0.0, 8, 0.25, 16)
    levels, lengths = accent_strobe(weights, 0.125, 0.0625, GAP, 0.0, 0.0)
    assert levels == (1.0,) * 8 and lengths == (0.0625,) * 8


def test_accent_brightness_dims_the_weak_flashes_and_leaves_out_the_weakest():
    weights = strobe_accent_weights(0.0, 8, 0.25, 16)
    levels, _ = accent_strobe(weights, 0.125, 0.0625, GAP, 0.5, 0.0)
    assert levels[0] == 1.0 and levels[1] == 0.5 and levels[4] == pytest.approx(0.675)
    levels, lengths = accent_strobe(weights, 0.125, 0.0625, GAP, 1.0, 0.0)
    assert levels[1] == 0.0 and lengths[1] == 0.0  # a rest
    assert lengths[0] > 0.0 and lengths[2] > 0.0  # the downbeat and the "and" still flash


def test_accent_length_holds_the_strong_flashes_and_cuts_the_weak_ones():
    period, on = 0.125, 0.0625  # 16ths at 120 BPM
    weights = strobe_accent_weights(0.0, 16, 0.25, 16)
    levels, lengths = accent_strobe(weights, period, on, GAP, 0.0, 1.0)
    assert lengths[0] == pytest.approx(2 * period - GAP)  # the downbeat: an 8th long...
    assert lengths[1] == 0.0  # ...over the 16th after it, which rests
    assert lengths[3] == pytest.approx(GAP)  # a weak 16th: as short as the lamps take
    assert lengths[2] < period  # the "and" stays in its own slot
    # Never on over the next flash, always a command interval before it - and before the bar line.
    starts = [i * period for i in range(16)]
    sounding = [i for i in range(16) if lengths[i] > 0.0]
    for a, b in zip(sounding, sounding[1:]):
        assert starts[a] + lengths[a] <= starts[b] - GAP + 1e-9
    assert starts[sounding[-1]] + lengths[sounding[-1]] <= 16 * period - GAP + 1e-9


def test_a_held_flash_stops_before_one_as_strong():
    # Two equal hits side by side (a groove): the first can't swallow the second.
    levels, lengths = accent_strobe([1.0, 1.0, 0.0, 0.0], 0.125, 0.0625, GAP, 0.0, 1.0)
    assert lengths[0] == pytest.approx(0.125 - GAP) and lengths[1] > 0.0


# -- the burst and the lamps ----------------------------------------------------------------


def test_a_burst_with_lengths_holds_over_its_rests():
    burst = StrobeBurst(10.0, 0.1, 0.05, 4, 1.0, lengths=(0.15, 0.0, 0.03, 0.0))
    assert burst.is_on(10.0) and burst.is_on(10.14)  # held on into the second slot
    assert burst.index_at(10.12) == 0  # the held flash, not the rest
    assert not burst.is_on(10.16)
    assert burst.is_on(10.21) and not burst.is_on(10.24)  # the short one
    assert not burst.is_on(10.31)  # the last slot rests
    assert burst.end == pytest.approx(10.23)  # off with the last flash played
    assert StrobeBurst(10.0, 0.1, 0.05, 2, 1.0, lengths=(0.0, 0.0)).end == 10.0


def test_the_worker_plays_held_flashes_and_skips_the_rests():
    device = _FakeDevice()
    worker = _start_worker(device)
    try:
        worker.set_target(Color(1.0, 0.0, 0.0))
        time.sleep(0.1)
        burst = StrobeBurst(time.perf_counter() + 0.05, 0.1, 0.05, 4, 1.0, lengths=(0.15, 0.0, 0.05, 0.0))
        worker.start_strobe(burst)
        time.sleep(0.05 + 4 * 0.1 + 0.1)
    finally:
        _stop(worker)
    played = [(at, kind) for at, kind, _ in device.sent if at >= burst.start - 0.02]
    edges = [(at - burst.start, kind) for at, kind in played[:4]]
    assert [kind for _, kind in edges] == ["white", "colour", "white", "colour"]  # two flashes, not four
    # (Windows sleeps in ~16 ms steps, so the times are loose.)
    assert edges[1][0] == pytest.approx(0.15, abs=0.045)  # the first held for 150 ms
    assert 0.15 < edges[2][0] < 0.26  # the third slot's flash - nothing at 100 ms, the second rests


# -- the groove -----------------------------------------------------------------------------


def _feed_bar(groove, bar, hits, ticks_per_16th=4):
    """One bar of 16ths, a band jump of `hits[step]` at the start of each."""
    for step in range(16):
        for t in range(ticks_per_16th):
            position = bar * 4 + (step + t / ticks_per_16th - 0.49) / 4
            level = hits.get(step, 0.0) if t == 0 else 0.0
            groove.update(position, (level, level, level), 16)


def test_the_groove_learns_where_the_music_hits():
    groove = GrooveMemory()
    pattern = {0: 0.6, 4: 0.6, 8: 0.6, 12: 0.6, 2: 0.3, 6: 0.3, 10: 0.3, 14: 0.3}  # kicks and offbeat hats
    _feed_bar(groove, 0, pattern)
    assert groove.weights() is None or len(groove.weights()) == 16
    for bar in range(1, 8):
        _feed_bar(groove, bar, pattern)
    weights = groove.weights()
    assert [weights[k] for k in (0, 4, 8, 12)] == pytest.approx([1.0] * 4, abs=0.05)  # (the very first tick has no rise)
    assert all(0.15 < weights[k] < 0.4 for k in (2, 6, 10, 14))  # half as hard, squared: about a quarter
    assert all(weights[k] == pytest.approx(0.0) for k in (1, 3, 5, 7, 9, 11, 13, 15))


def test_the_groove_has_nothing_to_say_before_a_bar_or_without_a_rhythm():
    groove = GrooveMemory()
    assert groove.weights() is None
    for bar in range(3):
        _feed_bar(groove, bar, {})  # silence: every 16th alike
    assert groove.weights() is None


def test_the_groove_follows_a_new_pattern_within_a_few_bars():
    groove = GrooveMemory()
    for bar in range(4):
        _feed_bar(groove, bar, {0: 1.0})
    for bar in range(4, 8):
        _feed_bar(groove, bar, {6: 1.0})
    weights = groove.weights()
    assert weights[6] == pytest.approx(1.0) and weights[0] < 0.1


# -- in the engine --------------------------------------------------------------------------


def test_the_engine_accents_the_strobe_by_the_meter(monkeypatch):
    engine, clock, lamps = _make_engine(
        monkeypatch, strobe_accents="meter", strobe_accent_brightness=0.6, strobe_accent_length=1.0,
        strobe_beats=4.0,
    )
    _run_engine(engine, clock, 30.0)
    assert lamps.strobes
    for _, bursts in lamps.strobes:
        burst = bursts["a"]
        assert burst.flashes == 16 and burst.levels is not None and burst.lengths is not None
        assert burst.levels[0] == pytest.approx(1.0)  # the downbeat
        assert burst.levels[1] == pytest.approx(0.4)  # a 16th: 1 - 0.6
        assert burst.lengths[0] > burst.period_s and burst.lengths[1] == 0.0  # held over the 16th after it
        assert bursts["d"].lengths == burst.lengths  # every lamp alike
    entries = [e for e in engine.seq_events if e["kind"] == "strobe"]
    assert entries[-1]["flash_ons"][0] == pytest.approx(lamps.strobes[-1][1]["a"].lengths[0] / PERIOD, rel=0.01)
    assert entries[-1]["levels"] == lamps.strobes[-1][1]["a"].levels  # on the timeline


def test_the_engine_accents_the_strobe_by_the_groove(monkeypatch):
    # The fake music hits on every beat, nothing between: the groove puts the accents there.
    engine, clock, lamps = _make_engine(
        monkeypatch, strobe_accents="groove", strobe_accent_brightness=1.0, strobe_accent_length=0.0,
    )
    _run_engine(engine, clock, 30.0)
    weights = engine._groove.weights()
    assert weights is not None
    assert min(weights[k] for k in (0, 4, 8, 12)) > 0.8  # the beats
    assert max(weights[k] for k in range(16) if k % 4) < 0.3  # between them
    burst = lamps.strobes[-1][1]["a"]
    # A 1-beat burst of 16ths into the bar line: only its beat flashes, the rest are left out.
    assert burst.levels[0] > 0.8 and burst.lengths[0] > 0.0
    assert all(length == 0.0 for length in burst.lengths[1:])


def test_without_accents_the_strobe_is_as_before(monkeypatch):
    engine, clock, lamps = _make_engine(monkeypatch)
    _run_engine(engine, clock, 20.0)
    burst = lamps.strobes[-1][1]["a"]
    assert burst.levels is None and burst.lengths is None
    assert engine._groove.weights() is None  # nothing learnt unless the groove is asked for


def test_accent_settings_survive_a_save_and_load():
    defaults = PulseSequencerConfig()
    assert defaults.strobe_accents == "off"
    cfg = PulseSequencerConfig(strobe_accents="groove", strobe_accent_brightness=0.9, strobe_accent_length=0.2)
    assert PulseSequencerConfig.from_dict(cfg.to_dict()) == cfg


def test_the_timeline_paints_an_accented_strobe(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from types import SimpleNamespace

    from airam_lights.ui.widgets.info_panel import InfoPanel

    QApplication.instance() or QApplication([])
    for color in (False, True):
        engine, clock, lamps = _make_engine(
            monkeypatch, strobe_accents="meter", strobe_accent_brightness=1.0, strobe_accent_length=1.0,
            strobe_beats=4.0, strobe_color=color,
        )
        _run_engine(engine, clock, 30.0)
        entry = [e for e in engine.seq_events if e["kind"] == "strobe"][-1]
        assert 0.0 in entry["flash_ons"]  # rests: drawn as gaps
        panel = InfoPanel(SimpleNamespace(engine=engine, config=engine.config))
        panel._timer.stop()
        panel.resize(1200, 140)
        panel._ticks = 0
        panel._refresh()
        assert not panel.timeline.grab().isNull()  # paints without errors


def test_the_groove_moves_along_when_the_grid_jumps():
    groove = GrooveMemory()
    for bar in range(6):
        _feed_bar(groove, bar, {0: 1.0})  # the hit on the bar line
    assert groove.weights()[0] == pytest.approx(1.0)
    last = groove._position
    # The clock re-estimates its bar start a beat later: the same music is now a beat (4 16ths) earlier.
    groove.update(last + 0.02 - 1.0, (0.0, 0.0, 0.0), 16)
    weights = groove.weights()
    assert weights[12] == pytest.approx(1.0) and weights[0] < 0.1
    # ...and two beats earlier: two beats on.
    groove.update(groove._position + 2.02, (0.0, 0.0, 0.0), 16)
    assert groove.weights()[4] == pytest.approx(1.0)
