"""Minimal color value type + HSV conversions.

Kept independent of numpy/Qt/Tuya on purpose - this is pure, easily testable
color math.
"""
from __future__ import annotations

import colorsys
from dataclasses import dataclass
from typing import Optional, Tuple


def clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * clip(t)


def circular_lerp_deg(a_deg: float, b_deg: float, t: float) -> float:
    """Interpolate between two angles (degrees, wrapping at 360) always
    taking the shortest path - a plain lerp would go the wrong way round
    whenever the two angles straddle the 0/360 boundary."""
    delta = ((b_deg - a_deg + 180.0) % 360.0) - 180.0
    return (a_deg + delta * clip(t)) % 360.0


@dataclass
class Color:
    r: float  # 0..1
    g: float  # 0..1
    b: float  # 0..1

    def clamped(self) -> "Color":
        return Color(clip(self.r), clip(self.g), clip(self.b))

    def to_rgb255(self) -> "tuple[int, int, int]":
        c = self.clamped()
        return (round(c.r * 255), round(c.g * 255), round(c.b * 255))

    def to_rgb255_exact(self) -> "tuple[float, float, float]":
        """Like to_rgb255(), but not rounded to whole numbers - for the
        bulbs' real-time control datapoint, which takes hue, saturation and
        value in finer steps than 8-bit RGB can carry (rounding to 0..255
        first makes the hue wobble by a degree or two at low brightness)."""
        c = self.clamped()
        return (c.r * 255.0, c.g * 255.0, c.b * 255.0)

    def to_hsv(self) -> "tuple[float, float, float]":
        """Returns (hue_deg 0..360, saturation 0..1, value 0..1)."""
        c = self.clamped()
        h, s, v = colorsys.rgb_to_hsv(c.r, c.g, c.b)
        return h * 360.0, s, v

    @classmethod
    def from_hsv(cls, hue_deg: float, saturation: float, value: float) -> "Color":
        h = (hue_deg % 360.0) / 360.0
        r, g, b = colorsys.hsv_to_rgb(h, clip(saturation), clip(value))
        return cls(r, g, b)

    @classmethod
    def black(cls) -> "Color":
        return cls(0.0, 0.0, 0.0)

    def distance(self, other: "Color") -> float:
        """Simple perceptual-ish distance used for the min-change threshold."""
        return max(abs(self.r - other.r), abs(self.g - other.g), abs(self.b - other.b))

    def blend(self, other: "Color", t: float) -> "Color":
        """Linear RGB blend toward `other`. t=0 -> self, t=1 -> other. Used
        by the Chase overlay to fade its highlight color in/out across
        nearby lamp positions."""
        t = clip(t)
        return Color(
            self.r + (other.r - self.r) * t,
            self.g + (other.g - self.g) * t,
            self.b + (other.b - self.b) * t,
        )


@dataclass
class WhiteTarget:
    """A target for the bulb's WHITE work_mode (DP 21="white"): brightness +
    color temperature, instead of RGB color (DP 24, work_mode="colour").
    Both are 0..1 here; `temp` is 0=warmest .. 1=coolest, mapped onto the
    device's own confirmed 0-1000 `temp_value_v2` range at send time (see
    lamps/tuya_device.py). Kept as its own type (not a Color) since the two
    work modes are mutually exclusive on the physical bulb and mean
    different things."""

    brightness: float  # 0..1
    temp: float  # 0..1, 0=warmest .. 1=coolest
    # The colour shown at the same time underneath the white (the RGB LEDs),
    # for crossfades - only bulbs driven through the real-time control
    # datapoint can show both at once (see NetworkConfig.lamp_transitions);
    # with "legacy" it's ignored and the bulb shows only the white.
    under: Optional["Color"] = None

    def clamped(self) -> "WhiteTarget":
        return WhiteTarget(clip(self.brightness), clip(self.temp), self.under)

    def distance(self, other: "WhiteTarget") -> float:
        d = max(abs(self.brightness - other.brightness), abs(self.temp - other.temp))
        if self.under is not None or other.under is not None:
            a = self.under or Color.black()
            b = other.under or Color.black()
            d = max(d, a.distance(b))
        return d

    def to_preview_color(self) -> Color:
        """A perceptually-plausible RGB approximation of this white-balance
        setting, used ONLY for UI swatches/previews (lamp tiles etc.) - the
        real bulb command sent is brightness/temp percentages via
        LampDevice.set_white(), never this RGB value."""
        # Warm (temp=0) -> a warm amber hue; cool (temp=1) -> a cool blue-white hue.
        hue = lerp(30.0, 210.0, self.temp)
        white = Color.from_hsv(hue, 0.35, self.brightness)
        if self.under is None:
            return white
        u = self.under
        return Color(clip(white.r + u.r), clip(white.g + u.g), clip(white.b + u.b))


# How a strobe burst's brightness moves from flash to flash - see strobe_wave_level().
STROBE_WAVES = ("off", "linear", "bezier")


def strobe_wave_level(index: int, flashes: int, wave: str) -> float:
    """Brightness multiplier (0..1) of flash `index` in a burst of `flashes`
    when the burst swells like a wave: it starts near dark, rises to full
    brightness in the middle and falls back toward dark. "linear": a
    straight rise and fall. "bezier": the same eased S-curve as Chase's
    falloff (smoothstep) - it lingers near dark at the ends and near full
    in the middle. Anything else ("off"): every flash at full brightness.

    The brightest flash is always at exactly 1, however few flashes there
    are; with fewer than three there's nothing to shape."""
    if wave not in ("linear", "bezier") or flashes < 3:
        return 1.0

    def triangle(i: int) -> float:
        return 1.0 - abs(2.0 * (i + 0.5) / flashes - 1.0)

    level = clip(triangle(index) / triangle((flashes - 1) // 2))
    if wave == "bezier":
        level = level * level * (3.0 - 2.0 * level)
    return level


# The dimmest a colour strobe's flash gets with the wave on, of its peak.
COLOR_STROBE_WAVE_FLOOR = 0.5


@dataclass(frozen=True)
class StrobeBurst:
    """A short run of white flashes on top of whatever colour a lamp is
    showing (the pulse sequencer's strobe) - or, with `colors`, of colour
    flashes with dark in between (a colour strobe). The whole burst is handed to a
    lamp's worker in advance as absolute times, and every lamp gets the same
    ones - so the lamps flash together, each on/off sent the moment it's due
    instead of waiting for the next engine tick or command-rate slot (see
    LampWorker._run_strobe)."""

    start: float  # time.perf_counter() at which the first flash turns on
    period_s: float  # from one flash to the next
    on_s: float  # how long the white stays on in each flash
    flashes: int
    brightness: float  # 0..1 white brightness (of the brightest flash)
    temp: float = 1.0  # 0=warmest .. 1=coolest (cool white lights up fastest)
    wave: str = "off"  # see STROBE_WAVES: the brightness swells and fades over the burst
    # Per flash, 0..1 of `brightness` - in place of the wave (a flash strobe
    # following the white pulse it replaces). None = the wave.
    levels: Optional[Tuple[float, ...]] = None
    # Per flash, the colour the RGB LEDs flash (0..1 at full strength,
    # scaled by brightness_at): a colour strobe - each flash that colour
    # alone, the white LEDs off, and dark between the flashes. None = white
    # flashes over the show's colour.
    colors: Optional[Tuple[Tuple[float, float, float], ...]] = None
    # Per flash, the seconds it's on - in place of on_s (the strobe's
    # accents: a strong flash held longer, on into the slots after it, a
    # weak one cut short). 0 = a rest: that flash isn't played (too faint
    # to show, or its slot taken by the flash before it holding on). Never
    # overlapping: each ends at least a command interval before the next
    # one starts. None = on_s for every flash.
    lengths: Optional[Tuple[float, ...]] = None

    def color_at(self, index: int) -> Optional[Color]:
        """The colour flash `index` shows (a colour strobe), None for white flashes.

        With the wave a colour flash swells from COLOR_STROBE_WAVE_FLOOR, not
        from dark: a colour strobe goes dark between its flashes instead of
        keeping the show's colour, so flashes near dark at its ends would
        read as the light show cutting out (white flashes keep the colour
        underneath, so theirs can start from dark)."""
        if not self.colors:
            return None
        r, g, b = self.colors[max(0, min(len(self.colors) - 1, index))]
        if self.levels:
            k = self.brightness_at(index)
        else:
            wave = strobe_wave_level(index, self.flashes, self.wave)
            k = self.brightness * (COLOR_STROBE_WAVE_FLOOR + (1.0 - COLOR_STROBE_WAVE_FLOOR) * wave)
        return Color(r * k, g * k, b * k)

    def brightness_at(self, index: int) -> float:
        """White brightness of flash `index`."""
        if self.levels:
            return self.brightness * self.levels[max(0, min(len(self.levels) - 1, index))]
        return self.brightness * strobe_wave_level(index, self.flashes, self.wave)

    def index_at(self, now: float) -> int:
        """Which flash `now` falls in (clamped to the burst) - with `lengths`,
        the last one played by then (a held flash runs on over the rests after it)."""
        if self.period_s <= 0.0:
            return 0
        index = max(0, min(self.flashes - 1, int((now - self.start) // self.period_s)))
        if self.lengths is not None:
            played = next((i for i in range(index, -1, -1) if self.sounds(i)), None)
            if played is not None:
                return played
        return index

    def on_length(self, index: int) -> float:
        """How long flash `index` is on (0 = a rest)."""
        if self.lengths is None:
            return self.on_s
        return self.lengths[max(0, min(len(self.lengths) - 1, index))] if self.lengths else 0.0

    def sounds(self, index: int) -> bool:
        """Whether flash `index` is played (not a rest)."""
        return self.on_length(index) > 0.0

    def on_time(self, index: int) -> float:
        return self.start + index * self.period_s

    def off_time(self, index: int) -> float:
        return self.on_time(index) + self.on_length(index)

    @property
    def end(self) -> float:
        """When the last flash turns off."""
        last = max(0, self.flashes - 1)
        if self.lengths is not None:
            last = next((i for i in range(last, -1, -1) if self.sounds(i)), None)
            if last is None:
                return self.start  # nothing played
        return self.off_time(last)

    def is_on(self, now: float) -> bool:
        if self.flashes <= 0 or self.period_s <= 0.0 or now < self.start or now >= self.end:
            return False
        if self.lengths is None:
            return (now - self.start) % self.period_s < self.on_s
        index = self.index_at(now)
        return self.sounds(index) and self.on_time(index) <= now < self.off_time(index)
