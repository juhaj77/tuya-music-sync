"""Ties audio capture, DSP, color mapping, and lamp control together.

Deliberately split into two independent ticks, driven by two independently
configurable rates (see config.schema.AudioConfig.analysis_update_hz and
config.schema.NetworkConfig.visual_update_hz):

- `tick_analysis()`: pulls the latest audio window and computes one FFT
  frame. Cheap (a 2048-point real FFT is sub-millisecond), mode-agnostic.
- `tick_visual()`: reads the latest FFT frame, extracts whatever
  bands/features the current color mode needs, applies attack/release
  smoothing, runs the color mapping and the overlays (Chase, Group Switch,
  the pulse sequencer's pulses - in every color mode, see _tick_sequencer),
  and finally hands the per-lamp target colors to the LampManager.

The LampManager's own per-lamp worker threads then independently rate-limit
actual network sends to `lamp_command_rate_hz` and drop unchanged updates -
so this class never needs to know or care about lamp command pacing.

Both ticks are cheap enough to run on Qt's own timer/event loop without
blocking the UI; the only actually blocking work (LAN sockets) happens on
the LampManager's dedicated worker threads.
"""
from __future__ import annotations

import collections
import logging
import math
import random
import threading
import time
from typing import Deque, Dict, Optional, Set, Tuple


from ..audio.capture import AudioCapture
from ..color.mapping import ColorMappingEngine
from ..color.models import COLOR_STROBE_WAVE_FLOOR, Color, StrobeBurst, WhiteTarget, clip, lerp, strobe_wave_level
from ..config.schema import INSTANT_TRANSITIONS, AppConfig
from ..diagnostics.metrics import RateCounter
from ..dsp.bands import band_energy, spectral_centroid_hz
from ..dsp.beat_clock import BeatClock, ClockBeat
from ..dsp.beat_detector import BeatDetector
from ..effects.chase import (
    ChaseAnimator,
    GroupSwitchAnimator,
    get_chase_group_dwell_weights,
    get_chase_groups,
    get_group_switch_groups,
    spread_positions,
)
from ..dsp.fft_engine import FFTEngine, SpectrumFrame
from ..dsp.groove import GrooveMemory
from ..effects.band_colors import BandColorsState, BandColorTracker, band_edges
from ..effects.color_steps import ColorStepsState, ColorStepTracker
from ..effects.hit_wave import HitWave, WaveColor
from ..effects.realtime import RealtimeFrame, RealtimeLayer, gradient_at, hex_to_rgb, palette_at, palette_steps_at
from ..effects.pulse_sequencer import (
    STEPS_PER_BEAT,
    LoudnessTracker,
    PulseEvent,
    PulseSequencer,
    accent_strobe,
    dynamic_sweep_hue,
    light_share,
    metric_weight,
    phrase_progress,
    pulse_envelope,
    strobe_accent_weights,
    strobe_plan,
    strobe_steps,
    sweep_width_spots,
)
from ..dsp.smoothing import AttackReleaseSmoother, HueSmoother
from ..dsp.hits import FLASH_MIN as HIT_FLASH_MIN, HitTracker, flash_level
from ..dsp.hue_step import SOURCES as HUE_STEP_SOURCES, HueStepSignals
from ..dsp.pitch import PitchTracker
from ..dsp.spectral_features import FeatureFrame, SpectralFeatures
from ..lamps.manager import LampManager
from .rules import clock_in_use, sequencer_dark_only, sequencer_enabled_for

logger = logging.getLogger("airam_lights.engine")

# Below this, a dark/white pulse's smoothed amount is considered to have
# finished fading back out - both (a) a true-white pulse's device reverts to
# normal RGB sends, and (b) either pulse becomes eligible to trigger again
# on a future beat. The underlying smoother only asymptotically approaches
# 0 and never quite reaches it, so without a floor a lamp could stay parked
# in a permanent, imperceptibly-dim WHITE work_mode forever, and/or a new
# pulse could never be considered "fully faded" enough to allow retriggering.
_WHITE_PULSE_EPSILON = 0.02

# Absolute safety ceiling on continuous true-white time, independent of any
# single pulse's own duration/probability/cooldown settings. On a dense/fast
# track, individually-short pulses can still chain closely enough that the
# GLOBAL "white active" state stays true almost continuously for stretches -
# each pulse is legitimately short, but a lamp whose own worker thread is
# rate-limited/backed off (e.g. from an earlier unrelated send failure) can
# consistently miss the brief RGB gaps between chained pulses and never
# actually get a turn to send the "back to RGB" command, which looks
# indistinguishable from being stuck. If continuous true-white time exceeds
# this, the engine forces a real break - not just one skipped tick, but a
# guaranteed minimum RGB-only window (_WHITE_FORCED_GAP_S) long enough that
# even a lamp backed off to the worst case (16x its base send interval) gets
# at least one real chance to see and send the reverted color.
_WHITE_MAX_CONTINUOUS_S = 1.5
_WHITE_FORCED_GAP_S = 1.0
# A run of chained pulses has brief natural gaps between individual pulses
# (the per-pulse cooldown in _tick_beat_sync_mode). Only a gap LONGER than
# this counts as the chain having genuinely ended for _WHITE_MAX_CONTINUOUS_S
# accounting purposes - otherwise those brief gaps would keep resetting the
# continuous-time tracker before it could ever reach the ceiling, defeating
# the whole point of it.
_WHITE_CHAIN_GAP_TOLERANCE_S = 0.3
# The same ceiling, tracked per lamp for the pulse sequencer (whose flashes
# walk between lamp groups, so the installation as a whole can be "white
# somewhere" continuously while each single lamp gets plenty of RGB time).
# A shorter tolerance: one lamp's RGB gap between two of its own flashes is
# already a real chance for its worker to send the reverted color.
_SEQ_WHITE_GAP_TOLERANCE_S = 0.15
# A small setup (1-2 lamps, or no walk positions so every flash lands on every
# lamp): the sequencer's white flash would take over the whole show, so it's
# shortened by this, at most one a bar, and only while the music hits (see
# _small_setup_white_allowed).
_SMALL_SETUP_WHITE_LENGTH = 0.5
# On 1-2 lamps a Chase / Group Switch highlight is half the show or all of it:
# its brightness boost lifts the level between flashes to this at most, so the
# pulse still shows (bigger setups: the full boost, see chase._boost).
_SMALL_SETUP_MAX_BOOSTED = 0.6
_SMALL_SETUP_LAMPS = 2

# Note tracking (see _tick_music_signals): ~170 ms at 48 kHz, ~5.9 Hz per
# bin, and a harmonic/percussive split over the last 5 ticks (~170 ms at 30 Hz).
_PITCH_FFT_SIZE = 8192
_PITCH_HARMONIC_FRAMES = 5

# The Real Time tab's Strobe pad plays for as long as it's held - but never
# longer than this in one go (a pad left latched by mistake).
_REALTIME_STROBE_MAX_S = 20.0


def _dip(color: Color, keep: float, desaturate: float) -> Color:
    """`color` dimmed to `keep` (0..1) of its brightness, with its
    saturation lowered by the share `desaturate` (0..1) at the same time -
    the dip of a dark pulse or the dark sweep (dark_pulse_desaturate /
    dark_sweep_desaturate scaled by how deep into the dip it is)."""
    if desaturate <= 0.0:
        return Color(color.r * keep, color.g * keep, color.b * keep)
    hue, saturation, value = color.to_hsv()
    return Color.from_hsv(hue, saturation * (1.0 - clip(desaturate)), value * keep)


class VisualizationEngine:
    def __init__(self, config: AppConfig, audio: AudioCapture, lamp_manager: LampManager):
        self.config = config
        self.audio = audio
        self.lamp_manager = lamp_manager

        self.fft = FFTEngine(audio.samplerate, config.audio.fft_size)
        self.color_engine = ColorMappingEngine(config.color_mapping)

        self._band_colors = BandColorTracker()
        self.latest_band_colors = BandColorsState()  # for display: the bands' activity, the chord turn
        self._color_steps = ColorStepTracker()
        self.latest_color_steps = ColorStepsState()  # for display: the charge, the last step

        bs = config.color_mapping.beat_sync
        self._beat_detector = BeatDetector(
            sensitivity=bs.sensitivity, min_interval_ms=bs.min_interval_ms, min_energy=bs.min_energy
        )
        self._beat_target_hue = random.uniform(0.0, 360.0)
        self._beat_hue_cursor = self._beat_target_hue
        self._hue_smoother_beat = HueSmoother(bs.hue_attack_ms, initial=self._beat_target_hue)
        self._smoother_beat_value = AttackReleaseSmoother(bs.brightness_attack_ms, bs.brightness_release_ms)
        # glide_hue with timing "decay": the same flash envelope, normalized to
        # 1 (on the beat) .. 0 (fully decayed), drives how far the hue has
        # glided toward the next color.
        self._smoother_beat_glide = AttackReleaseSmoother(bs.brightness_attack_ms, bs.brightness_release_ms)
        self._beat_upcoming_hue: Optional[float] = None  # hue_mode "random": the next color, picked in advance
        # Both pulse smoothers track a 0..1 "how deep into the pulse are we"
        # fraction, not the underlying brightness/saturation value directly -
        # entering a pulse is always a rise toward 1 and leaving it always a
        # fall back toward 0, regardless of which way the underlying value
        # itself happens to be moving, so each pulse's attack_ms/release_ms
        # map onto attack/release exactly the way their names suggest.
        # (An earlier version fed white_pulse_attack_ms/release_ms straight
        # into a smoother tracking saturation itself - that smoother picks
        # attack vs. release based on whether the target is numerically
        # rising or falling, which for the default, non-inverted pulse
        # (desaturating DOWN toward white) is backwards: release_ms ended up
        # controlling the snap INTO the pulse, attack_ms the recovery OUT of
        # it - the opposite of what the labels and tooltips promise.)
        self._smoother_beat_dark = AttackReleaseSmoother(bs.dark_pulse_attack_ms, bs.dark_pulse_release_ms)
        self._smoother_beat_white = AttackReleaseSmoother(bs.white_pulse_attack_ms, bs.white_pulse_release_ms)
        self._beat_dark_until: Optional[float] = None  # set while a dark-pulse pause is pending/active
        self._beat_white_pulse_until: Optional[float] = None  # set while a white-pulse hold is pending/active
        # Warm (0.0) vs cool (1.0) for the CURRENT true-white flash - rolled
        # fresh once per new flash (see white_pulse_cool_ratio), then held
        # for that flash's whole duration, exactly like _beat_target_hue is
        # for RGB hue - so it varies beat to beat instead of always looking
        # the same, without flickering mid-flash.
        self._beat_white_pulse_temp = 1.0
        # The per-beat flash's: its end temperature when it's a hybrid, and when it started.
        self._beat_white_pulse_temp_end: Optional[float] = None
        self._beat_white_pulse_started = 0.0
        # Last tick's smoothed white-pulse amount (see _smoother_beat_white
        # above and the comment on white_ready in _tick_beat_sync_mode) - a
        # new true-white flash may only START once the previous one has
        # actually faded back out below _WHITE_PULSE_EPSILON, not merely
        # once _beat_white_pulse_until goes back to None.
        self._last_white_amount = 0.0
        # See _WHITE_MAX_CONTINUOUS_S/_WHITE_FORCED_GAP_S/
        # _WHITE_CHAIN_GAP_TOLERANCE_S above.
        self._white_continuous_since: Optional[float] = None
        self._white_last_active_at: Optional[float] = None
        self._white_forced_gap_until: Optional[float] = None
        self.last_beat_time: Optional[float] = None

        pf = config.color_mapping.peak_flash
        self._peak_detector = BeatDetector(
            sensitivity=pf.sensitivity, min_interval_ms=pf.min_interval_ms, min_energy=pf.min_energy
        )
        self._hue_drift_deg = random.uniform(0.0, 360.0)
        self._hue_smoother_peak = HueSmoother(pf.hue_flow_ms, initial=self._hue_drift_deg)
        self._white_smoother = AttackReleaseSmoother(pf.white_attack_ms, pf.white_release_ms)
        self._loudness_smoother = AttackReleaseSmoother(pf.loudness_smoothing_ms, pf.loudness_smoothing_ms)
        self._flash_value_smoother = AttackReleaseSmoother(pf.flash_attack_ms, pf.flash_release_ms)
        self._hue_random_offset = 0.0  # persistent, only changes on a qualifying peak (see randomness)
        self.last_peak_time: Optional[float] = None

        bsw = config.color_mapping.beat_sync_white
        self._beat_detector_white = BeatDetector(
            sensitivity=bsw.sensitivity, min_interval_ms=bsw.min_interval_ms, min_energy=bsw.min_energy
        )
        self._beat_white_target_temp = random.uniform(bsw.temp_min, bsw.temp_max)
        # Temp snap speed both ways: toward warm as fast as toward cool (with
        # only an attack time a change toward warm took the smoother's 300 ms
        # default release - it lagged well behind the beat).
        self._temp_smoother_beat_white = AttackReleaseSmoother(
            bsw.temp_attack_ms, bsw.temp_attack_ms, initial=self._beat_white_target_temp
        )
        self._smoother_beat_white_value = AttackReleaseSmoother(bsw.brightness_attack_ms, bsw.brightness_release_ms)
        self._beat_white_dark_until: Optional[float] = None
        self.last_beat_time_white: Optional[float] = None
        # A temperature change the hits have earned (temp_change_hits), like
        # Beat Sync's hue: decided on the hit, used on the flash that follows
        # it; and how hard that flash is (see dsp.hits).
        self._bsw_temp_due = True
        self._bsw_flash_strength = 1.0

        self._chase_animator = ChaseAnimator(config.chase)
        self._group_switch_animator = GroupSwitchAnimator(config.group_switch)

        # The Real Time tab's layer (effects/realtime.py): what the operator
        # plays by hand, laid over the finished show as the last step of
        # every tick (_apply_realtime) - and by itself while the show is
        # stopped (tick_realtime_idle). It reads no setting of the show and
        # changes none.
        self.realtime = RealtimeLayer(config.realtime)
        self._realtime_strobe: Optional[StrobeBurst] = None  # the Strobe pad's burst while it's held
        self._realtime_strobe_lamps: list = []
        self._realtime_lit: Set[str] = set()  # the lamps the layer lit while the show is stopped
        self._realtime_idle_at: Optional[float] = None

        # Shared beat clock (see config.schema.RhythmConfig): ticked once per
        # visual tick, only while something actually follows it, and read by
        # every layer that opts in - so they all react to the same beats.
        self._beat_clock = BeatClock()
        self._apply_rhythm_settings()
        self._clock_beat = ClockBeat()
        self._clock_energy = 0.0
        self.clock_active = False
        # Spectral flux + harmonic/percussive split, for the clock's fallback
        # tiers (music without a kick to lock onto).
        self._spectral_features = SpectralFeatures()
        self.latest_features = FeatureFrame()
        # Music-driven color (dsp.hue_step): Chase's and Group Switch's hue
        # step (ChaseEffectConfig/GroupSwitchEffectConfig.hue_step_source) and
        # Beat Sync's spectrum hue
        # (BeatSyncModeConfig.spectrum_source), ticked once per visual tick in
        # _tick_music_signals while either uses it. The note tracking gets its
        # own long FFT window (bass notes need the frequency resolution) and
        # its own, shorter harmonic/percussive split (a new note must show up
        # within a fraction of a second).
        self._hue_step_signals = HueStepSignals()
        self._music_signals_active = False
        self.latest_pitch = None  # PitchState while the note tracking runs, for display
        self._beat_target_x: Optional[float] = None  # Beat Sync spectrum: 0..1 behind the current beat hue
        self._spectrum_glide_dir = 1.0  # Beat Sync spectrum: which way the glide heads this beat
        self.beat_hue_step_now: Optional[float] = None  # Beat Sync step mode: the last music-driven step, for display
        self._pitch_fft: Optional[FFTEngine] = None
        self._pitch_features = SpectralFeatures(harmonic_frames=_PITCH_HARMONIC_FRAMES)
        self._pitch_tracker = PitchTracker()
        self.hue_step_status: Optional[dict] = None  # for display, while Chase's music-driven step runs
        self.group_hue_step_status: Optional[dict] = None  # the same for Group Switch
        # Beat Sync and Beat Sync White flash on the hits, not on every beat,
        # and change colour once the hits add up (see dsp.hits) - public for
        # display. The hue change is decided on the hit, then used on the
        # (possibly dark-pulse-delayed) flash that follows it.
        self.hits = HitTracker()
        self._beat_hue_due = True
        self._beat_flash_strength = 1.0
        # A hit held back by a dark pulse: it flashes when the pulse ends (a
        # dark pulse with no hit under it - the sequencer's on a quiet beat,
        # say - just dips and comes back, no flash).
        self._flash_pending = False
        # Flashes since the hue last changed, and when it did: the hue glide
        # spreads over the gap between changes instead of starting over on
        # each flash (see _hue_glide_progress).
        self._glide_beats_done = 0
        self._hue_changed_at: Optional[float] = None
        self._beat_wave = HitWave()  # Across the lamps: what has reached each Chase position
        self._last_hit_at = -1e9  # the last hit Beat Sync flashed (see _small_setup_white_allowed)

        # Pulse sequencer (see effects/pulse_sequencer.py and _tick_sequencer):
        # per-lamp white flash state, since its flashes walk between groups
        # and overlap. Its dark pulses share Beat Sync's dark pulse state
        # (_beat_dark_until, _smoother_beat_dark) in every mode.
        self._sequencer = PulseSequencer(config.sequencer)
        self._sequencing = False
        self._mode: Optional[str] = None  # the colour mode of the last tick (see _leave_mode)
        # The hue the lamps show (before the overlays), for the color sweep's
        # "dynamic" colour - None while there's no clear one.
        self._show_hue: Optional[float] = None
        # The positions the sequencer's white walk can step through, by layout
        # ("groups", "chase_order" - pulse_sequencer.WALK_LAYOUTS): only the
        # one walk_positions picks, both while it alternates them.
        self._seq_walks: Dict[str, list] = {}
        self._seq_white_until: Dict[str, float] = {}
        self._seq_white_started: Dict[str, float] = {}
        self._seq_white_temp: Dict[str, float] = {}
        # A hybrid flash's temperature at its end (see white_pulse_hybrid_chance) - absent = fixed.
        self._seq_white_temp_end: Dict[str, float] = {}
        self._seq_white_hold: Dict[str, float] = {}
        self._seq_white_attack: Dict[str, float] = {}
        self._seq_white_release: Dict[str, float] = {}
        self._seq_white_curve: Dict[str, str] = {}  # the release curve of each lamp's current flash
        self._small_white_at = -1e9  # a small setup's last sequencer white flash
        self._seq_white_brightness: Dict[str, float] = {}
        self._seq_continuous_since: Dict[str, float] = {}
        self._seq_last_active: Dict[str, float] = {}
        self._seq_forced_gap_until: Dict[str, float] = {}
        # The sequencer's strobe (see _start_strobe): the clock position its
        # events are timed against, the burst the lamps are playing (None
        # once it's over) and the last one's rate, for display.
        self._seq_position: Optional[float] = None
        # Per lamp mid white flash: how far into it (see _under_white).
        self._under_white_fraction: Dict[str, float] = {}
        self._strobe_burst: Optional[StrobeBurst] = None
        # Where a colour strobe's "beat" colour flow left off, in palette
        # steps (see _strobe_colors) - the next burst picks up from there.
        self._strobe_color_steps = 0.0
        # Where in the bar the music hits, for the strobe's "groove" accents.
        self._groove = GrooveMemory()
        # Flash strobes (PulseSequencerConfig.flash_strobe_enabled) still
        # playing, per lamp - for the preview, and so no white flash lands
        # on a lamp in the middle of one.
        self._lamp_strobes: Dict[str, StrobeBurst] = {}
        # The sequencer's color sweep running now (see _apply_color_sweep):
        # its start on the clock (beats), length in beats and the last step
        # of it lit so far - None when there's none.
        self._color_sweep: Optional[dict] = None
        self._last_sweep_hue: Optional[float] = None  # for color_sweep_color "dynamic"
        # The dark sweep running now (the same shape, see _apply_dark_sweep),
        # and per lamp how dark it has that lamp, smoothed on the dark sweep's
        # attack/release - kept after the sweep is over until every lamp is back.
        self._dark_sweep: Optional[dict] = None
        self._dark_sweep_amounts: Dict[str, AttackReleaseSmoother] = {}
        # The pulses the sequencer played lately (see _log_seq_event), newest
        # last - for the info panel.
        self.seq_events: Deque[dict] = collections.deque(maxlen=256)
        self.last_strobe: Optional[dict] = None
        self._perf_now = 0.0  # time.perf_counter() of the current visual tick
        self._white_targets_preselected = False
        # white_pulse_temp_mode "alternate" / "loudness" state.
        self._white_temp_alternate = False
        self._loudness = LoudnessTracker()

        self.running = False
        self._raw_lock = threading.Lock()
        self._raw_frame: Optional[SpectrumFrame] = None
        self._last_visual_time: Optional[float] = None

        self.rate_counter_analysis = RateCounter()
        self.rate_counter_visual = RateCounter()

        # Latest results, read by the UI for display purposes only.
        self.latest_frame: Optional[SpectrumFrame] = None
        self.latest_band3_levels: Dict[str, float] = {}
        self.latest_lamp_colors: Dict[str, Color] = {}
        self.latest_lamp_white_targets: Dict[str, WhiteTarget] = {}  # actual DP targets for beat_sync_white mode
        # Populated by _tick_beat_sync_mode only, for lamps currently mid
        # true-white flash (see BeatSyncModeConfig's white pulse settings) -
        # reset to {} at the top of every tick_visual() so a stale entry can
        # never survive into a tick where the mode has since changed.
        self._beat_sync_white_targets: Dict[str, WhiteTarget] = {}
        # Lamps the current true-white flash was restricted to (see
        # BeatSyncModeConfig.white_pulse_target) - captured on the flash's
        # first tick and held until it ends, so a chase stepping on mid-flash
        # doesn't turn it into a burst of white on/off commands.
        self._white_pulse_lamps: Optional[Set[str]] = None
        self._white_rotate_index = -1  # white_pulse_target "rotate": the flash's own position in the Chase order

    # -- configuration -----------------------------------------------------------

    def apply_config(self, config: AppConfig) -> None:
        self.config = config
        self.color_engine.update_config(config.color_mapping)
        self.realtime.config = config.realtime
        self._apply_smoothing_settings()

    def _apply_smoothing_settings(self) -> None:
        sm = self.config.color_mapping.smoothing
        bs = self.config.color_mapping.beat_sync
        self._beat_detector.sensitivity = bs.sensitivity
        self._beat_detector.min_interval_ms = bs.min_interval_ms
        self._beat_detector.min_energy = bs.min_energy
        self._hue_smoother_beat.time_constant_ms = bs.hue_attack_ms
        self._smoother_beat_value.attack_ms = bs.brightness_attack_ms
        self._smoother_beat_value.release_ms = bs.brightness_release_ms
        self._smoother_beat_glide.attack_ms = bs.brightness_attack_ms
        self._smoother_beat_glide.release_ms = bs.brightness_release_ms
        self._smoother_beat_dark.attack_ms = bs.dark_pulse_attack_ms
        self._smoother_beat_dark.release_ms = bs.dark_pulse_release_ms
        self._smoother_beat_white.attack_ms = bs.white_pulse_attack_ms
        self._smoother_beat_white.release_ms = bs.white_pulse_release_ms

        pf = self.config.color_mapping.peak_flash
        self._peak_detector.sensitivity = pf.sensitivity
        self._peak_detector.min_interval_ms = pf.min_interval_ms
        self._peak_detector.min_energy = pf.min_energy
        self._hue_smoother_peak.time_constant_ms = pf.hue_flow_ms
        self._white_smoother.attack_ms = pf.white_attack_ms
        self._white_smoother.release_ms = pf.white_release_ms
        self._loudness_smoother.attack_ms = pf.loudness_smoothing_ms
        self._loudness_smoother.release_ms = pf.loudness_smoothing_ms
        self._flash_value_smoother.attack_ms = pf.flash_attack_ms
        self._flash_value_smoother.release_ms = pf.flash_release_ms

        bsw = self.config.color_mapping.beat_sync_white
        self._beat_detector_white.sensitivity = bsw.sensitivity
        self._beat_detector_white.min_interval_ms = bsw.min_interval_ms
        self._beat_detector_white.min_energy = bsw.min_energy
        self._temp_smoother_beat_white.attack_ms = bsw.temp_attack_ms
        self._temp_smoother_beat_white.release_ms = bsw.temp_attack_ms
        self._smoother_beat_white_value.attack_ms = bsw.brightness_attack_ms
        self._smoother_beat_white_value.release_ms = bsw.brightness_release_ms

        self._chase_animator.update_config(self.config.chase)
        self._group_switch_animator.update_config(self.config.group_switch)
        self._apply_rhythm_settings()
        self._sequencer.update_config(self.config.sequencer)

        self.lamp_manager.set_network_config(self.config.network, sm.min_change_threshold)

    def _apply_rhythm_settings(self) -> None:
        rh = self.config.rhythm
        clock = self._beat_clock
        clock.sensitivity = rh.sensitivity
        clock.min_interval_ms = rh.min_interval_ms
        clock.min_energy = rh.min_energy
        clock.tempo_lock = rh.tempo_lock
        clock.lead_ms = rh.lead_ms
        clock.beats_per_bar = rh.beats_per_bar
        clock.accent_ratio = rh.accent_ratio
        clock.coast_bars = rh.coast_bars
        clock.fallback = rh.fallback

    @property
    def sequencer_status(self) -> Optional[dict]:
        """Phrase position and loudness level while the pulse sequencer runs, for display.
        white_pattern is None in Beat Sync White, which takes only its dark pulses and dark sweeps."""
        mode = self.config.color_mapping.mode
        if not self._sequencing or not self.running or not sequencer_enabled_for(self.config, mode):
            return None
        dark_only = sequencer_dark_only(mode)
        return {
            "phrase_bar": self._sequencer.phrase_bar,
            "phrase_bars": self.config.sequencer.phrase_bars,
            "level": self._sequencer.level,
            "intensity": self._sequencer.intensity,
            "white_pattern": None if dark_only else self._sequencer.white_pattern_now,
            "dark_patterns": self._sequencer.dark_patterns_now,
            "walk": self._sequencer.walk_now,  # what the white walk steps through in this phrase
            "strobe": self.last_strobe if self.config.sequencer.strobe_enabled and not dark_only else None,
        }

    @property
    def seq_position(self) -> Optional[float]:
        """The clock position (beats from a bar start) the sequencer works
        against now - None while it isn't running or the clock isn't locked."""
        return self._seq_position if self.sequencer_status is not None else None

    @property
    def latest_clock_beat(self) -> ClockBeat:
        """Latest shared beat clock state, for display (tempo, lock, bar position)."""
        return self._clock_beat

    def start(self) -> None:
        self.running = True
        self._last_visual_time = None
        logger.info("Visualization engine started (mode=%s)", self.config.color_mapping.mode)

    def stop(self) -> None:
        self.running = False
        logger.info("Visualization engine stopped")

    # -- fast tick: audio -> FFT only -----------------------------------------------

    def tick_analysis(self) -> None:
        if not self.running or not self.audio.has_data():
            return
        samples = self.audio.read_latest(self.config.audio.fft_size)
        self.fft.set_samplerate(self.audio.samplerate)
        frame = self.fft.compute(samples)
        with self._raw_lock:
            self._raw_frame = frame
        self.latest_frame = frame
        self.rate_counter_analysis.tick()

    # -- slower tick: bands -> smoothing -> color -> lamps ----------------------------

    def tick_visual(self) -> None:
        if not self.running:
            return
        with self._raw_lock:
            frame = self._raw_frame
        if frame is None:
            return

        now = time.perf_counter()
        dt = now - self._last_visual_time if self._last_visual_time else 1.0 / max(self.config.network.visual_update_hz, 1.0)
        self._last_visual_time = now
        self._perf_now = now
        self.rate_counter_visual.tick()
        wall_now = time.time()

        selected_ids = self.lamp_manager.selected_device_ids()
        if not selected_ids:
            self.latest_lamp_colors = {}
            return

        mode = self.config.color_mapping.mode
        if mode != self._mode:
            if self._mode is not None:
                self._leave_mode(self._mode, mode)
            self._mode = mode
        # Set again by _tick_beat_sync_mode / _apply_pulses (the lamps mid white flash this tick).
        self._beat_sync_white_targets = {}
        self._under_white_fraction = {}
        self._white_targets_preselected = False
        self._tick_beat_clock(frame, wall_now, mode)
        self._tick_music_signals(frame, dt, mode)
        self.hue_step_status = self.group_hue_step_status = None  # set again by an overlay that runs
        self._tick_sequencer(frame, dt, wall_now, selected_ids, mode)

        if mode == "beat_sync_white":
            # A different physical DP (brightness+temp, work_mode='white')
            # than every other mode (RGB colour DP) - handled as its own
            # branch with its own push path. The RGB Chase overlay doesn't
            # apply here (it operates on hue/saturation, meaningless for a
            # white-balance value); WhiteChaseAnimator is a separate effect
            # used by the standalone manual app instead.
            self._white_pulse_lamps = None
            white_targets, preview_colors = self._tick_beat_sync_white_mode(frame, dt, wall_now, selected_ids)
            # The sequencer's dark sweep dims the white (a color sweep has nothing to colour here).
            for lamp, keep in self._dark_sweep_keep(selected_ids, dt).items():
                if lamp in white_targets:
                    target = white_targets[lamp]
                    white_targets[lamp] = WhiteTarget(target.brightness * keep, target.temp, target.under)
                    preview_colors[lamp] = white_targets[lamp].to_preview_color()
            rgb_colors = self._apply_realtime_on_white(white_targets, preview_colors, now, dt)
            self.latest_lamp_white_targets = white_targets
            self.latest_lamp_colors = preview_colors  # UI-swatch approximation only
            if rgb_colors:
                self.lamp_manager.push_colors(rgb_colors)
            if white_targets:
                self.lamp_manager.push_white_targets(white_targets)
            return

        colors: Dict[str, Color] = {}

        if mode == "band_colors":
            colors = self._tick_band_colors_mode(frame, dt, wall_now, selected_ids)
        elif mode == "color_steps":
            colors = self._tick_color_steps_mode(frame, dt, wall_now, selected_ids)
        elif mode == "beat_sync":
            colors = self._tick_beat_sync_mode(frame, dt, wall_now, selected_ids)
        elif mode == "peak_flash":
            colors = self._tick_peak_flash_mode(frame, dt, wall_now, selected_ids)
        else:
            logger.warning("Unknown color mapping mode '%s'", mode)

        if mode != "beat_sync":
            # Beat Sync shows the sequencer's pulses itself (they interact with its beat flash).
            self._show_hue = self._clear_hue(colors)
            self._apply_pulses(colors, dt, wall_now)

        if colors and self.config.chase.enabled:
            colors = self._apply_chase_overlay(colors, frame, dt, wall_now, selected_ids)

        if colors and self.config.group_switch.enabled:
            colors = self._apply_group_switch_overlay(colors, frame, dt, wall_now, selected_ids)

        # The sequencer's sweeps (every colour mode but Beat Sync White) and the Test buttons'.
        swept = self._apply_color_sweep(colors, selected_ids) if colors else set()
        darkened = self._apply_dark_sweep(colors, selected_ids, dt) if colors else {}

        if self._beat_sync_white_targets and (
            self.config.chase.enabled or self.config.group_switch.enabled or swept or darkened
        ):
            self._recolor_under_white(colors, swept, darkened)
        self._restrict_white_targets_to_moving_lamps(selected_ids)
        if colors:
            self._apply_realtime(colors, now, dt)  # the operator's hands, over everything

        if self._beat_sync_white_targets:
            # Some lamps are mid true-white flash this tick (Beat Sync mode
            # only) - split them out so each lamp gets exactly one command
            # this tick, never both a colour and a white target (the worker
            # mailbox would just have the second call clobber the first).
            rgb_colors = {k: v for k, v in colors.items() if k not in self._beat_sync_white_targets}
            self.latest_lamp_colors = {
                **rgb_colors,
                **{k: t.to_preview_color() for k, t in self._beat_sync_white_targets.items()},
            }
            self.latest_lamp_white_targets = dict(self._beat_sync_white_targets)
            if rgb_colors:
                self.lamp_manager.push_colors(rgb_colors)
            self.lamp_manager.push_white_targets(self._beat_sync_white_targets)
        else:
            self.latest_lamp_colors = colors
            self.latest_lamp_white_targets = {}
            if colors:
                self.lamp_manager.push_colors(colors)
        self._preview_strobe(now)

    # -- Real Time: the operator's layer over the finished show ------------------------------
    #
    # The tools, looks and pads are in effects/realtime.py (RealtimeLayer);
    # here it's laid over the tick's colours and fitted to the lamps' white
    # LEDs, which the layer only knows as a level per lamp.

    def realtime_beat_period(self) -> Optional[float]:
        """The tempo the Real Time layer goes by - None while the beat clock
        isn't running or locked (then it plays as if at 120 BPM)."""
        if self.running and self.clock_active and self._beat_clock.locked:
            return self._beat_clock.period_s
        return None

    def _realtime_clock(self) -> "Tuple[Optional[float], Optional[float]]":
        """(tempo, position in beats) for the Real Time layer - (None, None) without a locked clock."""
        period = self.realtime_beat_period()
        return period, (self._beat_clock.position(time.time()) if period else None)

    def _realtime_idle(self, now: float) -> bool:
        """True while nothing is being played on the Real Time tab - the
        layer is only told where the beat is, for the first pad pressed."""
        layer = self.realtime
        if layer.active:
            return False
        layer.sync_clock(now, *self._realtime_clock())
        return True

    def _realtime_frame(
        self, colors: Dict[str, Color], now: float, dt: float, show_running: bool = True
    ) -> RealtimeFrame:
        layer = self.realtime
        effects = self.config.per_lamp_effects
        layer.ensure_positions(
            list(colors), {lamp: effects[lamp].chase_order for lamp in colors if lamp in effects}
        )
        period, beats = self._realtime_clock()
        # (With the other transitions a white flash is a slow switch of the bulb's work mode
        # and back - not something to do several times a second for a glint.)
        layer.instant_white = self.config.network.lamp_transitions in INSTANT_TRANSITIONS
        return layer.apply(
            colors, now, dt, beat_period=period, beats=beats,
            master=self.config.color_mapping.brightness, show_running=show_running,
        )

    def _realtime_white(self, lamp: str, level: float, temp: float, under: Optional[Color]) -> WhiteTarget:
        """The layer's white on a lamp (the White look, the Blinder pad), with
        the lamp's true-white multiplier; `under`: the colour to keep showing
        with it (dropped with "legacy" lamp transitions, which can't)."""
        effect = self.config.per_lamp_effects.get(lamp)
        mult = effect.white_pulse_brightness_mult if effect is not None else 1.0
        if self.config.network.lamp_transitions == "legacy":
            under = None
        return WhiteTarget(level * mult, temp, under).clamped()

    def _apply_realtime(self, colors: Dict[str, Color], now: float, dt: float) -> None:
        """Lays the Real Time layer over the tick's finished `colors`, in
        place - after the mode, the overlays and the sweeps, so what the
        operator does always shows. Where the layer covers a lamp mid white
        flash, the flash dims by as much and the colour under it becomes the
        layer's (a lamp blacked out stays dark through a flash); the layer's
        own white (the White look, the Blinder) takes the white LEDs unless a
        strobe has them."""
        if self._realtime_idle(now):
            return
        frame = self._realtime_frame(colors, now, dt)
        targets = self._beat_sync_white_targets
        for lamp, covered in frame.coverage.items():
            target = targets.get(lamp)
            if target is None:
                continue
            if target.under is None:
                # "legacy" transitions: a bulb shows white or colour, never both.
                if covered >= 0.5:
                    del targets[lamp]
                continue
            brightness = target.brightness * (1.0 - covered)
            if brightness <= 0.01:
                del targets[lamp]
            else:
                targets[lamp] = WhiteTarget(brightness, target.temp, target.under.blend(colors[lamp], covered))
        if frame.whites and not self._strobe_running():
            for lamp, (level, temp) in frame.whites.items():
                white = self._realtime_white(lamp, level, temp, colors.get(lamp))
                existing = targets.get(lamp)
                if existing is None or existing.brightness < white.brightness:
                    targets[lamp] = white

    def _apply_realtime_on_white(
        self, white_targets: Dict[str, WhiteTarget], preview_colors: Dict[str, Color], now: float, dt: float
    ) -> Dict[str, Color]:
        """The Real Time layer in Beat Sync White, where the show is the
        lamps' white LEDs: where the layer covers a lamp, its white dims by
        as much and the layer's colour lights the RGB LEDs under it. Changes
        `white_targets` and `preview_colors` in place and returns the lamps to
        send as plain colours instead (fully covered ones - and with "legacy"
        transitions, where a bulb can't show both, the ones mostly covered)."""
        if self._realtime_idle(now):
            return {}
        shown = dict(preview_colors)
        frame = self._realtime_frame(shown, now, dt)
        legacy = self.config.network.lamp_transitions == "legacy"
        rgb_colors: Dict[str, Color] = {}
        for lamp, covered in frame.coverage.items():
            target = white_targets.get(lamp)
            if target is None:
                continue
            keep = 1.0 - covered
            show, final = preview_colors[lamp], shown[lamp]
            # The layer's own light: the result less what's left of the show's.
            own = Color(final.r - show.r * keep, final.g - show.g * keep, final.b - show.b * keep).clamped()
            if legacy:
                if covered >= 0.5:
                    del white_targets[lamp]
                    rgb_colors[lamp] = final
            elif target.brightness * keep <= 0.01:
                del white_targets[lamp]
                rgb_colors[lamp] = own
            else:
                white_targets[lamp] = WhiteTarget(target.brightness * keep, target.temp, own)
            preview_colors[lamp] = final
        for lamp, (level, temp) in frame.whites.items():
            if lamp not in preview_colors:
                continue
            white = self._realtime_white(lamp, level, temp, rgb_colors.get(lamp))
            existing = white_targets.get(lamp)
            if existing is None or existing.brightness < white.brightness:
                under = existing.under if existing is not None else white.under
                white_targets[lamp] = WhiteTarget(white.brightness, temp, under)
                rgb_colors.pop(lamp, None)
                preview_colors[lamp] = white_targets[lamp].to_preview_color()
        return rgb_colors

    def tick_realtime_idle(self) -> None:
        """While the show is stopped: the Real Time layer by itself, over
        darkness - so the tab can be played without music, and a lamp being
        moved on the stage lights up to show which one it is. Only the lamps
        the layer touches are sent anything, and one black when it lets go of
        them; the others keep whatever they show."""
        layer = self.realtime
        if self.running:
            self._realtime_idle_at = None
            return
        now = time.perf_counter()
        if not (layer.active or self._realtime_lit):
            self._realtime_idle_at = None
            layer.sync_clock(now, None, None)  # no show, no beat to snap to
            return
        selected_ids = self.lamp_manager.selected_device_ids()
        dt = now - self._realtime_idle_at if self._realtime_idle_at is not None else 1.0 / 30.0
        self._realtime_idle_at = now
        colors = {device_id: Color.black() for device_id in selected_ids}
        frame = self._realtime_frame(colors, now, dt, show_running=False)
        whites = {
            lamp: self._realtime_white(lamp, level, temp, colors[lamp])
            for lamp, (level, temp) in frame.whites.items() if lamp in colors
        }
        touched = set(frame.coverage) | set(whites)
        rgb_colors = {
            lamp: colors[lamp] for lamp in touched | self._realtime_lit if lamp in colors and lamp not in whites
        }
        self._realtime_lit = touched
        if rgb_colors:
            self.lamp_manager.push_colors(rgb_colors)
        if whites:
            self.lamp_manager.push_white_targets(whites)

    def realtime_strobe(self, on: bool) -> str:
        """The Real Time tab's Strobe pad, pressed (`on`) or let go: cool-white
        flashes on every selected lamp for as long as it's held, played by the
        lamps' workers at the burst's own times like the sequencer's strobe
        (see _start_strobe) - on a subdivision of the beat while the clock is
        locked, at the pad's own rate otherwise, never faster than the lamp
        command rate allows. Works with the show stopped too. Returns a line
        saying what happened ("" when let go)."""
        if not on:
            burst, self._realtime_strobe = self._realtime_strobe, None
            if burst is not None:
                # An empty burst takes over from the one playing, before its next flash.
                stop = StrobeBurst(time.perf_counter(), burst.period_s, burst.on_s, 0, 0.0)
                self.lamp_manager.start_strobe(dict.fromkeys(self._realtime_strobe_lamps, stop))
                if self._strobe_burst is burst:
                    self._strobe_burst = None
            return ""
        net, rt = self.config.network, self.config.realtime
        if net.lamp_transitions not in INSTANT_TRANSITIONS:
            return (
                "Strobe not played: it needs Lamp transitions 'direct' or 'smooth' (Color Mapping tab, Global "
                "box). Color strobe works with any."
            )
        selected_ids = self.lamp_manager.selected_device_ids()
        if not selected_ids:
            return "Strobe not played: no lamps are selected."
        period = self.realtime_beat_period()
        plan = strobe_plan(period, 1.0, rt.strobe_hz, 0.5, net.lamp_command_rate_hz) if period else None
        delay = 0.03
        if plan is not None and period:
            _, flash_period, on_s = plan
            position = self._beat_clock.position(time.time())
            if position is not None:  # the first flash on the strobe's own grid
                step = flash_period / period
                delay = max(0.0, (math.ceil(position / step) * step - position) * period)
            note = f" - {round(period / flash_period)} to the beat"
        else:
            rate = max(1.0, min(rt.strobe_hz, 0.5 * net.lamp_command_rate_hz))
            flash_period, on_s = 1.0 / rate, 0.5 / rate
            note = ""
        flashes = max(2, int(_REALTIME_STROBE_MAX_S / flash_period))
        start = time.perf_counter() + delay
        bursts: Dict[str, StrobeBurst] = {}
        for device_id in selected_ids:
            effect = self.config.per_lamp_effects.get(device_id)
            mult = effect.white_pulse_brightness_mult if effect is not None else 1.0
            bursts[device_id] = StrobeBurst(start, flash_period, on_s, flashes, clip(rt.strobe_brightness * mult))
        self.lamp_manager.start_strobe(bursts)
        self._lamp_strobes.clear()  # the workers drop a flash strobe for this one
        self._realtime_strobe_lamps = list(selected_ids)
        self._strobe_burst = self._realtime_strobe = StrobeBurst(
            start, flash_period, on_s, flashes, clip(rt.strobe_brightness)
        )
        return f"Strobe: {1.0 / flash_period:.1f} flashes a second{note}."

    def _tick_beat_clock(self, frame: SpectrumFrame, wall_now: float, mode: str) -> None:
        rh = self.config.rhythm
        self.clock_active = clock_in_use(self.config, mode)
        if not self.clock_active:
            self._clock_beat = ClockBeat()
            return
        self._clock_energy = band_energy(frame, rh.detect_low_hz, rh.detect_high_hz)
        if rh.fallback and rh.tempo_lock:
            self.latest_features = self._spectral_features.update(frame)
            self._clock_beat = self._beat_clock.update(
                self._clock_energy,
                wall_now,
                flux=self.latest_features.flux,
                loudness=band_energy(frame, 20.0, 16000.0),
            )
        else:
            self.latest_features = FeatureFrame()
            self._clock_beat = self._beat_clock.update(self._clock_energy, wall_now)

    @staticmethod
    def _pulse_trigger_allows(trigger: str, clock: Optional[ClockBeat]) -> bool:
        """BeatSyncModeConfig.dark/white_pulse_trigger: which beats may roll a
        pulse's probability. Without the shared clock there's no accent/bar
        information, so every trigger behaves like "random"."""
        if clock is None:
            return True
        if trigger == "accent":
            return clock.is_accent
        if trigger == "downbeat":
            return clock.is_downbeat
        return True

    def _restrict_white_targets_to_moving_lamps(self, selected_ids) -> None:
        """Applies BeatSyncModeConfig.white_pulse_target: narrows this tick's
        true-white targets down to the lamps Chase's highlight / Group
        Switch's active group is on. Runs after the overlays have ticked, so
        it sees their current position."""
        if not self._beat_sync_white_targets or self._white_targets_preselected:
            self._white_pulse_lamps = None
            return
        target = self.config.color_mapping.beat_sync.white_pulse_target
        if self._white_pulse_lamps is None:
            lamps: Optional[Set[str]] = None
            if target == "chase" and self.config.chase.enabled:
                groups = get_chase_groups(self.config.per_lamp_effects, selected_ids)
                if len(groups) >= 2:
                    lamps = self._chase_animator.active_device_ids(groups)
            elif target == "group" and self.config.group_switch.enabled:
                groups = get_group_switch_groups(self.config.per_lamp_effects, selected_ids)
                if len(groups) >= 2:
                    lamps = self._group_switch_animator.active_device_ids(groups)
            elif target == "rotate":
                # Its own rotation through the Chase order: exactly one
                # position per flash, so it can't skip a lamp the way
                # following a fast-moving Chase highlight can.
                positions = get_chase_groups(self.config.per_lamp_effects, selected_ids)
                if len(positions) >= 2:
                    step = -1 if self.config.chase.reverse else 1
                    self._white_rotate_index = (self._white_rotate_index + step) % len(positions)
                    lamps = spread_positions(
                        positions, self._white_rotate_index, self.config.color_mapping.beat_sync.white_pulse_rotators
                    )
            # None = "all" (or the chosen effect has no highlight to follow)
            self._white_pulse_lamps = lamps if lamps is not None else set(self._beat_sync_white_targets)
        self._beat_sync_white_targets = {
            k: v for k, v in self._beat_sync_white_targets.items() if k in self._white_pulse_lamps
        }

    # -- per-mode implementations ---------------------------------------------------

    def _tick_band_colors_mode(self, frame: SpectrumFrame, dt: float, wall_now: float, selected_ids) -> Dict[str, Color]:
        """Bass, mids and treble each a colour, the lamps showing the band
        playing out the most - see effects/band_colors.py. With a chord turn
        the palette also turns with the music's note (the same "pitch"
        signal as Beat Sync's spectrum hue, see _tick_music_signals)."""
        cfg = self.config.color_mapping.band_colors
        levels = [band_energy(frame, low, high) for low, high in band_edges(cfg.bass_mid_hz, cfg.mid_treble_hz)]
        chord = None
        if cfg.chord_turn_deg > 0.0 and self._music_signals_active:
            chord = self._hue_step_signals.value("pitch", pitch_as="note")
        state = self._band_colors.update(levels, cfg, dt, chord)
        self.latest_band_colors = state
        self.latest_band3_levels = dict(state.activities)
        color = self.color_engine.compute_band_colors(state.hue, state.level, cfg)
        return {device_id: color for device_id in selected_ids}

    def _tick_color_steps_mode(self, frame: SpectrumFrame, dt: float, wall_now: float, selected_ids) -> Dict[str, Color]:
        """Peaks in the bands charge a hue step, the beat clock releases it and
        it rolls across the lamps along the Chase order - see
        effects/color_steps.py. Lamps outside the Chase order go with its first
        position (without one, every lamp shows the same)."""
        cfg = self.config.color_mapping.color_steps
        levels = [band_energy(frame, low, high) for low, high in band_edges(cfg.bass_mid_hz, cfg.mid_treble_hz)]
        groups = get_chase_groups(self.config.per_lamp_effects, selected_ids)
        state = self._color_steps.update(
            levels, cfg, dt, wall_now,
            position=self._beat_clock.position(wall_now),
            period_s=self._beat_clock.period_s,
            beats_per_bar=self.config.rhythm.beats_per_bar,
            positions=len(groups),
        )
        self.latest_color_steps = state
        self.latest_band3_levels = dict(state.charges)
        first = self.color_engine.compute_color_steps(state.hues[0], state.levels[0], cfg)
        colors = {device_id: first for device_id in selected_ids}
        for i, group in enumerate(groups):
            color = self.color_engine.compute_color_steps(state.hues[i], state.levels[i], cfg)
            for device_id in group:
                colors[device_id] = color
        return colors

    def _tick_beat_sync_mode(self, frame: SpectrumFrame, dt: float, wall_now: float, selected_ids) -> Dict[str, Color]:
        """On every hit: flash a fully-saturated hue, as bright as the hit is
        hard - a fresh hue once the hits add up to hue_change_hits. Between
        hits: hold the hue and let brightness decay toward a dim baseline (a
        classic percussive attack/decay envelope) - this is what makes the
        rhythm visually obvious, unlike the smoothly continuous blending the
        other modes use. The beats time the flashes, but a beat without a hit
        doesn't flash (see dsp.hits), so a quiet passage doesn't pulse.

        Optionally, a random subset of hits first get a brief "dark pulse"
        (a rhythm-synced pause toward black) before the flash actually
        happens - a real-time system can only react to a beat as it occurs,
        not anticipate one, so the pause always starts right on the trigger
        and the color flash is simply delayed until the pause ends.

        Independently, on that SAME beat, a white pulse can also be rolled
        (see white_pulse_* config) - briefly pushing saturation toward one
        extreme, a hi-hat/cymbal-style accent that snaps to near-white (or,
        inverted, to fully vivid) for an instant. Dark and white pulses each
        roll their own independent probability on every beat - deliberately
        simple: an earlier version tried to make them mutually exclusive by
        comparing their two configurable frequency bands (so a kick-like hit
        could only trigger dark, a hi-hat-like hit only white), but that
        comparison isn't reliable in practice - averaging a wide frequency
        band's level dilutes a sharp, narrow transient (a real kick's energy
        lives in a narrow ~40-100 Hz sliver, not evenly across a whole
        "0-6000 Hz" band) enough that it stopped firing reliably at all.
        Independent rolls trade "guaranteed never both on the same beat" for
        "always works"."""
        cfg = self.config.color_mapping.beat_sync

        clock = self._clock_beat if self.config.rhythm.shared_clock else None
        if clock is not None:
            raw_energy = self._clock_energy
            is_beat = clock.is_beat
        else:
            raw_energy = band_energy(frame, cfg.detect_low_hz, cfg.detect_high_hz)
            is_beat = self._beat_detector.update(raw_energy, wall_now)

        # Dark pulse only needs "not currently active" - it's a plain RGB
        # brightness multiplier, so even a fast chain of back-to-back pulses
        # is at worst a rapid strobe (arguably the point, at a high
        # probability), never a lamp stuck in some other physical state.
        # White pulse ALSO requires the previous one to have fully faded
        # below the epsilon (not just ended) before a new one can start -
        # that extra gate matters there specifically because
        # a white pulse briefly switches the lamp's real WHITE
        # work_mode on, and immediately re-triggering before the fade-out
        # finished was, in practice, keeping lamps pinned in that physical
        # mode almost continuously on fast/dense tracks (see
        # test_rapid_repeated_beats_do_not_extend_pulse_forever).
        dark_ready = self._beat_dark_until is None
        white_ready = self._beat_white_pulse_until is None and self._last_white_amount <= _WHITE_PULSE_EPSILON
        # With the pulse sequencer running (see _tick_sequencer - the clock
        # locked, so there's a grid to place pulses on) it decides every
        # pulse; the per-beat probability rolls below step aside.
        roll_pulses = not self._sequencing

        # The beats keep the timing; the music decides which of them flash,
        # how brightly, and when the hue changes (see dsp.hits).
        self.hits.sensitivity = cfg.hit_sensitivity
        self.hits.update(raw_energy, dt)
        strength = self.hits.flash_strength(is_beat)
        hit = strength >= HIT_FLASH_MIN

        flash_now = False
        if hit:
            self._beat_flash_strength = strength
            self._last_hit_at = wall_now
            # A change still waiting for its flash (held back by a dark pulse
            # this hit came in the middle of) isn't dropped by this hit.
            change = self.hits.count_flash(strength, cfg.hue_change_hits)
            self._beat_hue_due = self._beat_hue_due or change

            # Also gated on "not currently active" for dark, so a fixed-
            # duration pulse can never be extended/re-rolled mid-flight by a
            # later hit (see the class's docstring) - only whether/when the
            # NEXT one can start differs between dark and white, per above.
            if roll_pulses and dark_ready and (
                cfg.dark_pulse_enabled
                and cfg.dark_pulse_probability > 0.0
                and cfg.dark_pulse_duration_ms > 0.0
                and self._pulse_trigger_allows(cfg.dark_pulse_trigger, clock)
                and random.random() < cfg.dark_pulse_probability
            ):
                self._beat_dark_until = wall_now + cfg.dark_pulse_duration_ms / 1000.0
                self._flash_pending = True
            elif self._beat_dark_until is None:
                flash_now = True
            else:
                self._flash_pending = True

            if roll_pulses and white_ready and (
                cfg.white_pulse_enabled
                and cfg.white_pulse_probability > 0.0
                and cfg.white_pulse_duration_ms > 0.0
                and self._pulse_trigger_allows(cfg.white_pulse_trigger, clock)
                and random.random() < cfg.white_pulse_probability
            ):
                self._beat_white_pulse_until = wall_now + cfg.white_pulse_duration_ms / 1000.0
                # Warm vs cool for THIS flash, rolled once here (not per
                # tick) so it stays constant for the flash's whole duration.
                self._beat_white_pulse_temp = self._white_pulse_temp(cfg, clock)
                self._beat_white_pulse_temp, self._beat_white_pulse_temp_end = self._hybrid_temps(
                    cfg, self._beat_white_pulse_temp
                )
                self._beat_white_pulse_started = wall_now

        if self._beat_dark_until is not None and wall_now >= self._beat_dark_until:
            self._beat_dark_until = None
            flash_now, self._flash_pending = flash_now or self._flash_pending, False

        if self._beat_white_pulse_until is not None and wall_now >= self._beat_white_pulse_until:
            self._beat_white_pulse_until = None

        hue_changed = False
        if flash_now:
            if self._beat_hue_due:
                self._beat_target_hue = self._pick_next_beat_hue(cfg, frame)
                self._beat_hue_due = False
                self._glide_beats_done = 0
                self._hue_changed_at = wall_now
                hue_changed = True
            else:
                self._glide_beats_done += 1
            self.last_beat_time = wall_now

        in_dark_pulse = self._beat_dark_until is not None
        in_white_pulse = self._beat_white_pulse_until is not None
        target_value = cfg.sustain_brightness
        if flash_now:  # as bright as the hit is hard
            target_value += (cfg.flash_brightness - cfg.sustain_brightness) * flash_level(self._beat_flash_strength)
        value_s = self._smoother_beat_value.update(target_value, dt)
        if not cfg.fade_brightness:
            value_s = cfg.flash_brightness  # full strength all the time (dark pulses still dip it below)
        glide = self._smoother_beat_glide.update(1.0 if flash_now else 0.0, dt)
        target_hue = self._beat_target_hue
        if cfg.glide_hue:
            progress = self._hue_glide_progress(cfg, glide, wall_now, self._hue_changed_at, self._glide_beats_done)
            target_hue = self._glided_hue(cfg, self._beat_color(cfg), progress)
        hue_s = self._hue_smoother_beat.update(target_hue, dt)
        # Dark pulse is layered on top as an independent multiplicative dip,
        # smoothed on its own attack/release - not folded into target_value
        # above, since that would tie its timing to brightness_attack_ms/
        # release_ms instead of its own dark_pulse_attack_ms/release_ms.
        dark_amount = self._smoother_beat_dark.update(1.0 if in_dark_pulse else 0.0, dt)
        if dark_amount > 0.0:
            value_s = value_s * (1.0 - dark_amount * cfg.dark_pulse_depth)

        # Smoothed 0..1 "how deep into the white pulse are we" fraction (see
        # the comment on _smoother_beat_white above). It's used below (per
        # lamp) to switch that lamp's physical WHITE work_mode on for the
        # pulse. The RGB color is never desaturated for it: the white comes
        # from the white LEDs only, and the RGB LEDs keep all their (much
        # weaker) output for color - which is also what the lamp resumes to.
        white_amount = self._smoother_beat_white.update(1.0 if in_white_pulse else 0.0, dt)
        self._last_white_amount = white_amount
        # The dip can wash the colour out as it fades and bring it back with the light.
        saturation_s = cfg.saturation * (1.0 - clip(dark_amount * cfg.dark_pulse_desaturate))

        self.latest_band3_levels = {
            "beat_energy": raw_energy,
            "hue": hue_s,
            "value": value_s,
            "saturation": saturation_s,
            "beat": 1.0 if is_beat else 0.0,
            "hit": strength if hit else 0.0,
            "dark_pulse": 1.0 if in_dark_pulse else 0.0,
            "white_pulse": 1.0 if in_white_pulse else 0.0,
        }

        # Every selected lamp enters/exits the true white at exactly the same
        # wall-clock instant, using this tick's raw amount. The target itself is also deliberately CONSTANT while active, not
        # ramped by white_amount tick-by-tick - a real Tuya bulb needs two
        # separate DP writes per white-mode command (colourtemp + brightness,
        # see LampDevice.set_white()), so a smooth per-tick ramp multiplies
        # into a burst of commands to every selected lamp at once (they're
        # all synchronized, above) - in practice enough to overwhelm the
        # LAN/Wi-Fi and tinytuya's own per-socket state handling, which
        # showed up as brightness never quite reaching its peak and
        # inconsistent behavior between lamps. A constant target lets the
        # worker's existing min_change_threshold dedup collapse this down to
        # one real send on entry and one on exit (reverting to RGB), exactly
        # like every other beat-triggered event in this app already works.
        use_true_white_now = white_amount > _WHITE_PULSE_EPSILON

        # Absolute safety ceiling (see _WHITE_MAX_CONTINUOUS_S) - independent
        # of the individual-pulse cooldown logic above, which only guarantees
        # any ONE pulse can't be extended/re-triggered early; it does not
        # bound how long a CHAIN of separate short pulses can keep the
        # global "white active" state continuously true on a dense/fast
        # track. Forces a real, minimum-length RGB-only window
        # (_WHITE_FORCED_GAP_S) so every lamp - including one whose own
        # worker thread is currently rate-limited/backed off - gets at least
        # one real chance to see and send the reverted color, not just a
        # single engine tick's worth of gap that a slow worker could easily
        # never observe.
        if use_true_white_now:
            if self._white_forced_gap_until is not None and wall_now < self._white_forced_gap_until:
                use_true_white_now = False
            else:
                self._white_forced_gap_until = None
                # A brief gap between two chained pulses (the per-pulse
                # cooldown above) does NOT count as the chain having ended -
                # only a gap longer than _WHITE_CHAIN_GAP_TOLERANCE_S does.
                # Without this, that natural inter-pulse gap would reset
                # _white_continuous_since on every single pulse, so a long
                # chain of short pulses could never actually reach the
                # ceiling below.
                if (
                    self._white_continuous_since is None
                    or self._white_last_active_at is None
                    or (wall_now - self._white_last_active_at) > _WHITE_CHAIN_GAP_TOLERANCE_S
                ):
                    self._white_continuous_since = wall_now
                self._white_last_active_at = wall_now
                if wall_now - self._white_continuous_since > _WHITE_MAX_CONTINUOUS_S:
                    use_true_white_now = False
                    self._white_continuous_since = None
                    self._white_forced_gap_until = wall_now + _WHITE_FORCED_GAP_S

        # With instant lamp transitions (DP 28) the flash's brightness follows
        # the attack/release envelope - one command per step. With "legacy"
        # every white brightness change costs several commands (work_mode +
        # two DPs), so it stays one constant target there and the bulb's own
        # ~0.7 s fade softens it instead (see NetworkConfig.lamp_transitions).
        shaped = self.config.network.lamp_transitions != "legacy"
        shared_white_target = (
            WhiteTarget(
                brightness=cfg.white_pulse_white_brightness * (white_amount if shaped else 1.0),
                # (The per-beat flash's own envelope is smoothed, not shaped: its
                # attack/duration/release with an ease_out tail are close to it.)
                temp=self._glide_temp(
                    self._beat_white_pulse_temp, self._beat_white_pulse_temp_end, wall_now - self._beat_white_pulse_started,
                    (cfg.white_pulse_attack_ms / 1000.0, cfg.white_pulse_duration_ms / 1000.0,
                     cfg.white_pulse_release_ms / 1000.0, "ease_out"),
                ),
            ).clamped()
            if use_true_white_now
            else None
        )

        room_color = self.color_engine.compute_beat_sync(hue_s, saturation_s, clip(value_s))
        lamp_hues = self._tick_beat_wave(cfg, selected_ids, flash_now, hue_changed, glide, hue_s, dt, wall_now)
        colors: Dict[str, Color] = {}
        white_targets: Dict[str, WhiteTarget] = {}
        for device_id in selected_ids:
            effect = self.config.per_lamp_effects.get(device_id)
            color = room_color
            if device_id in lamp_hues:
                color = self.color_engine.compute_beat_sync(lamp_hues[device_id], saturation_s, clip(value_s))
            colors[device_id] = color

            white_mult = effect.white_pulse_brightness_mult if effect is not None else 1.0
            if self._sequencing and self._seq_white_active(device_id, wall_now):
                white_targets[device_id] = self._seq_white_target(device_id, color, wall_now, cfg)
            elif shared_white_target is not None:
                white_targets[device_id] = WhiteTarget(
                    brightness=shared_white_target.brightness * white_mult,
                    temp=shared_white_target.temp,
                    under=self._under_white(color, white_amount, device_id),
                ).clamped()
        if self._strobe_running():
            # The strobe has the white LEDs to itself while it runs (see
            # _start_strobe): no other white flash, nor its colour crossfade.
            white_targets = {}
        self._beat_sync_white_targets = white_targets
        self._white_targets_preselected = self._sequencing
        return colors

    def _tick_beat_wave(
        self, cfg, selected_ids, flash_now: bool, hue_changed: bool, decay_glide: float, hue_s: float, dt: float,
        wall_now: float,
    ) -> Dict[str, float]:
        """Across the lamps (effects/hit_wave.py): each lamp's own hue, along
        the Chase order (the other way with Chase's Reverse direction), the
        lamps outside it going with its first position. {} while they all show the room's
        hue: no order, or Wave length 1 with no Hue spread. Tracked even then,
        so turning the wave on starts from what the lamps show."""
        groups = get_chase_groups(self.config.per_lamp_effects, selected_ids)
        wave = self._beat_wave
        if len(groups) < 2:
            wave.reset()
            return {}
        current = self._beat_color(cfg)
        wave.resize(len(groups), current, hue_s, self._hue_changed_at, self._glide_beats_done)
        if flash_now:
            wave.flash(self._beat_flash_strength, cfg.wave_hits, current if hue_changed else None, wall_now)
        hues = []
        for place in wave.places:
            target = place.color.hue
            if cfg.glide_hue:
                # From the lamp's own colour and arrival: one the new colour
                # hasn't reached yet carries on with the last one's glide.
                progress = self._hue_glide_progress(cfg, decay_glide, wall_now, place.arrived_at, place.flashes)
                target = self._glided_hue(cfg, place.color, progress)
            place.hue.time_constant_ms = cfg.hue_attack_ms
            hues.append(place.hue.update(target, dt))
        if cfg.wave_hits <= 1.0 and cfg.spread_deg <= 0.0:
            return {}
        if self.config.chase.reverse:
            hues.reverse()
        n = len(hues)
        hues = [(hue + cfg.spread_deg * (i / (n - 1) - 0.5)) % 360.0 for i, hue in enumerate(hues)]
        lamp_hues = dict.fromkeys(selected_ids, hues[0])
        for hue, group in zip(hues, groups):
            lamp_hues.update(dict.fromkeys(group, hue))
        return lamp_hues

    def _under_white(self, color: Color, fraction: float, device_id: Optional[str] = None) -> Optional[Color]:
        """The colour kept under a white flash `fraction` (0..1) of the way in:
        a crossfade - the colour dims as the white swells and comes back as it
        fades, so the lamp never drops to dark in between. Only with instant
        transitions (DP 28 shows colour and white at once); with "legacy" the
        bulb's WHITE work_mode shows no colour at all.

        `device_id`: remembers the fraction for that lamp, so the colour can
        be redone once the overlays have had their say (_recolor_under_white)."""
        if self.config.network.lamp_transitions == "legacy":
            return None
        keep = 1.0 - clip(fraction)
        if device_id is not None:
            self._under_white_fraction[device_id] = fraction
        return Color(color.r * keep, color.g * keep, color.b * keep)

    def _recolor_under_white(
        self, colors: Dict[str, Color], swept: Set[str] = frozenset(), darkened: Optional[Dict[str, float]] = None
    ) -> None:
        """The colour under each white flash, taken from the lamp's FINAL
        colour. The flashes are set up before the Chase / Group Switch
        overlays run, from the colour the mode itself computed - so a lamp an
        overlay had recoloured (say, to the opposite hue) showed its
        un-overlaid colour for as long as a white flash lasted, and jumped
        back when it ended: a hue flicker on every flash, most visible in the
        long, dim tail of a phrase-start flash.

        `swept`: the lamps the color sweep lights this tick - its colour stays
        at full under the white instead of crossfading, so the sweep and a
        white flash show at once (the white doesn't cut the sweep).

        `darkened`: the lamps the dark sweep dims this tick and how much of
        their light it keeps (see _apply_dark_sweep) - their white dims with
        the colour, so the dark spot stays dark (not with "legacy" lamp
        transitions, where a white flash is one constant command)."""
        darkened = darkened or {}
        for device_id, target in list(self._beat_sync_white_targets.items()):
            fraction = self._under_white_fraction.get(device_id)
            if target.under is None or fraction is None or device_id not in colors:
                continue
            if device_id in swept:
                fraction = 0.0
            self._beat_sync_white_targets[device_id] = WhiteTarget(
                target.brightness * darkened.get(device_id, 1.0), target.temp,
                self._under_white(colors[device_id], fraction),
            )

    # -- pulse sequencer ------------------------------------------------------------------

    def _tick_sequencer(self, frame: SpectrumFrame, dt: float, wall_now: float, selected_ids, mode: str) -> None:
        """The pulse sequencer, the same in every colour mode (see
        engine.rules): it places the white flashes, dark pulses, strobes and
        color / dark sweeps on the shared beat clock's grid - Beat Sync White
        gets only the dark pulses and dark sweeps. Decided here, before the mode's own tick; each
        mode then shows them - Beat Sync in _tick_beat_sync_mode, Beat Sync
        White in _tick_beat_sync_white_mode, the others in _apply_pulses. It
        places nothing until the clock has locked: until then Beat Sync rolls
        its per-beat pulses and the other modes have none."""
        on = sequencer_enabled_for(self.config, mode)
        self._sequencing = on and self._clock_beat.locked
        if on:
            self._run_sequencer(frame, dt, wall_now, selected_ids, sequencer_dark_only(mode))
        else:
            # Starts afresh when it's back - a stale position would read as a
            # jump of the grid and move the timeline's old pulses to now.
            self._seq_position = None
        if self.config.color_mapping.beat_sync.white_pulse_temp_mode == "loudness":
            self._loudness.update(band_energy(frame, 20.0, 16000.0), wall_now, dt)

    def _apply_pulses(self, colors: Dict[str, Color], dt: float, wall_now: float) -> None:
        """The sequencer's pulses on a colour mode with no beat flash of its
        own (Peak Flash, Color Steps, Band Colors), in place: a dark
        pulse dips the mode's colour toward black - by Beat Sync's dark pulse
        depth, on its dark pulse attack/release, washing the colour out along
        the way by its desaturate - and a white flash lights
        the lamps' white LEDs over that colour, exactly as in Beat Sync (see
        _seq_white_target). Runs every tick, so a dip still fading when the
        sequencer stops eases back instead of jumping."""
        bs = self.config.color_mapping.beat_sync
        if self._beat_dark_until is not None and wall_now >= self._beat_dark_until:
            self._beat_dark_until = None
        dark_amount = self._smoother_beat_dark.update(1.0 if self._beat_dark_until is not None else 0.0, dt)
        if dark_amount > 1e-3:
            keep = 1.0 - clip(dark_amount * bs.dark_pulse_depth)
            for device_id, color in colors.items():
                colors[device_id] = _dip(color, keep, dark_amount * bs.dark_pulse_desaturate)
        white_targets: Dict[str, WhiteTarget] = {}
        if self._sequencing:
            for device_id, color in colors.items():
                if self._seq_white_active(device_id, wall_now):
                    white_targets[device_id] = self._seq_white_target(device_id, color, wall_now, bs)
        if self._strobe_running():
            white_targets = {}  # the strobe has the white LEDs to itself (as in Beat Sync)
        self._beat_sync_white_targets = white_targets
        self._white_targets_preselected = True  # the sequencer's walk picked the lamps

    def _seq_white_target(self, device_id: str, color: Color, wall_now: float, cfg) -> WhiteTarget:
        """What a lamp mid sequencer flash is sent: the flash's envelope
        (attack, hold, release along its curve) times its brightness and the
        lamp's true-white multiplier, at its warm/cool - gliding for a
        hybrid - with `color` crossfading under it (see _under_white). `cfg`:
        Beat Sync's settings, which hold the white pulse look."""
        effect = self.config.per_lamp_effects.get(device_id)
        white_mult = effect.white_pulse_brightness_mult if effect is not None else 1.0
        peak = self._seq_white_brightness.get(device_id, 1.0)
        level = self._seq_white_envelope(device_id, wall_now, cfg)
        return WhiteTarget(
            brightness=cfg.white_pulse_white_brightness * level * white_mult,
            temp=self._glide_temp(
                self._seq_white_temp.get(device_id, 1.0), self._seq_white_temp_end.get(device_id),
                wall_now - self._seq_white_started.get(device_id, wall_now),
                (self._seq_white_attack.get(device_id, 0.0), self._seq_white_hold.get(device_id, 0.0),
                 self._seq_white_release.get(device_id, 0.0), self._seq_white_curve.get(device_id, "linear")),
            ),
            under=self._under_white(color, level / peak if peak > 0.0 else 1.0, device_id),
        ).clamped()

    @staticmethod
    def _clear_hue(colors: Dict[str, Color]) -> Optional[float]:
        """The hue the lamps show (the first one's - before the overlays
        every lamp has the same colour, or in Color Steps a neighbouring
        one), or None when it's too pale or dark to have a clear one."""
        for color in colors.values():
            hue, saturation, value = color.to_hsv()
            return hue if saturation >= 0.25 and value >= 0.05 else None
        return None

    def _leave_mode(self, old: str, new: str) -> None:
        """On the first tick in a new colour mode: lets go of what only the old
        mode was showing, so none of it comes back stale later (Beat Sync's
        per-beat white flash, say, replaying when Beat Sync is picked again).
        The sequencer and its dark pulses carry on - they're shared."""
        if old == "beat_sync":
            self._beat_white_pulse_until = None
            self._smoother_beat_white.reset(0.0)
            self._last_white_amount = 0.0
            self._white_pulse_lamps = None
        elif old == "beat_sync_white":
            self._beat_white_dark_until = None
        if new == "band_colors":
            self._band_colors.reset()  # its bands' ranges start over from the music playing now
        elif new == "color_steps":
            self._color_steps.reset()  # likewise its peaks' and the charge
        elif new in ("beat_sync", "beat_sync_white"):
            self.hits.reset()  # likewise the hits' ranges and pattern
            self._beat_wave.reset()  # and the lamps start from the room's colour
        if sequencer_dark_only(new):  # no colour to sweep over in Beat Sync White (a dark sweep dims its white)
            self._end_sweep("_color_sweep", self._seq_position)

    def _run_sequencer(self, frame: SpectrumFrame, dt: float, wall_now: float, selected_ids, dark_only: bool) -> None:
        position = self._beat_clock.position(wall_now) if self._sequencing else None
        last = self._seq_position
        if position is not None and last is not None and not 0.0 <= position - last <= 1.0:
            # The grid jumped (bar start re-estimated): move the timeline's
            # pulses along, so they stay where they were in time.
            for entry in self.seq_events:
                entry["pos"] += position - last
        self._seq_position = position
        sq = self.config.sequencer
        if sq.strobe_enabled and sq.strobe_accents == "groove":
            self._learn_groove(frame, position)
        loudness = band_energy(frame, 20.0, 16000.0)
        walk = sq.walk_positions
        self._seq_walks = {}
        if walk in ("chase_order", "alternate"):
            self._seq_walks["chase_order"] = get_chase_groups(self.config.per_lamp_effects, selected_ids)
        if walk != "chase_order":
            self._seq_walks["groups"] = get_group_switch_groups(self.config.per_lamp_effects, selected_ids)
        events = self._sequencer.tick(
            position, loudness, wall_now, dt, {layout: len(lamps) for layout, lamps in self._seq_walks.items()},
            self.config.rhythm.beats_per_bar, dark_only=dark_only,
        )
        cfg = self.config.color_mapping.beat_sync  # the pulses' look, in every mode
        for event in events:
            if dark_only and event.kind not in ("dark", "dark_sweep"):
                continue
            self._apply_sequencer_event(event, cfg, wall_now, selected_ids)

    def _apply_sequencer_event(self, event: PulseEvent, cfg, wall_now: float, selected_ids) -> None:
        # The Dark pulses / White pulses switches (Beat Sync's settings) stay the master switches.
        if event.kind == "dark":
            if cfg.dark_pulse_enabled and self._beat_dark_until is None and cfg.dark_pulse_duration_ms > 0.0:
                self._beat_dark_until = wall_now + cfg.dark_pulse_duration_ms / 1000.0 * event.length
                self._log_seq_event(event, length=0.25 * event.length)
            return
        if event.kind in ("sweep", "dark_sweep"):
            if self._strobe_running():
                return  # (the clock re-estimated the bar start mid-strobe) - the strobe has the stage
            sweep = {"start": event.step / STEPS_PER_BEAT, "beats": event.length, "last": -1}
            if event.kind == "sweep":
                sweep["hue"] = self._next_sweep_hue()
                sweep["log"] = self._log_seq_event(event, length=event.length, hue=sweep["hue"])
                self._color_sweep = sweep
            else:
                sweep["log"] = self._log_seq_event(event, length=event.length)
                self._dark_sweep = sweep
            return
        if event.kind == "strobe":
            # Announced ahead of time (event.lead): it starts when the clock
            # reaches that position, so the burst sits on the beat grid.
            period = self._beat_clock.period_s
            if period and self._seq_position is not None and not self._strobe_running():
                delay = (event.step / STEPS_PER_BEAT + event.lead - self._seq_position) * period
                start_pos = event.step / STEPS_PER_BEAT + event.lead
                burst = self._start_strobe(event.length, delay, period, selected_ids, start_pos)
                if burst is not None:
                    entry = self._log_seq_event(
                        event, length=event.length, colors=burst.colors,
                        flash_period=burst.period_s / period, flash_on=burst.on_s / period,
                        levels=burst.levels,
                        flash_ons=tuple(t / period for t in burst.lengths) if burst.lengths else None,
                    )
                    self._cut_flash_strobes_at(entry["pos"])
            return
        if not cfg.white_pulse_enabled:
            return
        groups = self._seq_walks.get(event.walk, [])
        small = len(selected_ids) <= _SMALL_SETUP_LAMPS or len(groups) < 2
        if small and not self._small_setup_white_allowed(wall_now):
            return
        if event.group is not None and len(groups) >= 2:
            lamps = spread_positions(groups, event.group % len(groups), self._walk_rotators(event.walk, cfg))
        else:
            lamps = selected_ids
        # The flash's shape: the white pulse settings, scaled per flash by the
        # sequencer's pulse dynamics (all 1.0 when that's off).
        attack = cfg.white_pulse_attack_ms / 1000.0 * event.attack
        hold = cfg.white_pulse_duration_ms / 1000.0 * event.length * event.hold
        release = cfg.white_pulse_release_ms / 1000.0 * event.release
        if small:
            hold *= _SMALL_SETUP_WHITE_LENGTH
            release *= _SMALL_SETUP_WHITE_LENGTH
        length = attack + hold + release
        gap = self.config.sequencer.min_group_gap_ms / 1000.0
        temp = self._white_pulse_temp(cfg, self._clock_beat, event)
        curve = event.release_curve if cfg.white_pulse_release_curve == "dynamic" else cfg.white_pulse_release_curve
        lamps = [
            lamp for lamp in lamps
            if wall_now >= self._seq_white_until.get(lamp, 0.0)  # not still mid-flash
            and wall_now - self._seq_white_started.get(lamp, -1e9) >= gap  # protect the bulb: not two back to back
            and not self._lamp_strobing(lamp)
        ]
        flash_strobe = False
        if event.strobe_beats > 0.0 and event.group is not None and len(groups) >= 2:
            # Only the walk's own group strobes - with several white rotators
            # the others keep a plain flash: a glitch in one spot, not the room.
            own = set(groups[event.group % len(groups)])
            strobing = [lamp for lamp in lamps if lamp in own]
            if self._start_flash_strobe(event, strobing, cfg, temp, (attack, hold, release, curve)):
                flash_strobe = bool(strobing)
                for lamp in strobing:
                    self._seq_white_started[lamp] = wall_now
                lamps = [lamp for lamp in lamps if lamp not in own]
        # A hybrid glides over the plain flash only - a flash strobe keeps its temperature.
        temp_start, temp_end = self._hybrid_temps(cfg, temp) if lamps else (temp, None)
        if lamps or flash_strobe:
            period = self._beat_clock.period_s or 0.5
            # The flash's envelope in beats, for the info panel's timeline.
            self._log_seq_event(
                event, length=length / period, flash_strobe=flash_strobe, walk=event.walk,
                attack=attack / period, hold=hold / period, release=release / period, curve=curve,
                temp=temp_start if lamps else temp, temp_end=temp_end,
            )
        if small and (lamps or flash_strobe):
            self._small_white_at = wall_now
        for lamp in lamps:
            self._seq_white_started[lamp] = wall_now
            self._seq_white_until[lamp] = wall_now + length
            self._seq_white_attack[lamp] = attack
            self._seq_white_hold[lamp] = hold
            self._seq_white_release[lamp] = release
            self._seq_white_curve[lamp] = curve
            self._seq_white_brightness[lamp] = event.brightness
            self._seq_white_temp[lamp] = temp_start
            if temp_end is None:
                self._seq_white_temp_end.pop(lamp, None)
            else:
                self._seq_white_temp_end[lamp] = temp_end

    def _walk_rotators(self, walk: str, cfg) -> int:
        """How many positions a sequencer white flash lands on at once in
        this walk layout: Rotating (white_pulse_rotators), or in the groups
        Rotating in groups when that has a value of its own."""
        own = self.config.sequencer.group_rotators
        if walk == "groups" and own > 0:
            return min(4, int(own))
        return cfg.white_pulse_rotators

    def _small_setup_white_allowed(self, wall_now: float) -> bool:
        """Whether a small setup's sequencer white flash may go out now (see
        _SMALL_SETUP_WHITE_LENGTH): its lamps are the whole show, so at most
        one a bar, and only while the music hits - in Beat Sync a hit
        flashed within the hits' own pattern (a quiet passage or a breakdown
        gets none), in the other modes the music isn't calm."""
        period = self._beat_clock.period_s or 0.5
        if wall_now - self._small_white_at < self.config.rhythm.beats_per_bar * period - 0.05:
            return False
        if self.config.color_mapping.mode == "beat_sync":
            return wall_now - self._last_hit_at <= (self.hits.period + 0.5) * period
        return self._sequencer.level != "calm"

    def _log_seq_event(self, event: PulseEvent, length: float, **extra) -> dict:
        """Remembers a pulse the sequencer actually played, where it sits on
        the clock (beats), for the info panel's timeline (seq_events)."""
        entry = {
            "pos": event.step / STEPS_PER_BEAT + event.lead, "kind": event.kind, "group": event.group,
            "length": length, "reason": event.reason, "brightness": event.brightness,
        }
        entry.update(extra)
        self.seq_events.append(entry)
        return entry

    # -- strobe -----------------------------------------------------------------------------

    def _start_strobe(
        self, beats: float, delay_s: float, beat_period_s: float, selected_ids, start_pos: Optional[float] = None,
    ) -> Optional[StrobeBurst]:
        """Hands every selected lamp the same burst of cool-white flashes,
        starting `delay_s` from now and lasting `beats` beats, on top of the
        show: the colours keep being computed and each flash carries the
        current one underneath. The lamps' workers play it at the burst's
        own times (LampWorker._run_strobe) - not through the per-tick
        targets, which couldn't keep the lamps together or the rhythm even.

        Only with lamp_transitions "direct" or "smooth" (white and colour at
        once, landing instantly). The rate is a subdivision of the beat under the strobe's Max
        rate and the lamp command rate (see pulse_sequencer.strobe_plan);
        when none fits, nothing is played. `start_pos`: where the burst
        starts on the clock, in beats from a bar start (for its accents) -
        None = it ends on a bar line."""
        net, sq = self.config.network, self.config.sequencer
        if net.lamp_transitions not in INSTANT_TRANSITIONS or not selected_ids:
            return None
        plan = strobe_plan(beat_period_s, beats, sq.strobe_max_hz, sq.strobe_duty, net.lamp_command_rate_hz)
        if plan is None:
            return None
        flashes, flash_period, on_s = plan
        start = time.perf_counter() + max(0.0, delay_s)
        colors = self._strobe_colors(flashes, flash_period / beat_period_s) if sq.strobe_color else None
        levels = lengths = None
        if sq.strobe_accents in ("meter", "groove"):
            if start_pos is None:
                start_pos = -beats  # ending on a bar line
            levels, lengths = self._strobe_accents(
                flashes, flash_period, on_s, flash_period / beat_period_s, start_pos, colors is not None
            )
        bursts: Dict[str, StrobeBurst] = {}
        for device_id in selected_ids:
            effect = self.config.per_lamp_effects.get(device_id)
            # The per-lamp multiplier tames true-white flashes; colour flashes are far dimmer already.
            mult = effect.white_pulse_brightness_mult if effect is not None and colors is None else 1.0
            bursts[device_id] = StrobeBurst(
                start, flash_period, on_s, flashes, clip(sq.strobe_brightness * mult), wave=sq.strobe_wave,
                levels=levels, colors=colors, lengths=lengths,
            )
        self.lamp_manager.start_strobe(bursts)
        self._lamp_strobes.clear()  # the workers drop a flash strobe for this one
        self._strobe_burst = StrobeBurst(
            start, flash_period, on_s, flashes, clip(sq.strobe_brightness), wave=sq.strobe_wave,
            levels=levels, colors=colors, lengths=lengths,
        )
        self.last_strobe = {"flashes": flashes, "hz": 1.0 / flash_period}
        return self._strobe_burst

    def _strobe_accents(
        self, flashes: int, flash_period: float, on_s: float, flash_beats: float, start_pos: float, color: bool,
    ) -> Tuple[Tuple[float, ...], Tuple[float, ...]]:
        """A strobe's accents (PulseSequencerConfig.strobe_accents): per flash
        (brightness level, seconds on) - by the metre, or by the groove the
        music has been playing (the metre until a bar of it has been heard).
        The brightness wave on top - a colour flash's from its floor, not from
        dark, as StrobeBurst.color_at has it without accents."""
        sq, net = self.config.sequencer, self.config.network
        steps_per_bar = max(1, int(self.config.rhythm.beats_per_bar)) * STEPS_PER_BEAT
        groove = self._groove.weights() if sq.strobe_accents == "groove" else None
        weights = strobe_accent_weights(start_pos, flashes, flash_beats, steps_per_bar, groove)
        gap = 1.0 / net.lamp_command_rate_hz if net.lamp_command_rate_hz else 0.02
        levels, lengths = accent_strobe(
            weights, flash_period, on_s, gap, sq.strobe_accent_brightness, sq.strobe_accent_length
        )
        waves = [strobe_wave_level(i, flashes, sq.strobe_wave) for i in range(flashes)]
        if color:
            waves = [COLOR_STROBE_WAVE_FLOOR + (1.0 - COLOR_STROBE_WAVE_FLOOR) * w for w in waves]
        return tuple(level * wave for level, wave in zip(levels, waves)), lengths

    def _learn_groove(self, frame: SpectrumFrame, position: Optional[float]) -> None:
        """Where in the bar the music hits (dsp/groove.py): the clock
        position less the lead - the music being heard now, not where the
        lamps will be - and the bass, mids and highs."""
        period = self._beat_clock.period_s
        if position is not None and period:
            position -= max(0.0, self.config.rhythm.lead_ms) / 1000.0 / period
        bands = (band_energy(frame, 30.0, 150.0), band_energy(frame, 150.0, 2500.0), band_energy(frame, 2500.0, 12000.0))
        steps_per_bar = max(1, int(self.config.rhythm.beats_per_bar)) * STEPS_PER_BEAT
        self._groove.update(position, bands, steps_per_bar)

    def _strobe_colors(self, flashes: int, flash_beats: float) -> Tuple[Tuple[float, float, float], ...]:
        """A colour strobe's flashes (PulseSequencerConfig.strobe_color),
        `flash_beats` apart on the beat. Colour flow "jump": round Strobe
        colours' palette in steps of the golden ratio from a random place -
        never the same colour twice running, and each burst starting
        somewhere else (as the Real Time tab's Color strobe). "beat": round
        the palette in order, the next colour every strobe_color_beats beats
        from the burst's first flash, blending into it over the last
        strobe_color_glide of each step - from where the last burst left off
        (strobe_color_start "continue") or from the first colour."""
        sq = self.config.sequencer
        palette = [hex_to_rgb(c) for c in sq.strobe_palette] or [(1.0, 1.0, 1.0)]
        if sq.strobe_color_flow != "beat":
            offset = random.random()
            return tuple(palette_at(palette, offset + i * 0.381966, keep_value=True) for i in range(flashes))
        per_flash = flash_beats / max(0.05, sq.strobe_color_beats)  # palette steps from one flash to the next
        start = self._strobe_color_steps if sq.strobe_color_start != "first" else 0.0
        colors = tuple(
            palette_steps_at(palette, start + i * per_flash, sq.strobe_color_glide, keep_value=True)
            for i in range(flashes)
        )
        self._strobe_color_steps = (start + flashes * per_flash) % len(palette)
        return colors

    @staticmethod
    def _flash_strobe_colors(palette_hex, flashes: int) -> Tuple[Tuple[float, float, float], ...]:
        """A colour flash strobe's flashes (flash_strobe_color): along the
        palette as a gradient, its first colour on the first flash and its
        last on the last - over the white flash's brightness curve."""
        palette = [hex_to_rgb(c) for c in palette_hex] or [(1.0, 1.0, 1.0)]
        return tuple(gradient_at(palette, i / max(1, flashes - 1), keep_value=True) for i in range(flashes))

    def _start_flash_strobe(self, event: PulseEvent, lamps, cfg, temp: float, shape: tuple) -> bool:
        """Plays a white flash of the group walk as a short strobe on its
        lamps instead (PulseSequencerConfig.flash_strobe_enabled), from the
        flash's own spot on the grid and at its warm/cool. `shape`: the
        flash's (attack, hold, release, release curve) in seconds - the
        white pulse settings as the pulse dynamics shaped this flash. The
        strobe lasts as long as the flash would (at most event.strobe_beats,
        up to the bar line), and each of its flashes is as bright as the
        white flash at that moment (times flash_strobe_brightness): it rises
        over the attack, holds, and fades over the release along its curve.
        The rate and on-time are the strobe's (a subdivision of the beat).
        False when it can't be played (no instant lamp transitions, no
        tempo, fewer than two flashes fit) - then it stays a plain flash."""
        net, sq = self.config.network, self.config.sequencer
        period = self._beat_clock.period_s
        if net.lamp_transitions not in INSTANT_TRANSITIONS or not period:
            return False
        rate = strobe_plan(period, 1.0, sq.strobe_max_hz, sq.strobe_duty, net.lamp_command_rate_hz)
        if rate is None:
            return False
        _, flash_period, on_s = rate
        attack, hold, release, curve = shape
        # As long as the white flash would last, but never past the bar line.
        flashes = min(
            int(round((attack + hold + release) / flash_period)),
            int(math.floor(event.strobe_beats * period / flash_period + 0.01)),
        )
        if flashes < 2:
            return False
        # Each flash at the envelope's level in the middle of its on-time.
        levels = tuple(
            pulse_envelope(i * flash_period + 0.5 * on_s, attack, hold, release, curve) for i in range(flashes)
        )
        delay = 0.0
        if self._seq_position is not None:
            delay = (event.step / STEPS_PER_BEAT - self._seq_position) * period
        start = time.perf_counter() + max(0.0, delay)  # a tick late at most: then right away
        peak = cfg.white_pulse_white_brightness * event.brightness * sq.flash_strobe_brightness
        if not lamps:
            return True  # every lamp of the group still busy: no flash either way
        colors = self._flash_strobe_colors(sq.flash_strobe_palette, flashes) if sq.flash_strobe_color else None
        if colors is not None:
            # A colour flash strobe flashes at full strength all the way (only
            # Flash strobe brightness scales it): along the white flash's curve,
            # and dark between the flashes, it was too dim. White follows the curve.
            levels = (1.0,) * flashes
            peak = sq.flash_strobe_brightness
        bursts: Dict[str, StrobeBurst] = {}
        for lamp in lamps:
            effect = self.config.per_lamp_effects.get(lamp)
            mult = effect.white_pulse_brightness_mult if effect is not None and colors is None else 1.0  # true white only
            bursts[lamp] = StrobeBurst(
                start, flash_period, on_s, flashes, clip(peak * mult), temp=temp, levels=levels, colors=colors
            )
        self.lamp_manager.start_strobe(bursts)
        self._lamp_strobes.update(bursts)
        # On the info panel's Strobe lane too: each flash at its level of the
        # white flash's envelope (in its colour, for a colour one), its times in beats.
        self._log_seq_event(
            event, kind="flash_strobe", length=flashes * flash_period / period,
            flash_period=flash_period / period, flash_on=on_s / period, levels=levels,
            brightness=peak if colors is not None else event.brightness * sq.flash_strobe_brightness,
            colors=colors,
        )
        return True

    def _cut_flash_strobes_at(self, pos: float) -> None:
        """The bar's strobe takes over from a flash strobe still running (see
        LampWorker._run_strobe) - so it ends there on the timeline too."""
        for entry in self.seq_events:
            if entry["kind"] == "flash_strobe" and entry["pos"] < pos < entry["pos"] + entry["length"]:
                entry["length"] = pos - entry["pos"]

    def _lamp_strobing(self, lamp: str) -> bool:
        burst = self._lamp_strobes.get(lamp)
        return burst is not None and self._perf_now < burst.end

    def trigger_strobe_test(self) -> str:
        """Plays one strobe burst on the selected lamps right away (the Test
        button next to the strobe settings), at the clock's tempo - or as if
        at 120 BPM while it has none. Returns a line saying what happened."""
        sq = self.config.sequencer
        if self.config.network.lamp_transitions not in INSTANT_TRANSITIONS:
            return "Not played: Lamp transitions (Global box) isn't 'direct' or 'smooth'."
        selected_ids = self.lamp_manager.selected_device_ids()
        if not selected_ids:
            return "Not played: no lamps are selected."
        period = self._beat_clock.period_s if self.running and self.clock_active and self._beat_clock.locked else None
        note = "" if period else " (no tempo yet, so as if at 120 BPM)"
        period = period or 0.5
        steps_per_bar = max(1, int(self.config.rhythm.beats_per_bar)) * STEPS_PER_BEAT
        beats = strobe_steps(sq.strobe_beats, steps_per_bar) / STEPS_PER_BEAT
        burst = self._start_strobe(beats, 0.15, period, selected_ids)
        if burst is None:
            return "Not played: no subdivision of the beat fits under Max rate and the Lamp command rate at this tempo."
        message = f"Played {burst.flashes} flashes at {1.0 / burst.period_s:.1f} per second{note}."
        # Say so when it's the command rate, not Max rate, that set the pace.
        wanted = strobe_plan(period, beats, sq.strobe_max_hz, sq.strobe_duty)
        if wanted is not None and wanted[1] < burst.period_s - 1e-9:
            duty = max(0.2, min(0.8, sq.strobe_duty))
            needed = math.ceil(1.0 / (wanted[1] * min(duty, 1.0 - duty)) - 1e-9)
            message += (
                f" Max rate would allow {1.0 / wanted[1]:.1f} per second, but that needs a Lamp command rate "
                f"of at least {needed}/s (now {self.config.network.lamp_command_rate_hz:g}/s)."
            )
        return message

    def _sweep_lamps(self, attr: str, selected_ids) -> Set[str]:
        """The lamps a sweep lights this tick - the color sweep (`attr`
        "_color_sweep", PulseSequencerConfig.color_sweep_*) or the dark sweep
        ("_dark_sweep", dark_sweep_*): it runs once round the Chase order
        positions over its length on the clock, each position lit for its
        share of it - with several rotators each covers its own stretch of
        the loop, so every lamp is lit once. With a width above 1 a band of
        that many neighbouring positions moves round instead of one: it
        slides in at the start and out at the end of its stretch, so every
        position stays lit for the same share of the sweep. A position whose
        share fell between two ticks still gets this one, so none is skipped
        at fast tempos. Ends early when the clock loses lock or the strobe
        takes over, or the grid jumps back."""
        sweep = getattr(self, attr)
        if sweep is None:
            return set()
        if "t0" in sweep:  # the Test button's: on its own timer, not the clock
            if self._strobe_running():
                setattr(self, attr, None)
                return set()
            progress = (self._perf_now - sweep["t0"]) / sweep["duration"]
            if progress >= 1.0 and sweep["repeats"] > 1:
                sweep.update(t0=sweep["t0"] + sweep["duration"], repeats=sweep["repeats"] - 1, last=-1)
                if "hue" in sweep:
                    sweep["hue"] = self._next_sweep_hue()
                progress = (self._perf_now - sweep["t0"]) / sweep["duration"]
        else:
            position = self._seq_position
            if not self._sequencing or position is None or self._strobe_running():
                self._end_sweep(attr, position)
                return set()
            progress = (position - sweep["start"]) / max(1e-6, sweep["beats"])
        positions = get_chase_groups(self.config.per_lamp_effects, selected_ids)
        if progress >= 1.0 or not positions:
            setattr(self, attr, None)
            return set()
        if progress < 0.0:
            return set()
        sq = self.config.sequencer
        prefix = attr.lstrip("_")
        n = len(positions)
        count = max(1, min(int(getattr(sq, f"{prefix}_rotators")), n))
        steps = int(math.ceil(n / count))
        width = max(1, min(sweep_width_spots(sq, prefix, n), steps))
        travel = steps + width - 1  # the band's front, from the first position until its back leaves the last
        index = min(travel - 1, int(progress * travel))
        if index < sweep["last"]:
            self._end_sweep(attr, None)  # the grid jumped back (bar start re-estimated): don't replay it
            return set()
        first = sweep["last"] + 1 if sweep["last"] < index else index
        sweep["last"] = index
        backward = getattr(sq, f"{prefix}_direction") == "backward"
        lit: Set[str] = set()
        for i in range(max(0, first - width + 1), min(steps - 1, index) + 1):
            k = (-i) % n if backward else i
            lit.update(spread_positions(positions, k, count))
        return lit

    def _apply_color_sweep(self, colors: Dict[str, Color], selected_ids) -> Set[str]:
        """Paints the sequencer's color sweep (PulseSequencerConfig.
        color_sweep_enabled) over `colors`, in place: the sweep's colour on
        the lamps it lights this tick (see _sweep_lamps). Returns those lamps."""
        sweep = self._color_sweep
        lit = self._sweep_lamps("_color_sweep", selected_ids)
        if not lit:
            return set()
        sq = self.config.sequencer
        color = Color.from_hsv(sweep["hue"], sq.color_sweep_saturation, sq.color_sweep_brightness)
        swept = {device_id for device_id in lit if device_id in colors}
        for device_id in swept:
            colors[device_id] = color
        return swept

    def _apply_dark_sweep(self, colors: Dict[str, Color], selected_ids, dt: float) -> Dict[str, float]:
        """Dims `colors` in place where the sequencer's dark sweep is (see
        _dark_sweep_amounts_now), washing their colour out by
        dark_sweep_desaturate on the way. Returns the lamps dimmed this tick
        and how much of their light each keeps (for their white, see
        _recolor_under_white)."""
        sq = self.config.sequencer
        kept: Dict[str, float] = {}
        for lamp, amount in self._dark_sweep_amounts_now(selected_ids, dt).items():
            if lamp in colors:
                keep = 1.0 - clip(amount * sq.dark_sweep_depth)
                colors[lamp] = _dip(colors[lamp], keep, amount * sq.dark_sweep_desaturate)
                kept[lamp] = keep
        return kept

    def _dark_sweep_keep(self, selected_ids, dt: float) -> Dict[str, float]:
        """How much of its light each lamp the dark sweep is on keeps this
        tick - for Beat Sync White's white, which has no colour to wash out."""
        depth = self.config.sequencer.dark_sweep_depth
        amounts = self._dark_sweep_amounts_now(selected_ids, dt)
        return {lamp: 1.0 - clip(amount * depth) for lamp, amount in amounts.items()}

    def _dark_sweep_amounts_now(self, selected_ids, dt: float) -> Dict[str, float]:
        """Where the sequencer's dark sweep (PulseSequencerConfig.dark_sweep_enabled)
        is, 0..1 per lamp: a lamp it reaches (see _sweep_lamps) dips on
        dark_sweep_attack_ms and, once the spot has moved on, comes back on
        dark_sweep_release_ms - a tail behind it. Runs on after the sweep is
        over until every lamp is back."""
        lit = self._sweep_lamps("_dark_sweep", selected_ids)
        amounts = self._dark_sweep_amounts
        if not lit and not amounts:
            return {}
        sq = self.config.sequencer
        for lamp in lit:
            amounts.setdefault(lamp, AttackReleaseSmoother(sq.dark_sweep_attack_ms, sq.dark_sweep_release_ms))
        now: Dict[str, float] = {}
        for lamp, smoother in list(amounts.items()):
            smoother.attack_ms, smoother.release_ms = sq.dark_sweep_attack_ms, sq.dark_sweep_release_ms
            amount = smoother.update(1.0 if lamp in lit else 0.0, dt)
            if lamp not in lit and amount < 1e-3:
                del amounts[lamp]
            else:
                now[lamp] = amount
        return now

    def _next_sweep_hue(self) -> float:
        """The next color sweep's hue: its own, or with color_sweep_color
        "dynamic" one picked to stand out from the show (dynamic_sweep_hue)."""
        sq = self.config.sequencer
        if sq.color_sweep_color == "dynamic":
            shown = self._beat_target_hue if self.config.color_mapping.mode == "beat_sync" else self._show_hue
            hue = dynamic_sweep_hue(shown, self._last_sweep_hue, random)
        else:
            hue = sq.color_sweep_hue_deg
        self._last_sweep_hue = hue
        return hue

    def trigger_color_sweep_test(self, repeats: int = 4) -> str:
        """Plays the color sweep `repeats` times in a row on the selected
        lamps right away (the Test button next to the sweep settings), with
        the sweep's own settings, at the clock's tempo - or as if at 120 BPM
        while it has none. On top of the running show, so the visualizer must
        be on. Returns a line saying what happened."""
        return self._trigger_sweep_test("_color_sweep", repeats)

    def trigger_dark_sweep_test(self, repeats: int = 4) -> str:
        """The same for the dark sweep (its Test button)."""
        return self._trigger_sweep_test("_dark_sweep", repeats)

    def _trigger_sweep_test(self, attr: str, repeats: int) -> str:
        name = "sweep" if attr == "_color_sweep" else "dark sweep"
        if not self.running:
            return f"Not played: start the visualizer first - the {name} plays on top of the show."
        if self.config.color_mapping.mode == "beat_sync_white" and attr == "_color_sweep":
            return f"Not played: Beat Sync White drives the white LEDs only - the {name} needs an RGB mode."
        selected_ids = self.lamp_manager.selected_device_ids()
        positions = get_chase_groups(self.config.per_lamp_effects, selected_ids)
        if not positions:
            return "Not played: no selected lamp has a Chase order (Devices & Setup tab)."
        sq = self.config.sequencer
        prefix = attr.lstrip("_")
        period = self._beat_clock.period_s if self.clock_active and self._beat_clock.locked else None
        note = "" if period else " (no tempo yet, so as if at 120 BPM)"
        period = period or 0.5
        steps_per_bar = max(1, int(self.config.rhythm.beats_per_bar)) * STEPS_PER_BEAT
        steps = int(round(getattr(sq, f"{prefix}_beats") * STEPS_PER_BEAT))
        beats = max(1, min(steps_per_bar, steps)) / STEPS_PER_BEAT
        sweep = {"t0": time.perf_counter() + 0.1, "duration": beats * period, "repeats": max(1, int(repeats)), "last": -1}
        if attr == "_color_sweep":
            sweep["hue"] = self._next_sweep_hue()
            look = f"colour {sq.color_sweep_color}"
        else:
            look = f"depth {sq.dark_sweep_depth:g}"
        setattr(self, attr, sweep)
        rotators, width = getattr(sq, f"{prefix}_rotators"), sweep_width_spots(sq, prefix, len(positions))
        return (
            f"Playing the {name} {repeats} times in a row: {beats:g} beats ({beats * period:.2f} s) round "
            f"{len(positions)} Chase positions, {rotators} rotator(s), width {width}, "
            f"{getattr(sq, f'{prefix}_direction')}, {look}{note}."
        )

    def _end_sweep(self, attr: str, position: Optional[float]) -> None:
        """Stops the color or dark sweep (`attr` "_color_sweep" /
        "_dark_sweep") early - and shortens it on the info panel's timeline
        to what it really played."""
        sweep = getattr(self, attr)
        setattr(self, attr, None)
        entry = sweep.get("log") if sweep is not None else None
        if entry is not None:
            played = position - sweep["start"] if position is not None else 0.0
            entry["length"] = max(0.0, min(entry["length"], played))

    def _strobe_running(self) -> bool:
        burst = self._strobe_burst
        return burst is not None and burst.start <= self._perf_now < burst.end

    def _preview_strobe(self, now: float) -> None:
        """Shows the strobe in the UI's lamp colours too (the lamps' workers
        play the real one - see _start_strobe)."""
        if self._lamp_strobes:
            self.latest_lamp_colors = dict(self.latest_lamp_colors)  # not the dict the lamps were sent
        for lamp, lamp_burst in list(self._lamp_strobes.items()):
            if now >= lamp_burst.end:
                del self._lamp_strobes[lamp]
            elif lamp in self.latest_lamp_colors:
                shown = self._strobe_preview(lamp_burst, now, self.latest_lamp_colors[lamp])
                if shown is not None:
                    self.latest_lamp_colors[lamp] = shown
        burst = self._strobe_burst
        if burst is None:
            return
        if now >= burst.end:
            self._strobe_burst = None
        elif burst.colors or burst.is_on(now):
            self.latest_lamp_colors = {
                device_id: self._strobe_preview(burst, now, color) or color
                for device_id, color in self.latest_lamp_colors.items()
            }

    @staticmethod
    def _strobe_preview(burst: StrobeBurst, now: float, under: Color) -> Optional[Color]:
        """What a lamp playing `burst` shows at `now` (None = the show's own
        colour, `under`): a colour strobe its flash's colour or dark, white
        flashes the white over `under`."""
        if now < burst.start:
            return None
        if burst.colors:
            return (burst.color_at(burst.index_at(now)) if burst.is_on(now) else None) or Color.black()
        if burst.is_on(now):
            return WhiteTarget(burst.brightness_at(burst.index_at(now)), burst.temp, under=under).to_preview_color()
        return None

    def _white_pulse_temp(self, cfg, clock: Optional[ClockBeat], event: Optional[PulseEvent] = None) -> float:
        """Warm (0.0) .. cool (1.0) for a new white flash - see
        BeatSyncModeConfig.white_pulse_temp_mode. `event`: the sequencer's
        flash (knows its 16th in the bar); otherwise the flash is on `clock`'s
        beat."""
        mode = cfg.white_pulse_temp_mode
        if mode == "alternate":
            self._white_temp_alternate = not self._white_temp_alternate
            return 1.0 if self._white_temp_alternate else 0.0
        if mode == "loudness":
            return self._loudness.intensity
        if mode in ("bar", "phrase"):
            position = None
            if event is not None:
                position = (event.bar_step, event.steps_per_bar, event.phrase_bar, event.phrase_bars)
            elif clock is not None and clock.is_beat:
                bpb = max(1, self.config.rhythm.beats_per_bar)
                phrase_bars = max(1, int(self.config.sequencer.phrase_bars))
                position = (clock.bar_position * 4, bpb * 4, (clock.aligned_index // bpb) % phrase_bars, phrase_bars)
            if position is not None:
                bar_step, steps_per_bar, phrase_bar, phrase_bars = position
                if mode == "bar":
                    return metric_weight(bar_step, steps_per_bar)
                return phrase_progress(phrase_bar, phrase_bars, bar_step, steps_per_bar)
        return 1.0 if random.random() < cfg.white_pulse_cool_ratio else 0.0

    @staticmethod
    def _hybrid_temps(cfg, temp: float) -> "Tuple[float, Optional[float]]":
        """(start, end) temperature of a new white flash: (temp, None) for a
        plain one; with chance white_pulse_hybrid_chance a hybrid that glides
        from one end of warm..cool to the other over the whole flash - from
        cool to warm when the flash came out cool (temp >= 0.5), else from
        warm to cool."""
        if cfg.white_pulse_hybrid_chance <= 0.0 or random.random() >= cfg.white_pulse_hybrid_chance:
            return temp, None
        return (1.0, 0.0) if temp >= 0.5 else (0.0, 1.0)

    @staticmethod
    def _glide_temp(start: float, end: Optional[float], elapsed_s: float, shape: tuple) -> float:
        """A flash's temperature `elapsed_s` into it: `start` throughout for a
        plain one; for a hybrid, on its way to `end` as far as the flash's
        light is (pulse_sequencer.light_share of its (attack, hold, release,
        curve) `shape`, in seconds) - half the light out, half the change made
        - so it changes while the flash is bright, not in the dim tail."""
        if end is None:
            return start
        return lerp(start, end, light_share(elapsed_s, *shape))

    def _seq_white_envelope(self, lamp: str, wall_now: float, cfg) -> float:
        """0..1 brightness of a sequencer flash: ramps up over attack, holds,
        fades out over release along the flash's release curve (see
        pulse_sequencer.pulse_envelope) - constant with legacy transitions (see
        the comment on shared_white_target in _tick_beat_sync_mode)."""
        peak = self._seq_white_brightness.get(lamp, 1.0)
        if self.config.network.lamp_transitions == "legacy":
            return peak
        t = wall_now - self._seq_white_started.get(lamp, wall_now)
        attack = self._seq_white_attack.get(lamp, cfg.white_pulse_attack_ms / 1000.0)
        hold = self._seq_white_hold.get(lamp, cfg.white_pulse_duration_ms / 1000.0)
        release = self._seq_white_release.get(lamp, cfg.white_pulse_release_ms / 1000.0)
        return peak * pulse_envelope(t, attack, hold, release, self._seq_white_curve.get(lamp, "linear"))

    def _seq_white_active(self, lamp: str, wall_now: float) -> bool:
        """Is this lamp mid sequencer flash - with the per-lamp version of the
        continuous-white safety ceiling (see _WHITE_MAX_CONTINUOUS_S)."""
        if wall_now >= self._seq_white_until.get(lamp, 0.0):
            return False
        if wall_now < self._seq_forced_gap_until.get(lamp, 0.0):
            return False
        last = self._seq_last_active.get(lamp)
        if lamp not in self._seq_continuous_since or last is None or wall_now - last > _SEQ_WHITE_GAP_TOLERANCE_S:
            self._seq_continuous_since[lamp] = wall_now
        self._seq_last_active[lamp] = wall_now
        if wall_now - self._seq_continuous_since[lamp] > _WHITE_MAX_CONTINUOUS_S:
            self._seq_continuous_since.pop(lamp, None)
            self._seq_forced_gap_until[lamp] = wall_now + _WHITE_FORCED_GAP_S
            return False
        return True

    def _beat_hue_step(self, cfg) -> float:
        """Beat Sync step mode: the fixed hue_step_deg, or the music's step
        between hue_step_min_deg and hue_step_max_deg (hue_step_source)."""
        if cfg.hue_step_source not in HUE_STEP_SOURCES[1:] or not self._music_signals_active:
            self.beat_hue_step_now = None
            return cfg.hue_step_deg
        value = self._hue_step_signals.value(cfg.hue_step_source)
        self.beat_hue_step_now = cfg.hue_step_min_deg + (cfg.hue_step_max_deg - cfg.hue_step_min_deg) * value
        return self.beat_hue_step_now

    def _pick_next_beat_hue(self, cfg, frame: SpectrumFrame) -> float:
        if cfg.hue_mode == "step":
            self._beat_hue_cursor = (self._beat_hue_cursor + self._beat_hue_step(cfg)) % 360.0
            return self._beat_hue_cursor

        if cfg.hue_mode == "spectrum":
            # Spread over the whole hue range by the music's own recent range
            # (dsp.hue_step) - an absolute 20 Hz..16 kHz scale put almost all
            # music in the same narrow slice of it.
            hue_range = self.config.color_mapping.hue_range
            previous = self._beat_target_x
            x = self._spectrum_x(cfg)
            # The glide carries on the way the music's color last moved...
            if previous is not None and abs(x - previous) > 0.02:
                self._spectrum_glide_dir = 1.0 if x > previous else -1.0
            # ...unless that runs out of the hue range (a full circle has no ends).
            span = abs(hue_range.hue_max_deg - hue_range.hue_min_deg)
            if 1e-6 < span < 359.0:
                reach = cfg.hue_glide_deg / span
                end = x + self._spectrum_glide_dir * reach
                if end > 1.0 or end < 0.0:
                    self._spectrum_glide_dir = 1.0 if 1.0 - x >= x else -1.0
            self._beat_target_x = x
            return lerp(hue_range.hue_min_deg, hue_range.hue_max_deg, x)

        # "random" (default): pick a hue that's visibly different from the
        # last one, so every beat gives a clearly new color instead of
        # sometimes landing right next to the previous hue by chance. If the
        # hue glide already picked the next color to glide toward, land
        # exactly on that one.
        if self._beat_upcoming_hue is not None:
            candidate, self._beat_upcoming_hue = self._beat_upcoming_hue, None
            return candidate
        return self._random_hue_away_from(self._beat_target_hue, cfg.min_hue_jump_deg)

    @staticmethod
    def _random_hue_away_from(reference: float, min_jump: float) -> float:
        candidate = random.uniform(0.0, 360.0)
        for _ in range(8):
            delta = abs(((candidate - reference + 180.0) % 360.0) - 180.0)
            if delta >= min_jump:
                break
            candidate = random.uniform(0.0, 360.0)
        return candidate

    def _hue_glide_progress(
        self, cfg, decay_glide: float, wall_now: float, changed_at: Optional[float], flashes_done: int
    ) -> float:
        """0 right on a hue change (the room's, or a new colour reaching one
        lamp: at `changed_at`, `flashes_done` flashes ago) .. 1 by the next
        one, then it waits there until the hue changes. Timing "beat" spreads
        it evenly over the time
        the recent hue changes came apart (dsp.hits - before there are two,
        one beat: the shared clock's tempo, or Beat Sync's own detector's
        average interval), so the color keeps moving and arrives as the next
        change is due. Timing "decay", or no tempo known yet, moves on with
        each flash's decay, an equal share per flash of as many flashes as
        the recent changes came apart - carrying on from where the flash
        before left off, not starting over (and jumping back) on every flash
        that doesn't change the hue."""
        if cfg.hue_glide_timing == "beat" and changed_at is not None:
            interval = self.hits.typical_interval_s
            if interval is None:
                if self.config.rhythm.shared_clock:
                    interval = self._clock_beat.period_s
                else:
                    interval = self._beat_detector.average_interval_s()
            if interval:
                return clip((wall_now - changed_at) / interval)
        span = self.hits.typical_flashes or 1
        if flashes_done >= span:
            return 1.0
        return clip((flashes_done + 1.0 - decay_glide) / span)

    def _beat_color(self, cfg) -> WaveColor:
        """The colour Beat Sync is on now and the way its glide goes: toward
        the next color - in "spectrum", where that isn't known yet, the way the
        music's color last moved (see _pick_next_beat_hue)."""
        direction = 1.0
        if cfg.glide_hue:
            if cfg.hue_mode == "spectrum" and self._beat_target_x is not None:
                direction = self._spectrum_glide_dir
            else:
                toward = self._upcoming_beat_hue(cfg)
                direction = -1.0 if ((toward - self._beat_target_hue + 180.0) % 360.0) - 180.0 < 0.0 else 1.0
        return WaveColor(self._beat_target_hue, self._beat_target_x, direction)

    def _glided_hue(self, cfg, color: WaveColor, progress: float) -> float:
        """Where `color` has got to, `progress` (0..1) of the way through its glide."""
        if cfg.hue_mode == "spectrum" and color.x is not None:
            # Glide hue_glide_deg over the beat inside the hue range - the
            # next color isn't known before the beat, and gliding only as far
            # as the music's color right now barely moves at all while a note
            # holds.
            hue_range = self.config.color_mapping.hue_range
            span = abs(hue_range.hue_max_deg - hue_range.hue_min_deg)
            x = color.x
            if span > 1e-6:
                x += color.glide_direction * (cfg.hue_glide_deg / span) * progress
                if span < 359.0:
                    x = max(0.0, min(1.0, x))
            return lerp(hue_range.hue_min_deg, hue_range.hue_max_deg, x) % 360.0
        return (color.hue + color.glide_direction * cfg.hue_glide_deg * progress) % 360.0

    def _upcoming_beat_hue(self, cfg) -> float:
        """The color the next hue change will land on - the hue glide moves
        in its direction, so the glide flows into the next color."""
        if cfg.hue_mode == "step":
            step = cfg.hue_step_deg if self.beat_hue_step_now is None else self.beat_hue_step_now
            return (self._beat_hue_cursor + step) % 360.0
        if cfg.hue_mode == "random":
            if self._beat_upcoming_hue is None:
                self._beat_upcoming_hue = self._random_hue_away_from(self._beat_target_hue, cfg.min_hue_jump_deg)
            return self._beat_upcoming_hue
        # "spectrum" before its first beat (after that it glides toward the
        # music's color itself, see _tick_beat_sync_mode): one hue step onward.
        return (self._beat_target_hue + cfg.hue_step_deg) % 360.0

    def _tick_beat_sync_white_mode(
        self, frame: SpectrumFrame, dt: float, wall_now: float, selected_ids
    ) -> "Tuple[Dict[str, WhiteTarget], Dict[str, Color]]":
        """Same rhythm-reactive envelope as Beat Sync (including dark
        pulses), but the "hue" being jumped between beats is a color
        TEMPERATURE (warm<->cool) instead - drives the bulb's WHITE
        work_mode (brightness + temp_value_v2) rather than RGB. As in Beat
        Sync the hits flash, not every beat, and the temperature changes
        once they add up to temp_change_hits (see dsp.hits).

        The pulse sequencer gives it only its dark pulses and dark sweeps
        (see _tick_sequencer; the sweep is applied in tick_visual). While it runs they replace the per-beat dark pulse
        roll, and as in Beat Sync a hit in the middle of one flashes when it
        ends; the dip itself uses the Dark pulses settings every mode shares
        (Beat Sync's depth and attack/release). Returns (real WhiteTargets to
        send, approximate RGB preview Colors for the UI only)."""
        cfg = self.config.color_mapping.beat_sync_white
        bs = self.config.color_mapping.beat_sync

        clock = self._clock_beat if self.config.rhythm.shared_clock else None
        if clock is not None:
            raw_energy = self._clock_energy
            is_beat = clock.is_beat
        else:
            raw_energy = band_energy(frame, cfg.detect_low_hz, cfg.detect_high_hz)
            is_beat = self._beat_detector_white.update(raw_energy, wall_now)

        self.hits.sensitivity = cfg.hit_sensitivity
        self.hits.update(raw_energy, dt)
        strength = self.hits.flash_strength(is_beat)
        hit = strength >= HIT_FLASH_MIN

        flash_now = False
        if hit:
            self._bsw_flash_strength = strength
            # (A change still waiting for its flash isn't dropped by this hit.)
            change = self.hits.count_flash(strength, cfg.temp_change_hits)
            self._bsw_temp_due = self._bsw_temp_due or change
            if (
                not self._sequencing
                and cfg.dark_pulse_probability > 0.0
                and cfg.dark_pulse_duration_ms > 0.0
                and random.random() < cfg.dark_pulse_probability
            ):
                self._beat_white_dark_until = wall_now + cfg.dark_pulse_duration_ms / 1000.0
                self._flash_pending = True
            else:
                self._beat_white_dark_until = None
                flash_now = self._beat_dark_until is None
                self._flash_pending = not flash_now  # a sequencer dark pulse holds it until it ends

        if self._beat_white_dark_until is not None and wall_now >= self._beat_white_dark_until:
            self._beat_white_dark_until = None
            flash_now, self._flash_pending = flash_now or self._flash_pending, False
        if self._beat_dark_until is not None and wall_now >= self._beat_dark_until:
            self._beat_dark_until = None
            flash_now, self._flash_pending = flash_now or self._flash_pending, False

        if flash_now:
            if self._bsw_temp_due:
                self._beat_white_target_temp = self._pick_next_white_temp(cfg)
                self._bsw_temp_due = False
            self.last_beat_time_white = wall_now

        in_dark_pulse = self._beat_white_dark_until is not None
        temp_s = self._temp_smoother_beat_white.update(self._beat_white_target_temp, dt)

        if in_dark_pulse:
            target_value = cfg.sustain_brightness * (1.0 - cfg.dark_pulse_depth)
        elif flash_now:  # as bright as the hit is hard
            target_value = cfg.sustain_brightness + (
                cfg.flash_brightness - cfg.sustain_brightness
            ) * flash_level(self._bsw_flash_strength)
        else:
            target_value = cfg.sustain_brightness
        value_s = self._smoother_beat_white_value.update(target_value, dt)
        # The sequencer's dark pulse: a dip on top, on its own attack/release
        # (a multiplier, so the brightness envelope underneath carries on).
        in_seq_dark = self._beat_dark_until is not None
        dark_amount = self._smoother_beat_dark.update(1.0 if in_seq_dark else 0.0, dt)
        if dark_amount > 0.0:
            value_s *= 1.0 - clip(dark_amount * bs.dark_pulse_depth)

        self.latest_band3_levels = {
            "beat_energy": raw_energy,
            "temp": temp_s,
            "value": value_s,
            "beat": 1.0 if is_beat else 0.0,
            "hit": strength if hit else 0.0,
            "dark_pulse": 1.0 if in_dark_pulse or in_seq_dark else 0.0,
        }
        target = WhiteTarget(brightness=value_s, temp=temp_s).clamped()
        targets = {device_id: target for device_id in selected_ids}
        preview = {device_id: target.to_preview_color() for device_id in selected_ids}
        return targets, preview

    def _pick_next_white_temp(self, cfg) -> float:
        if cfg.temp_mode == "alternate":
            # Ping-pong between the warm and cool ends of the range.
            dist_to_max = abs(self._beat_white_target_temp - cfg.temp_max)
            dist_to_min = abs(self._beat_white_target_temp - cfg.temp_min)
            return cfg.temp_min if dist_to_max < dist_to_min else cfg.temp_max

        # "random" (default): pick a temp visibly different from the last one.
        span = max(cfg.temp_max - cfg.temp_min, 1e-6)
        candidate = cfg.temp_min + random.random() * span
        for _ in range(8):
            if abs(candidate - self._beat_white_target_temp) >= min(cfg.min_temp_jump, span):
                break
            candidate = cfg.temp_min + random.random() * span
        return candidate

    def _tick_peak_flash_mode(self, frame: SpectrumFrame, dt: float, wall_now: float, selected_ids) -> Dict[str, Color]:
        """Sensitive broadband peak detection drives a brightness flash (on
        top of a loudness-tracking baseline), treble energy blends the
        output toward white, and hue continuously, slowly flows over time
        instead of snapping - see PeakFlashModeConfig's docstring for the
        full rationale."""
        cfg = self.config.color_mapping.peak_flash

        raw_energy = band_energy(frame, cfg.detect_low_hz, cfg.detect_high_hz)
        is_peak = self._peak_detector.update(raw_energy, wall_now)
        if is_peak:
            self.last_peak_time = wall_now
            # Randomness factor: on this detected (music-synced) peak, roll a
            # chance to inject a random hue jump on top of the continuous
            # flow below. The jump persists (accumulates) rather than
            # snapping back, so the color story keeps going from wherever it
            # lands - 0 = never jumps (pure smooth flow), 1 = jumps every peak.
            if cfg.randomness > 0.0 and random.random() < cfg.randomness:
                jump = random.uniform(-cfg.random_jump_range_deg, cfg.random_jump_range_deg)
                self._hue_random_offset = (self._hue_random_offset + jump) % 360.0

        # Continuous loudness-tracking baseline brightness.
        loudness_s = self._loudness_smoother.update(raw_energy, dt)
        baseline_value = lerp(cfg.baseline_min_brightness, cfg.baseline_max_brightness, loudness_s)
        target_value = cfg.flash_brightness if is_peak else baseline_value
        value_s = self._flash_value_smoother.update(target_value, dt)

        # Treble -> white blend (independent of the peak flash above).
        treble_energy = band_energy(frame, cfg.treble_low_hz, cfg.treble_high_hz)
        whiteness_target = clip(treble_energy * cfg.treble_white_amount)
        whiteness_s = self._white_smoother.update(whiteness_target, dt)
        effective_saturation = clip(cfg.saturation * (1.0 - whiteness_s))

        # Continuous, slowly-flowing hue - the "storytelling" color arc.
        if cfg.hue_source == "centroid":
            centroid = spectral_centroid_hz(frame)
            hue_range = self.config.color_mapping.hue_range
            high = 16000.0
            t = (math.log(clip(centroid, 20.0, high)) - math.log(20.0)) / (math.log(high) - math.log(20.0))
            hue_target = lerp(hue_range.hue_min_deg, hue_range.hue_max_deg, t)
        else:  # "drift": a constant slow autonomous rotation, independent of content
            self._hue_drift_deg = (self._hue_drift_deg + cfg.drift_speed_deg_per_s * dt) % 360.0
            hue_target = self._hue_drift_deg
        hue_target = (hue_target + self._hue_random_offset) % 360.0
        hue_s = self._hue_smoother_peak.update(hue_target, dt)

        self.latest_band3_levels = {
            "peak_energy": raw_energy,
            "treble_energy": treble_energy,
            "hue": hue_s,
            "value": value_s,
            "whiteness": whiteness_s,
            "peak": 1.0 if is_peak else 0.0,
        }
        color = self.color_engine.compute_peak_flash(hue_s, effective_saturation, clip(value_s))
        return {device_id: color for device_id in selected_ids}

    # -- Chase overlay: layered on top of whichever mode ran above ------------------------
    #
    # The actual position/weight/color math lives in effects/chase.py
    # (ChaseAnimator + get_chase_groups), shared with the standalone manual
    # control app - this method just wires it up to this engine's audio data.

    def _apply_chase_overlay(
        self, colors: Dict[str, Color], frame: SpectrumFrame, dt: float, wall_now: float, selected_ids
    ) -> Dict[str, Color]:
        cfg = self.config.chase
        groups = get_chase_groups(self.config.per_lamp_effects, selected_ids)
        if len(groups) < 2:
            return colors  # need at least 2 chase positions for a chase to mean anything

        beat_energy = None
        intensity_energy = None
        if cfg.sync_mode == "beat":
            beat_energy = band_energy(frame, cfg.beat_detect_low_hz, cfg.beat_detect_high_hz)
        elif cfg.sync_mode == "intensity_peak":
            intensity_energy = band_energy(frame, cfg.peak_detect_low_hz, cfg.peak_detect_high_hz)

        self._chase_animator.hue_step_override, self.hue_step_status = self._music_hue_step(cfg)

        dwell_weights = get_chase_group_dwell_weights(self.config.per_lamp_effects, groups)
        self._chase_animator.tick(
            dt,
            num_positions=len(groups),
            beat_band_energy=beat_energy,
            intensity_energy=intensity_energy,
            now_s=wall_now,
            dwell_weights=dwell_weights,
            clock_beat=self._clock_beat,
        )
        return self._chase_animator.apply(colors, groups, self._max_boosted(selected_ids))

    @staticmethod
    def _overlay_follows_music(cfg, mode: str) -> bool:
        """Chase / Group Switch: whether its hue step comes from the music
        right now. Never in Beat Sync White, where the overlays don't run."""
        return (
            cfg.enabled
            and mode != "beat_sync_white"
            and cfg.color_mode in ("hue_shift", "hue_shift_relative")
            and cfg.hue_step_source in HUE_STEP_SOURCES[1:]
        )

    def _tick_music_signals(self, frame: SpectrumFrame, dt: float, mode: str) -> None:
        """Updates the music-driven color signals (dsp.hue_step), once per
        tick, while Chase's or Group Switch's hue step, Beat Sync's spectrum
        hue / hue step or Band Colors' chord turn uses them - the note
        tracking only while one of them uses "pitch"."""
        bs = self.config.color_mapping.beat_sync
        sources = {
            cfg.hue_step_source
            for cfg in (self.config.chase, self.config.group_switch)
            if self._overlay_follows_music(cfg, mode)
        }
        if mode == "band_colors" and self.config.color_mapping.band_colors.chord_turn_deg > 0.0:
            sources.add("pitch")  # the chord turn
        if mode == "beat_sync" and bs.hue_mode == "spectrum":
            sources.add(bs.spectrum_source)
        elif mode == "beat_sync" and bs.hue_mode == "step" and bs.hue_step_source in HUE_STEP_SOURCES[1:]:
            sources.add(bs.hue_step_source)
        self._music_signals_active = bool(sources)
        if not self._music_signals_active:
            self.latest_pitch = None
            return
        pitch = None
        if "pitch" in sources:
            if self._pitch_fft is None:
                self._pitch_fft = FFTEngine(self.audio.samplerate, _PITCH_FFT_SIZE)
            self._pitch_fft.set_samplerate(self.audio.samplerate)
            long_frame = self._pitch_fft.compute(self.audio.read_latest(_PITCH_FFT_SIZE))
            features = self._pitch_features.update(long_frame)
            pitch = self._pitch_tracker.update(features.harmonic, features.freqs, features.percussive_share, dt)
        self.latest_pitch = pitch
        self._hue_step_signals.update(band_energy(frame, 20.0, 16000.0), spectral_centroid_hz(frame), pitch, dt)

    @property
    def pitch_weight(self) -> Optional[float]:
        """How much of a "pitch" source the note makes up right now, for display."""
        return self._hue_step_signals.pitch_weight if self.latest_pitch is not None else None

    def _music_hue_step(self, cfg) -> "Tuple[Optional[float], Optional[dict]]":
        """Chase's / Group Switch's (`cfg`) hue step this tick when it follows
        the music (see dsp.hue_step), else None (the fixed
        hue_shift_step_deg) - plus its status for display. Only ever a step
        between Step min and Step max, worked out afresh every tick: the
        overlays turn each tick's own colors by it, so nothing builds up."""
        if not self._overlay_follows_music(cfg, self.config.color_mapping.mode) or not self._music_signals_active:
            return None, None
        value = self._hue_step_signals.value(cfg.hue_step_source)
        step = cfg.hue_step_min_deg + (cfg.hue_step_max_deg - cfg.hue_step_min_deg) * value
        status = {
            "source": cfg.hue_step_source,
            "step_deg": step,
            "pitch": self.latest_pitch,
            "pitch_weight": self.pitch_weight,
        }
        return step, status

    def _spectrum_x(self, cfg) -> float:
        """Beat Sync spectrum mode: where in the hue range the music puts
        the color right now, 0..1 (see BeatSyncModeConfig.spectrum_source)."""
        value = self._hue_step_signals.value(cfg.spectrum_source, pitch_as="note")
        return value if value is not None else self._hue_step_signals.brightness

    # -- Group Switch overlay: discrete alternative to Chase, layered the same way ---------
    #
    # The actual position/color math lives in effects/chase.py
    # (GroupSwitchAnimator + get_group_switch_groups) - this method just
    # wires it up to this engine's audio data, mirroring
    # _apply_chase_overlay() above exactly (same sync_mode options, own
    # independent detector) except there's no dwell-weight concept here -
    # Group Switch has no continuous falloff for a dwell multiplier to shape.

    def _apply_group_switch_overlay(
        self, colors: Dict[str, Color], frame: SpectrumFrame, dt: float, wall_now: float, selected_ids
    ) -> Dict[str, Color]:
        cfg = self.config.group_switch
        groups = get_group_switch_groups(self.config.per_lamp_effects, selected_ids)
        if len(groups) < 2:
            return colors  # need at least 2 groups for switching to mean anything

        beat_energy = None
        intensity_energy = None
        if cfg.sync_mode == "beat":
            beat_energy = band_energy(frame, cfg.beat_detect_low_hz, cfg.beat_detect_high_hz)
        elif cfg.sync_mode == "intensity_peak":
            intensity_energy = band_energy(frame, cfg.peak_detect_low_hz, cfg.peak_detect_high_hz)

        self._group_switch_animator.hue_step_override, self.group_hue_step_status = self._music_hue_step(cfg)
        self._group_switch_animator.tick(
            dt,
            num_positions=len(groups),
            beat_band_energy=beat_energy,
            intensity_energy=intensity_energy,
            now_s=wall_now,
            clock_beat=self._clock_beat,
        )
        return self._group_switch_animator.apply(colors, groups, self._max_boosted(selected_ids))

    @staticmethod
    def _max_boosted(selected_ids) -> Optional[float]:
        """The overlays' boost ceiling: only on a small setup (see _SMALL_SETUP_MAX_BOOSTED)."""
        return _SMALL_SETUP_MAX_BOOSTED if len(selected_ids) <= _SMALL_SETUP_LAMPS else None
