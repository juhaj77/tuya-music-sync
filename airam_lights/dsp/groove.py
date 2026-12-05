"""Where in the bar the music hits - the groove of the last few bars, per
16th note - for the strobe's "groove" accents (PulseSequencerConfig.
strobe_accents): its flashes then follow the music's own rhythm, bright
and long where the kick, the snare or the hats land, faint between.

Each tick gets the clock position and the level of a few bands (see
VisualizationEngine: bass, mids, highs). A hit is a band jumping up from
the tick before, each band counted alike (so a hi-hat weighs as much as a
kick, not drowned by the bass); the strongest jump within each 16th is
that 16th's hit. Every 16th of the bar keeps a running average of its hits
over the bars (the last bar counting about a third), so a steady pattern
stands out and a one-off doesn't take over. When the clock's grid jumps
(its bar start re-estimated), what was learnt moves along with it.
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence

STEPS_PER_BEAT = 4  # 16ths
_KEEP = 0.35  # each new bar's hit counts this much into a 16th's average (~3 bars to settle)
_CONTRAST = 2.0  # weights squared: the main hits stand out from the busy-ness between them


class GrooveMemory:
    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._steps_per_bar = 0
        self._slots: List[float] = []
        self._learnt = 0  # 16ths heard since the start (a whole bar's worth before weights() answers)
        self._step: Optional[int] = None  # the 16th being heard now (counted from the clock's start)
        self._peak = 0.0  # its strongest hit so far
        self._position: Optional[float] = None  # the last tick's
        self._prev: Optional[Sequence[float]] = None

    def update(self, position: Optional[float], bands: Sequence[float], steps_per_bar: int) -> None:
        """One tick: `position` the music's place on the clock (beats from
        a bar start, None without a locked clock), `bands` the levels of a
        few bands now (0..1 each), `steps_per_bar` 16ths in a bar."""
        rise = 0.0
        if self._prev is not None and len(self._prev) == len(bands):
            rise = sum(max(0.0, now - before) for now, before in zip(bands, self._prev))
        self._prev = tuple(bands)
        if position is None:
            self._step = self._position = None
            return
        last, self._position = self._position, position
        steps_per_bar = max(1, int(steps_per_bar))
        if steps_per_bar != self._steps_per_bar:
            self._steps_per_bar = steps_per_bar
            self._slots = [0.0] * steps_per_bar
            self._learnt = 0
            self._step = None
        step = int(math.floor(position * STEPS_PER_BEAT + 0.5))  # the nearest 16th
        if last is not None and not 0.0 <= position - last <= 1.0:
            # The grid jumped (the bar start re-estimated): the music that was
            # at each 16th is now that many 16ths along - move what was learnt too.
            shift = int(round((position - last) * STEPS_PER_BEAT)) % steps_per_bar
            self._slots = self._slots[-shift:] + self._slots[:-shift] if shift else self._slots
            self._step = None
        if self._step is None:
            self._step, self._peak = step, rise
            return
        if step == self._step:
            self._peak = max(self._peak, rise)
            return
        k = self._step % steps_per_bar  # the 16th just over: into its average
        self._slots[k] += _KEEP * (self._peak - self._slots[k])
        self._learnt += 1
        self._step, self._peak = step, rise

    def weights(self) -> Optional[List[float]]:
        """Per 16th of the bar (0 = the bar's first), how hard the music hits
        there, 0..1: the strongest 1, the weakest 0, squared in between so
        the main hits stand out. None until a whole bar has been heard
        (since the start, or since the grid jumped), or while every 16th is
        alike (no rhythm to follow)."""
        if not self._slots or self._learnt < self._steps_per_bar:
            return None
        lo, hi = min(self._slots), max(self._slots)
        if hi - lo < 1e-4:
            return None
        return [((s - lo) / (hi - lo)) ** _CONTRAST for s in self._slots]
