"""The Global Effects tab: the shared beat clock, Chase / Group Switch and the
pulses - Dark pulses, White pulses and the Pulse sequencer - one set of
settings for every colour mode, with what the active mode doesn't use greyed
out or hidden; Beat Sync White's own pulse settings on the Color Mapping tab
and its 'Change temperature' (offscreen Qt, a scratch settings folder -
nothing of the user's is touched)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from airam_lights.config.schema import AppConfig  # noqa: E402
from airam_lights.ui import theme  # noqa: E402
from airam_lights.ui.tabs.pulses_panel import MODE_NAMES  # noqa: E402

MODES = ("beat_sync", "beat_sync_white", "peak_flash", "color_steps", "band_colors")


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


def _effects(window, qapp, mode):
    """The Global Effects tab, shown with `mode` picked on the Visualizer tab."""
    window.tabs.setCurrentIndex(0)
    window.tabs.widget(0)._mode_buttons[mode].setChecked(True)
    window.tabs.setCurrentIndex(3)
    qapp.processEvents()
    return window.tabs.widget(3)


def _color_mapping(window, qapp, mode=None):
    """The Color Mapping tab, shown (on `mode`'s page)."""
    if mode is not None:
        window.controller.showModeSettings.emit(mode)
    else:
        window.tabs.setCurrentIndex(2)
    qapp.processEvents()
    return window.tabs.widget(2)


def _dotted_modes(tab):
    """The modes whose name on the Color Mapping tab has the green dot beside it."""
    return [m for m, dot in tab._mode_dots.items() if dot.isChecked()]


def _dot_color(dot):
    return dot.grab().toImage().pixelColor(dot.rect().center()).name()


def test_the_green_dot_marks_the_running_mode_whichever_page_is_shown(window, qapp):
    for mode, shown in zip(MODES, MODES[1:] + MODES[:1]):
        _effects(window, qapp, mode)  # picks it on the Visualizer tab
        tab = _color_mapping(window, qapp, shown)  # and opens another mode's page
        assert tab.sub_tabs.currentWidget() is tab._mode_pages[shown]
        assert _dotted_modes(tab) == [mode]
        assert {m: _dot_color(tab._mode_dots[m]) for m in MODES} == {
            m: theme.OK if m == mode else theme.DIM for m in MODES
        }
        index = tab.sub_tabs.indexOf(tab._mode_pages[mode])
        assert "active colour mode: this" in tab.sub_tabs.tabToolTip(index)
        assert "Not the active" in tab.sub_tabs.tabToolTip(tab.sub_tabs.indexOf(tab._mode_pages[shown]))
        assert "Click to make" in tab._mode_dots[shown].toolTip()


def test_clicking_a_grey_dot_turns_that_mode_on_and_brings_up_its_page(window, qapp):
    _effects(window, qapp, "beat_sync")
    tab = _color_mapping(window, qapp, "peak_flash")  # the dot clicked isn't on the page shown
    QTest.mouseClick(tab._mode_dots["color_steps"], Qt.LeftButton)
    qapp.processEvents()
    assert window.controller.config.color_mapping.mode == "color_steps"
    assert _dotted_modes(tab) == ["color_steps"]
    assert tab.sub_tabs.currentWidget() is tab._mode_pages["color_steps"]
    assert "active colour mode: this" in tab._mode_dots["color_steps"].toolTip()
    assert "Click to make" in tab._mode_dots["beat_sync"].toolTip()
    # The Visualizer tab went along: its radio and its Quick Controls.
    visualizer = window.tabs.widget(0)
    assert visualizer._mode_buttons["color_steps"].isChecked()
    assert visualizer.mode_settings_stack.currentWidget() is visualizer._mode_settings_pages["color_steps"]


def test_clicking_the_green_dot_only_brings_up_its_page(window, qapp):
    _effects(window, qapp, "beat_sync")
    tab = _color_mapping(window, qapp, "band_colors")
    QTest.mouseClick(tab._mode_dots["beat_sync"], Qt.LeftButton)
    qapp.processEvents()
    assert window.controller.config.color_mapping.mode == "beat_sync"
    assert _dotted_modes(tab) == ["beat_sync"]
    assert tab.sub_tabs.currentWidget() is tab._mode_pages["beat_sync"]


def test_clicking_a_modes_name_only_opens_its_page(window, qapp):
    _effects(window, qapp, "beat_sync")
    tab = _color_mapping(window, qapp, "beat_sync")
    bar = tab.sub_tabs.tabBar()
    rect = bar.tabRect(tab.sub_tabs.indexOf(tab._mode_pages["peak_flash"]))
    QTest.mouseClick(bar, Qt.LeftButton, pos=QPoint(rect.right() - 20, rect.center().y()))  # on the name, not the dot
    qapp.processEvents()
    assert tab.sub_tabs.currentWidget() is tab._mode_pages["peak_flash"]
    assert window.controller.config.color_mapping.mode == "beat_sync"
    assert _dotted_modes(tab) == ["beat_sync"]


def test_the_dots_take_no_keyboard_focus(window, qapp):
    # With the focus, an arrow key would click the next dot and change the running mode.
    tab = _color_mapping(window, qapp)
    assert all(dot.focusPolicy() == Qt.NoFocus for dot in tab._mode_dots.values())


def test_the_green_dot_moves_when_a_preset_changes_the_mode(window, qapp):
    _color_mapping(window, qapp)
    window.controller.config.color_mapping.mode = "peak_flash"
    window.controller.configReplaced.emit()  # as a preset does: the settings tabs are rebuilt
    qapp.processEvents()
    assert _dotted_modes(window.tabs.widget(2)) == ["peak_flash"]


def test_the_pulses_follow_the_active_mode_not_the_page_shown(window, qapp):
    for mode in MODES:
        effects = _effects(window, qapp, mode)
        assert MODE_NAMES[mode] in effects.pulses_block.description.text()
    effects = _effects(window, qapp, "beat_sync")
    assert not effects.pulses.beat_dark_prob_slider.isHidden()  # Beat Sync's per-beat probability
    _color_mapping(window, qapp, "band_colors")  # looking at another mode's page changes nothing
    window.tabs.setCurrentIndex(3)
    qapp.processEvents()
    assert not effects.pulses.beat_dark_prob_slider.isHidden()
    assert not window.tabs.widget(2).findChildren(type(effects.pulses))  # none left on Color Mapping


def test_the_pulse_settings_are_one_set_for_every_mode(window, qapp):
    sq = window.controller.config.sequencer
    pulses = _effects(window, qapp, "band_colors").pulses
    pulses.seq_white_density_slider._spin.setValue(0.33)
    pulses.beat_dark_duration_slider._spin.setValue(123.0)
    assert sq.white_density == pytest.approx(0.33)
    assert window.controller.config.color_mapping.beat_sync.dark_pulse_duration_ms == pytest.approx(123.0)
    pulses = _effects(window, qapp, "peak_flash").pulses
    assert pulses.seq_white_density_slider.value() == pytest.approx(0.33)
    pulses.seq_enabled_checkbox.setChecked(False)  # one switch for every mode
    assert sq.enabled is False
    pulses = _effects(window, qapp, "beat_sync").pulses
    assert not pulses.seq_enabled_checkbox.isChecked()
    assert pulses.beat_dark_duration_slider.value() == pytest.approx(123.0)


def test_beat_syncs_per_beat_pulse_settings_only_show_in_beat_sync(window, qapp):
    per_beat = ("beat_dark_trigger_row", "beat_dark_prob_slider", "beat_white_target_box", "beat_white_trigger_row",
                "beat_white_pulse_prob_slider")
    for mode in MODES:
        pulses = _effects(window, qapp, mode).pulses
        for name in per_beat:
            assert getattr(pulses, name).isHidden() == (mode != "beat_sync"), (mode, name)
    # The 'Rotating' choice is the sequencer's walk's too, so it stays everywhere.
    assert not pulses.beat_white_rotators_combo.isHidden()


def test_the_other_modes_use_the_sequencer_without_follow_the_shared_clock(window, qapp):
    config = window.controller.config
    effects = _effects(window, qapp, "beat_sync")
    pulses = effects.pulses
    effects.rhythm.rhythm_shared_checkbox.setChecked(False)  # the pulses catch up at once
    assert config.sequencer.enabled and not config.rhythm.shared_clock
    assert not pulses.seq_enabled_checkbox.isEnabled() and "shared beat clock" in pulses.seq_note.text()
    pulses = _effects(window, qapp, "peak_flash").pulses
    assert pulses.seq_enabled_checkbox.isEnabled() and pulses.seq_white_combo.isEnabled()
    assert pulses.beat_white_pulse_duration_slider.isEnabled() and pulses.beat_dark_depth_slider.isEnabled()
    effects.rhythm.rhythm_lock_checkbox.setChecked(False)  # no grid for the pulses - in any mode
    assert not pulses.seq_enabled_checkbox.isEnabled() and "Lock to tempo" in pulses.seq_note.text()
    assert not pulses.beat_dark_depth_slider.isEnabled() and "Pulse sequencer" in pulses.beat_dark_note.text()


def test_without_the_sequencer_the_other_modes_grey_the_pulse_look_out(window, qapp):
    pulses = _effects(window, qapp, "color_steps").pulses
    pulses.seq_enabled_checkbox.setChecked(False)
    for widget in (pulses.beat_dark_enabled_checkbox, pulses.beat_dark_duration_slider,
                   pulses.beat_white_pulse_enabled_checkbox, pulses.beat_white_pulse_duration_slider,
                   pulses.beat_white_rotators_combo):
        assert not widget.isEnabled()
    assert "only the Pulse sequencer" in pulses.beat_white_note.text()
    pulses = _effects(window, qapp, "beat_sync").pulses  # Beat Sync still rolls its own per-beat pulses
    assert pulses.beat_dark_duration_slider.isEnabled() and pulses.beat_white_pulse_duration_slider.isEnabled()


def test_the_strobe_follows_the_lamp_transitions_set_on_color_mapping(window, qapp):
    pulses = _effects(window, qapp, "beat_sync").pulses
    assert pulses.seq_strobe_checkbox.isEnabled()
    cmt = _color_mapping(window, qapp)
    cmt.transitions_combo.setCurrentText("legacy")
    pulses = _effects(window, qapp, "beat_sync").pulses
    assert not pulses.seq_strobe_checkbox.isEnabled() and "Color Mapping tab" in pulses.seq_strobe_note.text()


def test_beat_sync_white_uses_only_the_dark_pulses(window, qapp):
    config = window.controller.config
    assert config.sequencer.enabled and config.rhythm.shared_clock and config.rhythm.tempo_lock  # (fresh install)
    pulses = _effects(window, qapp, "beat_sync_white").pulses
    assert "only its dark pulses" in pulses.seq_note.text()
    assert pulses.seq_dark_combo.isEnabled() and pulses.seq_phrase_combo.isEnabled()
    assert pulses.beat_dark_depth_slider.isEnabled()
    for widget in (pulses.seq_white_combo, pulses.seq_walk_combo, pulses.seq_dynamics_slider,
                   pulses.seq_strobe_checkbox, pulses.seq_flash_strobe_checkbox, pulses.seq_sweep_checkbox,
                   pulses.beat_white_pulse_enabled_checkbox, pulses.beat_white_pulse_duration_slider,
                   pulses.beat_dark_desaturate_slider):
        assert not widget.isEnabled()
    assert "no saturation" in pulses.beat_dark_desaturate_slider.toolTip()
    # The dark sweep dims its white - all but the desaturate, white has no saturation.
    pulses.seq_dark_sweep_checkbox.setChecked(True)
    assert pulses.seq_dark_sweep_checkbox.isEnabled() and pulses.seq_dark_sweep_depth_slider.isEnabled()
    assert not pulses.seq_dark_sweep_desaturate_slider.isEnabled()
    assert "no saturation" in pulses.seq_dark_sweep_desaturate_slider.toolTip()
    assert "Beat Sync White" in pulses.seq_strobe_checkbox.toolTip()
    # Its own per-beat dark pulses (on its Color Mapping page) step aside while the sequencer places them...
    cmt = _color_mapping(window, qapp, "beat_sync_white")
    assert not cmt.bsw_dark_prob_slider.isEnabled() and cmt.bsw_dark_seq_note.isVisibleTo(cmt)
    pulses = _effects(window, qapp, "beat_sync_white").pulses
    pulses.seq_enabled_checkbox.setChecked(False)
    # ...and are back without it, while the shared Dark pulses look is then unused here.
    assert not pulses.beat_dark_depth_slider.isEnabled()
    cmt = _color_mapping(window, qapp, "beat_sync_white")
    assert cmt.bsw_dark_prob_slider.isEnabled() and not cmt.bsw_dark_seq_note.isVisibleTo(cmt)
    # Another mode gets the sequencer's white settings back.
    pulses = _effects(window, qapp, "beat_sync_white").pulses
    pulses.seq_enabled_checkbox.setChecked(True)
    pulses = _effects(window, qapp, "color_steps").pulses
    assert pulses.seq_white_combo.isEnabled() and pulses.beat_white_pulse_enabled_checkbox.isEnabled()
    assert pulses.seq_dark_sweep_checkbox.isEnabled() and pulses.beat_dark_desaturate_slider.isEnabled()


def test_beat_sync_white_detector_greys_out_on_the_shared_clock(window, qapp):
    cmt = _color_mapping(window, qapp, "beat_sync_white")
    assert window.controller.config.rhythm.shared_clock
    assert not cmt.bsw_sensitivity_slider.isEnabled()
    _effects(window, qapp, "beat_sync_white").rhythm.rhythm_shared_checkbox.setChecked(False)
    cmt = _color_mapping(window, qapp)  # catches up with the Rhythm box when it's shown
    assert cmt.bsw_sensitivity_slider.isEnabled()


def test_hits_per_change_replaces_the_every_n_beats_choices(window, qapp):
    config = window.controller.config
    cmt = _color_mapping(window, qapp, "beat_sync_white")
    assert not hasattr(cmt, "bsw_temp_every_combo") and not hasattr(cmt, "beat_hue_every_combo")
    cmt.bsw_temp_hits_slider._spin.setValue(4.0)
    assert config.color_mapping.beat_sync_white.temp_change_hits == 4.0
    cmt.beat_hue_hits_slider._spin.setValue(2.0)
    assert config.color_mapping.beat_sync.hue_change_hits == 2.0
    again = AppConfig.from_dict(config.to_dict()).color_mapping
    assert again.beat_sync_white.temp_change_hits == 4.0 and again.beat_sync.hue_change_hits == 2.0
    assert cmt.bsw_temp_hits_slider.isEnabled() and cmt.beat_hue_hits_slider.isEnabled()


def test_the_color_mapping_tab_is_as_tall_as_the_mode_page_shown(window, qapp):
    """A short mode page doesn't get the tallest page's height (a long empty
    space above the Global box)."""
    cmt = _color_mapping(window, qapp, "beat_sync")  # (its sections start closed)
    short, short_hfw = cmt.sub_tabs.sizeHint().height(), cmt.sub_tabs.heightForWidth(900)
    cmt = _color_mapping(window, qapp, "peak_flash")
    tall, tall_hfw = cmt.sub_tabs.sizeHint().height(), cmt.sub_tabs.heightForWidth(900)
    assert short < tall - 300 and short_hfw < tall_hfw - 300  # (the latter for the word-wrapped notes)
    cmt = _color_mapping(window, qapp, "beat_sync")
    assert cmt.sub_tabs.sizeHint().height() == short and cmt.sub_tabs.heightForWidth(900) == short_hfw
    # The Global box follows right under the page, not under the tallest page's height.
    qapp.processEvents()
    assert cmt.sub_tabs.height() <= short_hfw


def test_the_blocks_survive_a_preset_load(window, qapp):
    _effects(window, qapp, "peak_flash")
    window.controller.replace_config_settings()  # (a preset load rebuilds the settings tabs)
    qapp.processEvents()
    qapp.sendPostedEvents(None, 0)
    qapp.processEvents()
    effects = _effects(window, qapp, "band_colors")
    assert window.tabs.tabText(3) == "Global Effects"
    assert effects.pulses.seq_enabled_checkbox.isEnabled() and effects.pulses.isVisible()
    assert effects.rhythm.isVisible() and effects.overlays.isVisible()


def test_the_strobes_color_flow_shows_with_the_color_switch_and_sets_the_config(window, qapp):
    pulses = _effects(window, qapp, "beat_sync").pulses
    sq = window.controller.config.sequencer
    pulses.seq_strobe_color_checkbox.setChecked(False)  # (on in the fresh-install look)
    assert pulses.seq_strobe_flow_box.isHidden()  # only for a colour strobe
    pulses.seq_strobe_color_checkbox.setChecked(True)
    assert not pulses.seq_strobe_flow_box.isHidden()
    pulses.seq_strobe_flow_combo.setCurrentText("jump")
    assert sq.strobe_color_flow == "jump" and pulses.seq_strobe_flow_beat_box.isHidden()
    pulses.seq_strobe_flow_combo.setCurrentText("beat")
    assert sq.strobe_color_flow == "beat" and not pulses.seq_strobe_flow_beat_box.isHidden()
    combo = pulses.seq_strobe_color_beats_combo
    combo.setCurrentIndex(combo.findData(0.5))
    pulses.seq_strobe_color_glide_slider._spin.setValue(0.0)  # as the user would
    pulses.seq_strobe_color_start_combo.setCurrentText("first")
    assert (sq.strobe_color_beats, sq.strobe_color_glide, sq.strobe_color_start) == (0.5, 0.0, "first")
    pulses.seq_strobe_flow_combo.setCurrentText("jump")
    assert sq.strobe_color_flow == "jump" and pulses.seq_strobe_flow_beat_box.isHidden()
    pulses.seq_strobe_color_checkbox.setChecked(False)
    assert pulses.seq_strobe_flow_box.isHidden()


def test_the_strobe_accents_show_their_sliders_and_set_the_config(window, qapp):
    pulses = _effects(window, qapp, "beat_sync").pulses
    sq = window.controller.config.sequencer
    pulses.seq_strobe_accents_combo.setCurrentText("off")  # (meter in the fresh-install look)
    assert sq.strobe_accents == "off" and pulses.seq_strobe_accent_box.isHidden()
    pulses.seq_strobe_accents_combo.setCurrentText("groove")
    assert sq.strobe_accents == "groove" and not pulses.seq_strobe_accent_box.isHidden()
    pulses.seq_strobe_accent_brightness_slider._spin.setValue(0.9)
    pulses.seq_strobe_accent_length_slider._spin.setValue(0.25)
    assert (sq.strobe_accent_brightness, sq.strobe_accent_length) == (0.9, 0.25)
    pulses.seq_strobe_accents_combo.setCurrentText("off")
    assert sq.strobe_accents == "off" and pulses.seq_strobe_accent_box.isHidden()


def test_the_strobes_color_switch_shows_its_palette_and_sets_the_config(window, qapp):
    pulses = _effects(window, qapp, "beat_sync").pulses
    sq = window.controller.config.sequencer
    for checkbox, editor, flag, palette in (
        (pulses.seq_strobe_color_checkbox, pulses.seq_strobe_palette, "strobe_color", "strobe_palette"),
        (pulses.seq_flash_strobe_color_checkbox, pulses.seq_flash_strobe_palette,
         "flash_strobe_color", "flash_strobe_palette"),
    ):
        checkbox.setChecked(False)  # (both on in the fresh-install look)
        assert not getattr(sq, flag) and editor.isHidden()
        checkbox.setChecked(True)
        assert getattr(sq, flag) and not editor.isHidden()
        editor.set_colors(["#00ff00", "#ff00ff"], notify=True)
        assert getattr(sq, palette) == ["#00ff00", "#ff00ff"]
        checkbox.setChecked(False)
        assert not getattr(sq, flag) and editor.isHidden()


def test_walk_through_alternate_and_its_rotators_warning(window, qapp, monkeypatch):
    """'alternate' is offered and saved; with it Rotating is checked against
    both the groups and the Chase positions the white walks by turns."""
    from airam_lights.config.schema import PerLampEffect

    lamps = ["a", "b", "c", "d"]
    config = window.controller.config
    for i, dev in enumerate(lamps):
        config.per_lamp_effects[dev] = PerLampEffect(device_id=dev, chase_order=i, effect_group=i % 2)
    monkeypatch.setattr(window.controller.lamp_manager, "selected_device_ids", lambda: list(lamps))
    pulses = _effects(window, qapp, "beat_sync").pulses
    pulses.seq_enabled_checkbox.setChecked(True)
    combo = pulses.seq_walk_positions_combo
    assert combo.findText("alternate") >= 0
    combo.setCurrentText("alternate")
    rotators = pulses.seq_group_rotators_combo
    rotators.setCurrentIndex(rotators.findData(0))  # 'same as Rotating'
    qapp.processEvents()
    assert config.sequencer.walk_positions == "alternate"
    config.color_mapping.beat_sync.white_pulse_rotators = 2  # covers both groups, not the 4 Chase positions
    pulses._show_rotators_warning(True, True)
    assert "2 Group Switch groups" in pulses.beat_white_rotators_note.text()
    config.color_mapping.beat_sync.white_pulse_rotators = 1
    pulses._show_rotators_warning(True, True)
    assert pulses.beat_white_rotators_note.text() == ""


def test_rotating_in_groups_is_its_own_setting(window, qapp, monkeypatch):
    lamps = ["a", "b", "c", "d"]
    config = window.controller.config
    from airam_lights.config.schema import PerLampEffect

    for i, dev in enumerate(lamps):
        config.per_lamp_effects[dev] = PerLampEffect(device_id=dev, chase_order=i, effect_group=i % 2)
    monkeypatch.setattr(window.controller.lamp_manager, "selected_device_ids", lambda: list(lamps))
    pulses = _effects(window, qapp, "beat_sync").pulses
    pulses.seq_enabled_checkbox.setChecked(True)
    pulses.seq_walk_combo.setCurrentText("forward")
    pulses.seq_walk_positions_combo.setCurrentText("alternate")
    combo = pulses.seq_group_rotators_combo
    assert combo.itemData(0) == 0 and combo.itemText(0) == "same as Rotating"
    combo.setCurrentIndex(combo.findData(0))
    qapp.processEvents()
    assert config.sequencer.group_rotators == 0
    combo.setCurrentIndex(combo.findData(1))
    qapp.processEvents()
    assert config.sequencer.group_rotators == 1
    assert combo.isEnabled()
    # Rotating 2 covers both groups, but the groups rotate by their own 1: no warning...
    config.color_mapping.beat_sync.white_pulse_rotators = 2
    pulses._show_rotators_warning(True, True)
    assert pulses.beat_white_rotators_note.text() == ""
    # ...while 'Rotating in groups' 2 would.
    config.sequencer.group_rotators = 2
    pulses._show_rotators_warning(True, True)
    assert "Rotating in groups 2 with 2 Group Switch groups" in pulses.beat_white_rotators_note.text()
    # Walking only the Chase order: nothing for it to do.
    pulses.seq_walk_positions_combo.setCurrentText("chase_order")
    qapp.processEvents()
    assert not combo.isEnabled()
