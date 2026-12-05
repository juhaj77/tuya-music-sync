"""Global Effects tab: what every colour mode shares, in three tinted blocks.

1. Beat clock - the Rhythm box, first since everything else here can follow
   it (ui/tabs/rhythm_panel.py).
2. Chase & Group Switch - the overlays on top of the colour mode
   (ui/tabs/overlays_panel.py).
3. Pulses & sequencer - the Dark and White pulses and the Pulse sequencer
   with its strobes and sweeps (ui/tabs/pulses_panel.py).

What the active colour mode doesn't use is greyed out, with the reason. The
mode is picked on the Visualizer tab and the lamp transitions on the Color
Mapping tab, so the blocks catch up whenever this tab is shown.

Each feature's header has a live dot left of its switch (widgets/
activity_dot.py): what it's doing right now, read from the engine
(engine/activity.py) on a timer that runs only while the tab is shown."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

from ...engine import activity
from ...engine.activity import ActivityMonitor
from ..controller import AppController
from ..widgets.block import Block
from ..widgets.section import CollapsibleSection, section_of
from .overlays_panel import OverlaysPanel
from .pulses_panel import MODE_NAMES, PulsesPanel
from .rhythm_panel import RhythmPanel

_ACTIVITY_MS = 33  # the live dots' refresh: smooth enough for the beat flash, ~30 a second

# What each live dot shows (engine/activity.py), as its tooltip.
_DOT_TIPS = {
    activity.CLOCK: "Live: flashes on every beat of the shared clock, brightest on the bar's first beat - teal "
    "while it follows the beat, amber on 'flow', violet on 'free' (the fallbacks). Grey: the show is stopped.",
    activity.CHASE: "Live: the colour of the lamps the Chase highlight is on, pulsing each time it moves on.",
    activity.GROUP_SWITCH: "Live: the colour of the active group's lamps, pulsing each time the group switches.",
    activity.DARK: "Live: goes black inside a ring of the show's colour while a dark pulse dips the lamps.",
    activity.WHITE: "Live: lights up with each white flash, warm or cool as the flash is, as bright as it is.",
    activity.SEQUENCER: "Live: whatever the sequencer is playing right now - a white flash, a dark pulse, the "
    "strobe or a sweep.",
    activity.STROBE: "Live: the burst's flashes as they go, in their colours (white or the colour strobe's).",
    activity.FLASH_STROBE: "Live: the flash strobe's flashes as they go, in their colours.",
    activity.COLOR_SWEEP: "Live: the sweep's colour while it runs round the lamps, pulsing from lamp to lamp.",
    activity.DARK_SWEEP: "Live: goes black inside a ring of the show's colour while the dark spot runs round.",
}
_DOT_LEGEND = (
    "\n\nAn empty ring: switched off or not used now. Grey: on, but the show is stopped. A faint colour: "
    "on and waiting - the colour it showed last."
)

_PULSES_TEXT = (
    "Dark and white pulses, and the Pulse sequencer that places them on the beat grid with strobes and "
    "sweeps - one set of settings for every colour mode."
)


class GlobalEffectsTab(QWidget):
    def __init__(self, controller: AppController, parent=None):
        super().__init__(parent)
        self.controller = controller

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        inner = QWidget()
        scroll.setWidget(inner)
        root = QVBoxLayout(inner)
        root.setSpacing(12)

        self.rhythm = RhythmPanel(controller)
        self.clock_block = Block(
            "Beat clock",
            "The tempo, beats and bars that Beat Sync, Chase and Group Switch on 'clock', and the Pulse "
            "sequencer all go by.",
            tint="clock",
        )
        self.clock_block.content_layout().addWidget(self.rhythm)
        root.addWidget(self.clock_block)

        self.overlays = OverlaysPanel(controller)
        self.overlays_block = Block(
            "Chase & Group Switch",
            "Overlays on top of the colour mode: a highlight travelling round the lamps, or one lamp group "
            "at a time.",
            tint="overlays",
        )
        self.overlays_block.content_layout().addWidget(self.overlays)
        root.addWidget(self.overlays_block)

        self.pulses = PulsesPanel(controller)
        self.pulses_block = Block("Pulses & sequencer", _PULSES_TEXT, tint="pulses")
        self.pulses_block.content_layout().addWidget(self.pulses)
        root.addWidget(self.pulses_block)
        root.addStretch(1)

        # Lock to tempo and 'follow the shared clock' decide whether the sequencer can run.
        self.rhythm.changed.connect(self.pulses.update_states)
        self.update_states()

        # The live dots, left of each feature's switch.
        p = self.pulses
        sections = {
            activity.CLOCK: self.rhythm.section,
            activity.CHASE: section_of(self.overlays.chase_enabled_checkbox),
            activity.GROUP_SWITCH: section_of(self.overlays.gs_enabled_checkbox),
            activity.DARK: section_of(p.beat_dark_enabled_checkbox),
            activity.WHITE: section_of(p.beat_white_pulse_enabled_checkbox),
            activity.SEQUENCER: section_of(p.seq_enabled_checkbox),
            activity.STROBE: section_of(p.seq_strobe_checkbox),
            activity.FLASH_STROBE: section_of(p.seq_flash_strobe_checkbox),
            activity.COLOR_SWEEP: section_of(p.seq_sweep_checkbox),
            activity.DARK_SWEEP: section_of(p.seq_dark_sweep_checkbox),
        }
        self.activity_sections: "dict[str, CollapsibleSection]" = {}
        for key, section in sections.items():
            if section is not None:
                section.add_activity_dot(_DOT_TIPS[key] + _DOT_LEGEND)
                self.activity_sections[key] = section
        self._activity = ActivityMonitor(controller.engine)
        self._activity_timer = QTimer(self)
        self._activity_timer.setInterval(_ACTIVITY_MS)
        self._activity_timer.timeout.connect(self.refresh_activity)
        self.refresh_activity()

    def refresh_activity(self) -> None:
        """Shows on each feature's dot what it's doing right now."""
        states = self._activity.read()
        for key, section in self.activity_sections.items():
            dot, toggle = section.activity, section.toggle
            if toggle is not None and not (toggle.isChecked() and toggle.isEnabled()):
                dot.set_off()
                continue
            state = states.get(key, activity.IDLE)
            if not self.controller.engine.running:
                dot.set_standby()
            elif not state.live:
                dot.set_off()
            else:
                dot.set_live(state.rgb, state.level, state.dark)

    def update_states(self) -> None:
        self.overlays.update_states()
        self.pulses.update_states()
        mode = self.controller.config.color_mapping.mode
        self.pulses_block.set_description(
            f"{_PULSES_TEXT} Shown for the active colour mode, {MODE_NAMES.get(mode, mode)} (picked on the "
            "Visualizer tab)."
        )

    def showEvent(self, event) -> None:
        # The colour mode and the lamp transitions are picked on other tabs - catch up with them here.
        super().showEvent(event)
        self.update_states()
        self.refresh_activity()
        self._activity_timer.start()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._activity_timer.stop()
