# Airam Music Lights
![Airam Music Lights Demo](airam_demo.gif)

A real-time music light show for **Airam SmartHome Smart PAR16 RGB GU10** Wi-Fi spotlights:
every lamp at once and in sync, controlled over your **local network** - no cloud at
runtime, no phone app. Windows (ready-made build) and Linux (from source).

In a dark room **eight spots are already enough for a stunning show** - the
[demo videos](#demo-videos) were filmed with that many. One or two lamps are taken into
account as well: the show adapts so that the beat still pulses and the white flashes don't
take over ([Quick start, step 4](#quick-start)).

**[Download for Windows](https://github.com/juhaj77/tuya-music-sync/releases/latest)** ·
[Quick start](#quick-start) · [Suomeksi](#suomeksi) · [Demo videos](#demo-videos) ·
[Troubleshooting](#troubleshooting)

## Contents

- **[Quick start](#quick-start)** - from download to a running show in six steps
- [What it does](#what-it-does) · [Suomeksi](#suomeksi) · [Demo videos](#demo-videos)
- **Getting started**
  - [Installation](#installation) - Windows build, or from source on Windows / Linux
  - [Getting the lamps' local keys](#getting-the-lamps-local-keys)
  - [Testing one lamp](#testing-one-lamp)
- **User manual**
  - [The window](#the-window) - tabs, collapsible sections, greyed-out settings
  - [Visualizer tab](#visualizer-tab) - audio, mode, Quick Controls
  - [Devices & Setup tab](#devices--setup-tab) - lamps and their place in the effects
  - [Color Mapping tab](#color-mapping-tab) - each colour mode's own settings
    - [Beat Sync](#beat-sync) - beat detection, colour, between beats, per-beat pulses
    - [Beat Sync White](#beat-sync-white) · [Peak Flash](#peak-flash) · [Color Steps](#color-steps) · [Band Colors](#band-colors)
    - [Global settings](#global-settings) - lamp transitions, command rate
    - [Presets and built-in looks](#presets-and-built-in-looks)
  - [Global Effects tab](#global-effects-tab) - what every colour mode shares
    - [Rhythm - the shared beat clock](#rhythm---the-shared-beat-clock)
    - [Chase & Group Switch](#chase--group-switch) - [Chase](#chase) · [Group Switch](#group-switch)
    - [Dark and white pulses](#dark-and-white-pulses) - the same in every mode
    - [Pulse sequencer](#pulse-sequencer) - patterns, group walk, [strobe](#strobe), [flash strobe](#flash-strobe), [color sweep](#color-sweep), [dark sweep](#dark-sweep)
  - [Real Time tab](#real-time-tab) - the show played by hand: [the stage](#the-stage), [tools](#tools), [looks](#looks-and-the-palette), [pads](#pads)
  - [Info panel](#info-panel) · [Diagnostics tab](#diagnostics-tab)
  - [Manual control app](#manual-control-app) - colours, white, chase and ambient scenes without music
  - [Settings and log files](#settings-and-log-files)
- **[Troubleshooting](#troubleshooting)** - lamps without a place, a lamp that won't respond or
  ignores the show, late flashes, crashes
- [Technical reference](#technical-reference) - architecture, what's confirmed about the bulbs, update rates, tests
- [License](#license) (MIT)

---

## Quick start

1. **Install.** Download `AiramMusicLights-*-windows-x64.zip` from the
   [Releases page](https://github.com/juhaj77/tuya-music-sync/releases/latest) and unzip it
   anywhere ([other options](#installation)).
2. **Get the lamps' local keys** - a one-time step through a free Tuya developer account:
   pair the lamps in the **Smart Life** app (not Airam SmartHome), then run
   `AiramSetupWizard.exe`. It writes the lamps into the app's settings.
   [Step by step](#getting-the-lamps-local-keys).
3. **Check the lamps.** Start `AiramMusicLights.exe` and open **Devices & Setup**: every lamp
   should show *Online*. **Test Selected** cycles them red, green, blue and white.
4. **Give each lamp its place** in the lamp list - a *Chase order* (0, 1, 2, ... round the
   room) and an *Effect group* ([details](#devices--setup-tab)). The default show is tuned
   for several lamps: Chase walks the Chase order, Group Switch and the white flashes walk
   the Effect groups.
   > **Small setup** (one or two lamps, or all lamps in one spot)? The default show copes:
   > Chase and Group Switch step aside when they have nothing to move round (one lamp, or a
   > highlight / active group on every lamp); on one or two lamps their brightness boost lifts
   > the level between flashes only part of the way, so the beat still pulses under the
   > highlight; and the pulse sequencer's white flashes get
   > shorter, at most one a bar and only while the music hits, so they don't take over the
   > lamps. With several lamps give them a Chase order and Effect groups anyway - without
   > them every white flash lands on every lamp at once.
5. **Play.** On the **Visualizer** tab keep the source on *Loopback*, play some music,
   check the level meter moves, and press **Start Music Visualization**.
6. **Tune.** The **Quick Controls** on the Visualizer tab hold the most useful settings of the
   selected mode. Everything else is on the Color Mapping (each mode's own settings) and
   Global Effects (what every mode shares) tabs, in sections that start closed - open only
   the feature you want to change.
   **Presets -> Built-in look** offers ready-made looks.

**What a fresh install plays:** *Beat Sync* on the shared beat clock, the colour following
the notes' pitch and travelling across the lamps hit by hit; the pulse sequencer walking
true-white flashes on a 16th-note groove over 16-bar phrases - one phrase through the lamp
groups, the next round the Chase order (two opposite lamps at a time) - dark stutters in
the phrase fills, colour sweeps, a dark sweep into each new phrase, colour strobe rolls
stepping round a neon palette with the beat (accented where the music hits), and colour
flash strobes; Chase turning each lamp's hue with the music and Group Switch flashing the
complementary colour; lamps updated 50 times a second. The other colour modes and the Real
Time tab's tools start from tuned settings too (the author's, 2026-12-06).
Whatever counts lamps - Chase's width and steps, the sweeps' width - is set as a share of
the loop (**Scale with the lamp count**), so the look is the same on 4 lamps or 16 as on
the author's 8.

> **Photosensitivity warning:** the strobe and flash strobe flash at rates that can
> trigger seizures in people with photosensitive epilepsy.

## What it does

- **Every lamp in sync, locally** - loopback audio from the PC (or a microphone) and the
  Tuya LAN protocol; no cloud round-trip, no phone app once set up. Any number of lamps.
- **Five colour modes** - **Beat Sync** (the main mode: a flash on every hit, timed by the
  shared beat clock), Beat Sync White, Peak Flash, Color Steps and Band Colors.
- **Pulses in every mode** - the pulse sequencer places dark breaths, true-white flashes
  walking round the room, strobes and colour sweeps on the beat grid, with the same
  settings in every colour mode (Beat Sync White takes the dark ones).
- **Real white flashes** - the bulbs' own white LEDs, warm, cool or gliding between.
- **Chase and Group Switch overlays** - a highlight travelling round the room, or lamp
  groups taking turns, on top of any colour mode.
- **Play it by hand** - the Real Time tab is an instrument on top of the running show:
  swipe a brush of animated colour over the lamps where they stand in the room, pull a
  curtain of the complementary colour across them, and play strobes, sweeps, bursts and
  blackouts from pads or the keyboard.
- **Info panel** - tempo, beat, phrase, loudness, note and key, and a live timeline of
  the sequencer's pulses.
- **Manual control app** - colours, white balance, chase and synchronized ambient scenes
  without music.
- **Never loses your settings** - autosaved every 20 s; keeps the PC from idle-sleeping
  while open.

**Compatibility:** developed and tested with Airam SmartHome Smart PAR16 RGB GU10 spots.
Nothing in the app is specific to that model, so other Tuya-based RGB bulbs (e.g. Airam
SmartHome E27 RGB bulbs, other Smart Life / Tuya bulbs) *should* work - untested so far;
please open an issue and tell whether yours did.

## Suomeksi

**Airam Music Lights** on Windows-sovellus (toimii lähdekoodista ajettuna myös Linuxilla),
joka synkronoi **Airam SmartHome -älylamput** (Smart PAR16 RGB GU10 -kohdevalot)
musiikkiin reaaliajassa: valot vaihtavat väriä ja välähtävät musiikin tahdissa. Sovellus
ohjaa lamppuja suoraan kotiverkon kautta ilman pilvipalvelua, ja kaikkia lamppuja yhtä
aikaa ja synkronoidusti - toisin kuin Airam SmartHome -sovelluksen oma musiikkitila, joka
toimii vain yhdellä lampulla kerrallaan. Pimeässä jo kahdeksan kohdevaloa saa aikaan
päräyttävän näköisen valoesityksen, mutta myös yhden ja kahden lampun käyttö on huomioitu:
esitys mukautuu niin, että biitti sykkii yhä eivätkä valkoiset välähdykset jyrää kaikkea
alleen. Mukana on myös erillinen sovellus valojen käsiohjaukseen (värit, valkoinen valo,
kiertävä valo, tunnelmavalaistus) ilman musiikkia.
Muiden Tuya-pohjaisten RGB-lamppujen (esim. Airamin E27-älylamput) pitäisi toimia myös,
mutta niitä ei ole vielä testattu. Valmis Windows-versio löytyy
[Releases-sivulta](https://github.com/juhaj77/tuya-music-sync/releases/latest), ja
[Quick start](#quick-start) kertoo käyttöönoton vaiheet.

## Demo videos

Recorded on real hardware: **8 Airam spots**, 4 in the ceiling and 4 along the walls, all in
**Beat Sync** mode with the **strobe** on, filmed on a **Xiaomi 14T in Pro mode** (so the
camera doesn't fight the lights with auto exposure and white balance).

| Video | Length | Ver | FPS | Base hue | Chase overlay | Group Switch | White pulse |
|:--|:-:|:-:|:-:|:--|:--|:--|:--|
| [**Deep Purple**](https://github.com/juhaj77/tuya-music-sync/releases/download/v1.16/Deep_Purple.mp4) | 1 min | 1.16 | 30 | step<br>from **pitch** | 2 rotators, width 2 linear<br>relative, from **`intensity_brightness`** | complementary<br>**fade across groups** | rotation |
| [**Mix - hue relative**](https://github.com/juhaj77/tuya-music-sync/releases/download/v1.15/Mix_hue_shift_relative.mp4) | 1 min | 1.15 | 30 | step<br>fixed | on<br>relative, fixed step | complementary<br>active group only | on |
| [**Group**](https://github.com/juhaj77/tuya-music-sync/releases/download/v1.14/group_GitHub.mp4) | 30 s | 1.14 | 60 | step<br>fixed | off | complementary<br>3 groups | group walk<br>backward |
| [**Chase**](https://github.com/juhaj77/tuya-music-sync/releases/download/v1.14/chase_GitHub.mp4) | 30 s | 1.14 | 60 | step<br>fixed | forward | off | rotation<br>backward |
| [**Mix - hue from pitch**](https://github.com/juhaj77/tuya-music-sync/releases/download/v1.16/Mix_hue_from_pitch.mp4) | 33 s | 1.16 | 60 | step<br>from **pitch** | on, short switch fade<br>relative, fixed step | complementary<br>active group only | rotation |

- **Deep Purple** - Amon Tobin, a change from the electronic music of the other clips, and
  the lights go along with it surprisingly well. The louder and brighter the sound, the
  further Chase turns the highlighted lamps away from the room's base colour (34-151
  degrees). Only this video has **Fade across groups** on.
- **Mix - hue relative** - with Chase in `hue_shift_relative` each lamp's own hue is only
  nudged, so Group Switch's groups hold together much better than with the other Chase
  colour modes. The back wall's row of lamps shows the hue variation moving left to right.
- **Mix - hue from pitch** - each beat the base hue moves on by a step set by the note that
  stands out: small near the song's key note, a big jump on a note with more tension. In
  33 seconds the room goes round the whole colour circle.

(The videos are Release assets: GitHub's file viewer won't preview videos over a few MB.)

---

# Getting started

## Installation

### Windows: ready-made build (no Python needed)

Download the latest `AiramMusicLights-*-windows-x64.zip` from the
[Releases page](https://github.com/juhaj77/tuya-music-sync/releases/latest), unzip it
anywhere and run the exes inside the folder - keep them together, they share the
libraries next to them:

| Exe | What it is | From source |
|---|---|---|
| `AiramMusicLights.exe` | the music app | `python main.py` |
| `AiramManualControl.exe` | the [manual control app](#manual-control-app) | `python manual_control.py` |
| `AiramSetupWizard.exe` | the one-time [local key setup](#getting-the-lamps-local-keys) | `python tools\setup_wizard.py` |

The build isn't code-signed, so SmartScreen may warn about an unrecognized app: **More
info -> Run anyway**. Updating: unzip the new version over the old one or next to it - your
settings live elsewhere ([Settings and log files](#settings-and-log-files)) and are kept.

### Windows: from source

Requires **Python 3.10+**.

```powershell
git clone https://github.com/juhaj77/tuya-music-sync.git
cd tuya-music-sync
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

To build the exes yourself (output in `dist\AiramMusicLights\`):
`pip install pyinstaller`, then `pyinstaller airam_lights.spec`.

### Linux: from source

Requires **Python 3.10+** and **PulseAudio**, or **PipeWire** with `pipewire-pulse` (what
current Ubuntu, Fedora and Debian run out of the box). There is no ready-made Linux build.

```bash
git clone https://github.com/juhaj77/tuya-music-sync.git
cd tuya-music-sync
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

The same `requirements.txt` serves both systems (pip picks PyAudioWPatch on Windows,
`soundcard` on Linux). What differs on Linux:

- **Audio:** *Loopback* lists each output's **monitor** source ("Monitor of ..."), by default
  the one of your default output; *Microphone* lists the recording devices.
- **Settings and logs** are in `~/.config/AiramMusicLights/` (or under `$XDG_CONFIG_HOME`)
  wherever this README says `%APPDATA%\AiramMusicLights\`.
- **Commands** here are written for PowerShell: use `python3` and forward slashes.
- **Keep-awake** uses a `systemd-inhibit` lock; without systemd-logind the PC may still
  auto-suspend.

Linux support is newer: audio capture is verified against a PulseAudio server, but not yet
on PipeWire or real sound hardware, and keep-awake is untested on a real desktop. Please
report what you find.

## Getting the lamps' local keys

The lamps only accept local commands encrypted with their own `local_key`, which Tuya
never sends over the LAN. It's fetched once from the Tuya cloud; after that everything is
local.

> **Pair the lamps with the Smart Life app** (Tuya's own), not Airam SmartHome - an Airam
> SmartHome account can't be linked to the Tuya developer platform. Remove the lamps from
> the Airam app first if they're paired there.

1. Create an account at <https://iot.tuya.com> and a **Cloud Development** project (a
   region near you, e.g. Central Europe).
2. In the project, subscribe to the **IoT Core** and **Authorization** APIs (Service API -
   both free).
3. **Cloud -> \[your project\] -> Devices -> Link Tuya App Account**: scan the QR code with
   the **Smart Life** app (scan icon on the Me / Home tab) using the account the lamps are
   paired to. The lamps should now be listed in the project.
4. Run `AiramSetupWizard.exe` (or `python tools\setup_wizard.py`). It asks for the
   **Access ID** and **Access Secret** (the project's Overview page), the **data center
   region** and your account UID (next to the linked app account).
5. The wizard downloads every lamp's key and imports the lamps into the app's settings
   (`%APPDATA%\AiramMusicLights\config.json`) without printing the keys. It also leaves
   tinytuya's `devices.json` (with the keys) in the folder you ran it from - delete it if
   you don't want it lying around; keep `tinytuya.json`, which lets the app
   [fetch a changed key by itself](#a-lamp-wont-respond).

Already have the keys from other tools (e.g. Home Assistant's Tuya Local)? Add the lamps
by hand: Devices & Setup -> **Add Device Manually** (device ID, IP, local key, version).
**Scan Network** there, or `python tools\scan_devices.py`, finds the lamps' IPs and IDs.
Snags met during development (the "use the correct app" QR block, "data center is
suspended") and their workarounds are in `DEVICE_NOTES.md`.

## Testing one lamp

Optional, from source: proves local control works before anything else.

```powershell
python tools\phase1_test.py --device "Lamp 1"
# or without the config file:
python tools\phase1_test.py --ip 192.168.1.50 --id eb3f... --key 0123456789abcdef
```

It prints whether the lamp is online, the **raw datapoints** it actually returned, the
detected bulb type (see `DEVICE_NOTES.md`) and the command latency, then cycles the lamp
red -> green -> blue -> white.

---

# User manual

## The window

Six tabs - **Visualizer**, **Devices & Setup**, **Color Mapping**, **Global Effects**,
**Real Time**, **Diagnostics** - and the [info panel](#info-panel) under them, which stays
put on every tab. Four of them set up a show that runs by itself; **Real Time** is the one
you play by hand, on top of it.

- **Sections.** Features are collapsible sections: a header with the feature's name and,
  if it can be switched on or off, its switch. Click the name (or the chevron) to open it.
  Every section starts closed; which ones you leave open is remembered.
- **Why is this setting greyed out?** A setting that does nothing in the current
  combination is greyed out, with the reason at the start of its tooltip - e.g. Beat
  Sync's own beat detection while it follows the shared clock. A section whose feature
  can't run right now says why in its header, in orange, even when closed.
- **Tooltips everywhere** - hover any setting for what it does.

## Visualizer tab

![Visualizer tab: the spectrum, the mode, Stop Music Visualization and Beat Sync's Quick Controls, with the info panel at the bottom](Visualizer.png)

From top to bottom:

1. **Source** - *Loopback* (what the PC plays, the default) or *Microphone* (room sound;
   it has its own gain slider, since microphones are much quieter).
2. **Level** and **Spectrum** show the sound coming in.
3. **Mode** - the colour mode ([Color Mapping tab](#color-mapping-tab) describes each).
4. **Start Music Visualization** (Stop while it runs), with *Running* / *Stopped* under it.
5. **Quick Controls** - the settings worth reaching for first.

In the picture: Beat Sync running, scrolled down past the Source and Level rows. The
Quick Controls show Beat Sync's own settings; *Beat detector sensitivity* is greyed out
because Beat Sync follows the shared beat clock. At the bottom is the
[info panel](#info-panel).

**Quick Controls** are *Brightness*, *Saturation* and *Beat clock sensitivity* (every mode),
plus a few of the selected mode's own settings, which change with the mode:

| Mode | Quick settings |
|---|---|
| Beat Sync | Beat detector sensitivity, Hit sensitivity, Sustain brightness, Brightness decay, Hue snap speed |
| Beat Sync White | Beat detector sensitivity, Hit sensitivity, Sustain brightness, Brightness decay, Temp snap speed |
| Peak Flash | Peak sensitivity, Flash decay, Whiteness amount, Color richness (hue flow), Baseline brightness min |
| Color Steps | Bass influence, Mid influence, Treble influence, Hits per step, Hue snap speed |
| Band Colors | Color focus, Chord turn, Range memory, Band release |

Each is the same setting as in the Color Mapping tab (*Beat clock sensitivity*: the Global
Effects tab) - change it in either place and the other follows. **More ... settings in
Color Mapping** opens the mode's page there.

**Four sensitivities** - they are different things:

| Setting | What it sets | Used when |
|---|---|---|
| **Beat clock sensitivity** | the [shared beat clock](#rhythm---the-shared-beat-clock) (Global Effects -> Rhythm) | Beat Sync / Beat Sync White follow the clock (the default); Color Steps; the pulse sequencer, in any mode; Chase / Group Switch with speed source `clock`. Greyed out when nothing does. |
| **Beat detector sensitivity** | Beat Sync's / Beat Sync White's own beat detector | only when that mode does *not* follow the clock (greyed out otherwise) |
| **Hit sensitivity** | which beats flash in Beat Sync / Beat Sync White | always in those modes, with either beat source |
| **Peak sensitivity** | Peak Flash's peak detector | Peak Flash (it never uses the clock) |

For the beat clock, beat detector and peak sensitivities, **higher = fewer, clearer hits**.
*Hit sensitivity* goes the other way: **higher = more flashes**.

## Devices & Setup tab

![Devices & Setup tab: eight lamps with their Chase order, Chase dwell, Effect group and True white multiplier](DevicesAndSetup.png)

**The lamp list** - one row per lamp (hover a column title for its details):

| Column | What it is |
|---|---|
| ☑ | the lamp takes part in the show (**Select All** / **Clear** below the list) |
| dot, **Status**, **Latency** | online (green) or not answering (red), and how long its last answer took |
| **Lamp**, **IP** | name and address (**Edit Selected** to change them) |
| **Now** | the colour the lamp was last actually sent, updated many times a second - true white shows as a pale tint |
| **Chase order** | its position in the [Chase](#chase) rotation, 0-based. Lamps with the same number act as one position; *Off* = not in the chase. The sequencer's [color sweep](#color-sweep) and its `chase_order` white walk use the same order. |
| **Chase dwell x** | how long the Chase highlight lingers at this position (1.0 = even). Lower it for a position with several lamps, which otherwise seems to hold the highlight longer. |
| **Effect group** | its group for [Group Switch](#group-switch) and the sequencer's white walk - independent of the Chase order. *Off* = in no group. |
| **True white x** | multiplies this lamp's true-white brightness (white pulses, sequencer flashes, strobes): 0.5 = half. Give a whole group the same value to balance it against the others. |

In the picture: eight lamps round the room in Chase order 0-7, in three Effect groups; the
lamps of group 0 have a longer Chase dwell, and some lamps' true white is turned down.

**Buttons:**

- **Add Device Manually**, **Scan Network** (finds IPs and IDs - the key you add yourself),
  **Edit Selected**, **Remove Selected**.
- **Test Selected** cycles the selected lamps red -> green -> blue -> white; **Refresh
  Status** asks every lamp's state again now.
- **Refresh keys from Tuya cloud** - re-fetches every lamp's local key (after a lamp was
  reset and re-paired).
- **Lamp groups** - save the current selection under a name (**Save Current Selection
  As...**, e.g. "Ceiling") and select it again with **Apply Group**.

A lamp that stops answering is handled automatically - see
[A lamp won't respond](#a-lamp-wont-respond).

## Color Mapping tab

![Color Mapping tab: a colour mode's page](ColorMapping.png)

Each colour mode's own settings: a page per mode, then the **Global** section and
**Presets**. What every mode shares - the shared beat clock, Chase and Group Switch, the
pulses and the pulse sequencer - is on the [Global Effects tab](#global-effects-tab).

The page shown doesn't have to be the running mode: a **green dot** beside a mode's name
marks the running one, and the info panel at the bottom names it too. The other modes have
a **grey dot**: click it to turn that mode on, and the green dot moves there and its page
opens. It's the same as picking the mode on the Visualizer tab. Clicking a mode's name only
opens its page, and changes on another mode's page don't show on the lamps until you turn
that mode on.

### Beat Sync

The main mode: on every hit the lamps flash a fully saturated colour, then fade toward a
dim *Sustain brightness* until the next hit - a percussive flash-and-decay that makes the
rhythm obvious. The beats (the shared clock's, or Beat Sync's own detector's) time the
flashes, but only the beats with a hit flash, as brightly as they hit: a pounding
four-on-the-floor flashes on every beat, a half-time kick on every second, and a quiet
passage or a breakdown doesn't pulse at all, though the clock keeps the beat going through
it.

How it knows: each beat's hit is scored by how far the bass (the beat detection band) rose
from the dip before it and how loud it was, both against the song's own recent hits - the
way Band Colors measures its bands. The beats expect their hits from the pattern they've
been coming in - every beat, every second beat, beats 1 and 4 of a bar... - so a flash
still goes out on time, ahead of the hit by the clock's lead time. A hit no beat expected
(the drop after a break) flashes as it lands, and from then on the beats expect it again.
Its page has these sections:

**Beat detection** - Beat Sync's own detector (band, *Beat detector sensitivity*, *Min
interval*, *Min energy floor*). Used only when Beat Sync doesn't follow the shared clock.

**Colour on the hit** - how each new colour is picked (*Hue mode*):

- `random` - a new hue on every change, at least *Min hue jump* away from the last one.
- `step` - moves on by a fixed angle (*Hue step*; 137.5° is the golden angle: well-spread
  colours that don't repeat for a long time). With **Hue step from** anything but `fixed`,
  the music sets each step between *Step min* and *Step max*:
  - `intensity` - small steps in quiet parts, big contrasting jumps in a chorus;
  - `brightness` - bass-heavy vs bright sound;
  - `intensity_brightness` - both;
  - `pitch` - the tension of the note that stands out in the song's key; it glides over
    to `intensity_brightness` when no note stands out.
- `spectrum` - the music picks the colour, spread over the *Hue range* (from .. to). *Spectrum
  from* `pitch` (default) follows the standing-out note on the circle of fifths, so related
  notes and chords get neighbouring colours; during drums, noise or a droning note it
  glides over to `intensity_brightness`. Every source is measured against the song's own
  recent range, so all music uses the whole hue range. The line under *Hue mode* shows the
  note, the key and how much of the colour comes from the pitch.

**Hit sensitivity** (default 1.25) - how soft a hit can be and still flash. It multiplies how
far the bass rose on each beat, so at 2 half the rise does the same, and every hit flashes
brighter. Raise it if the lamps sit idle while the music plays on; lower it if they pulse on
every beat. From about 2.5, even a held chord's wobble starts to flash.

**Hits per change** - how many hits it takes to change the colour; there's no fixed count
of beats. 1 = every full-strength hit gets a new colour (a half-strength hit counts a
quarter), so a four-on-the-floor changes it on every beat and a half-time kick on every
second; 4 = about once a bar on a four-on-the-floor; a quiet passage never changes it. The
line under it shows the pattern the hits come in, the last hit and how close the next change
is. Then the flash itself: *Saturation*, *Flash brightness* (on a full-strength hit; softer
hits flash lower), *Sustain brightness* (the level between hits and through a quiet
passage), *Hue snap speed* (how fast the colour changes to the new hue - low = a snap,
high = a fade), *Brightness attack* and *Brightness decay* (how slowly the flash fades back
to Sustain brightness).

**Between hits** - what moves after each flash, either, both or neither:

- **Fade brightness** (on) - the flash fades toward *Sustain brightness* over *Brightness
  decay* (both in the section above). Off: the brightness stays at *Flash brightness* (on RGB+CCT bulbs the coloured
  LEDs are much dimmer than the white ones, so this keeps the colour at full strength).
- **Glide hue** - after each colour change the colour travels *Glide distance* degrees
  toward the next colour, and the next change lands on it. *Glide timing* `beat` moves
  evenly until the next change is due (as far apart as the recent changes came - the colour
  wheel turns with the music) and waits at the end through a quiet passage; `decay` moves on
  with each flash's decay - a quick sweep right after the hit. A distance about the Hue step
  arrives exactly at the next colour; 360 is a full rainbow every change. Gliding sends
  commands continuously, capped by *Lamp command rate*.

**Across the lamps** - along the lamps' *Chase order* (Devices & Setup tab; without one every
lamp shows the same colour, and lamps outside it go with the first). The flash stays on every
lamp at once: only the colour travels (`effects/hit_wave.py`).

- **Wave length** - how many hits a new colour takes from the first lamp to the last, counted
  as in *Hits per change*. Only the hits move it: a beat with no hit moves nothing, and through
  a quiet passage the wave waits where it is. 1 = every lamp on the same hit. With *Hits per
  change* 4 and Wave length 4 one colour crosses the room at a time; with *Hits per change* 1 a
  new colour starts on every hit and the older ones move on down the line. It runs along the
  Chase order; Chase's *Reverse direction* turns it round. With *Glide hue*, a lamp the new colour hasn't
  reached yet carries on gliding from the one before.
- **Hue spread** - fans the lamps out over this many degrees, so the room shows neighbouring
  colours.

**Per-hit pulses** - Beat Sync can also roll [dark and white pulses](#dark-and-white-pulses)
on its own hits, without the sequencer. In those two sections (Global Effects tab), shown
only while Beat Sync is the mode:

- *Dark / White pulse probability* - the chance per beat.
- **Dark / White pulse on** - `random` (any beat), `accent` (the hardest hits) or `downbeat`
  (bar starts) - the latter two need the shared clock.
- **True white lamps** - which lamps a white flash lands on: `all`, the lamps under the
  `chase` highlight, the active Group Switch `group`, or `rotate` - its own walk one lamp on
  per flash through the Chase order.

A dark pulse rolled on a hit starts on it - the app can't see a beat coming - and the flash
comes when the dip ends. A dark pulse with no hit under it (the sequencer's on a quiet beat)
just dips and comes back, without a flash. With the [pulse sequencer](#pulse-sequencer) running, the sequencer
places the pulses instead and these settings are greyed out.

### Beat Sync White

Beat Sync's flash-and-decay, but on the bulb's **white** LEDs: brightness and colour
temperature instead of colour - the lamps stay white and move warm <-> cool on the hits. As
in Beat Sync only the beats with a hit flash, as brightly as they hit.

- **Temperature mode** - `random` picks a new temperature at least *Min temp jump* away;
  `alternate` ping-pongs between *Temp range min (warm)* and *max (cool)*.
- **Hit sensitivity** - how soft a hit can be and still flash, as in Beat Sync.
- **Hits per change** - how many hits it takes to change the temperature, as in Beat Sync:
  1 = every full-strength hit, higher = fewer changes so it doesn't flicker warm-cool on
  every hit (4 = about once a bar on a four-on-the-floor); a quiet passage never changes it.
  *Temp snap speed* - how fast it moves to the new temperature, toward warm as fast as
  toward cool.
- **Dark pulses** - with the [pulse sequencer](#pulse-sequencer) running it takes the
  sequencer's dark pulses (only those), shaped by the shared
  [Dark pulses](#dark-and-white-pulses) section; otherwise its own per-beat ones (*Dark
  pulse probability*, *duration*, *depth*).
- **Dark sweep** - the sequencer's [dark sweep](#dark-sweep) runs round the lamps here too,
  dimming the white.

Chase and Group Switch don't run in this mode (a hue overlay has nothing to work on in
white). The white control path is the least verified part against real hardware - see
[what's confirmed](#local-control-whats-confirmed).

### Peak Flash

A softer, continuous cousin of Beat Sync:

- Reacts to peaks across the **whole spectrum** (kicks, snares, vocal hits), with *Peak
  sensitivity*.
- Blends toward **white** with the treble (cymbals, hi-hats, sibilance; *Whiteness amount*,
  *White attack/release*), back to full colour when it drops.
- Brightness **tracks the overall loudness** between *Baseline brightness min/max*, with a
  *Flash brightness* boost on each peak that decays (*Flash attack*, *Flash decay*).
- The hue never snaps: it **flows** - a slow rotation (`drift`, *Drift speed*) or following
  the spectral centroid over the *Hue range* (`centroid`). **Color richness (hue flow)** (up to ~15 s) sets how
  slowly: high values unfold a slow, rich colour story over a song section.

With the [pulse sequencer](#pulse-sequencer) on, its pulses play on top - as in the
modes below.

### Color Steps

The colour walks around the wheel, pushed along by what the music plays, and each new colour
rolls across the room. No colour belongs to anything here: the bass, the mids and the treble
all push the same hue, so where it goes depends on what has been playing
(`effects/color_steps.py`).

- **Band peaks** charge the next step. A peak is a band's level rising from the dip before it,
  against that band's own strongest rises lately, so an ordinary hit counts in full in a loud
  and a quiet mix alike.
  - **Bass / Mid / Treble influence** - how much a full-strength peak in the band counts, in
    hits. 0 = that band doesn't move the colour at all (nor show in the brightness). With
    only *Treble influence* up, the hi-hats walk the colour; with only *Bass influence*, the
    kick and the bass line.
  - **Hits per step** - how much charge a step takes: low = a step on nearly every beat, high =
    one every bar or so. The charge leaks away slowly. No peaks, no steps.
  - **Bass / mid split**, **Mid / treble split** - the bands, as in Band Colors.
- **The step** goes out on the [shared beat clock](#rhythm---the-shared-beat-clock):
  - **Step on** - once charged, a step waits for the next `16th`, `8th`, `beat`, `2 beats` or
    `bar` line; a hit that fills the charge just behind the line still makes it. `peak` = at
    once, wherever the clock is. Until the clock has locked onto the tempo (or with *Lock to
    tempo* off) the steps go out on the peaks anyway. The clock alone never moves the colour.
  - **Step min / max** - how far: mostly short steps between neighbouring colours, the long ones
    when the peaks are denser and more bass-heavy than the song has been lately, and a kick
    further than a hi-hat. Steps aren't exactly equal, so a steady beat doesn't settle on a
    loop of the same few colours.
  - **Bar line boost** - added to a step on a bar's first beat: the colour jumps where the bar
    turns.
  - **Direction** - `bands`: forward until the peaks' balance shifts clearly toward the treble
    compared with the last while, then back until it shifts toward the bass, so one section
    of a song can turn back what the last one did. `forward`: always the same way.
  - **Hue snap speed** - how fast the colour gets to the step's hue: low = a snap, high = a slow
    fade over seconds, which still goes the way the steps went, round the wheel, however far it
    falls behind them.
  - **Glide** - between the steps the hue keeps moving the same way, in degrees per beat, while
    the music plays.
- **Across the lamps** - along the lamps' *Chase order* (Devices & Setup tab; without one every
  lamp shows the same colour, and lamps outside it go with the first):
  - **Wave length** - how many beats a new colour takes from the first lamp to the last, running
    the way the hue stepped. 0 = every lamp at once.
  - **Hue spread** - fans the lamps out over this many degrees, so the room shows neighbouring
    colours.
- **Brightness** - *Saturation*, *Brightness min / max*.
  - **Crest** - the share of the brightness range that belongs to the lift a step gives each lamp
    as it passes (*Crest decay*: how fast it falls back). The rest follows the bands let in by
    their influence, each against its own recent range (*Band attack / release*, through the
    Global *Response curve*). Silence fades to Brightness min.

The line at the bottom of the page shows the charge, whether a step is waiting for the clock,
and the last step. Everything on the Global Effects tab plays on top: Chase and Group Switch
take each lamp's own hue, and the [pulse sequencer](#pulse-sequencer)'s dark and white pulses,
strobes and sweeps run as in the other modes. Color Steps replaced HSV Music, whose hue followed
the spectral centroid and hardly moved on real music: a config or preset saved in it loads into
Color Steps, and its hue range stays as the *Hue range* of Beat Sync and Peak Flash.

### Band Colors

Bass, mids and treble each have a colour of their own (red, green and blue by default), and
the lamps show the band playing out the most right now: a kick turns them to the bass
colour, a chord or a voice to the mid colour, a hi-hat to the treble colour - two bands at
once to the colour between theirs (bass + treble: magenta), at full saturation rather than
a pale mix (`effects/band_colors.py`).

The trick: each band is measured against **its own recent range**, not against an absolute
level or the other bands. Loud music fills every band at once, so their raw levels rise and
fall together - which is why plain bass/mid/treble -> R/G/B (the old RGB Frequency mode)
mostly sat on one colour. Against its own range each band reads high at its own hits and
low between them, so the colour keeps moving even when everything is loud.

- **Bass / mid split**, **Mid / treble split** - the bands (30 Hz - 250 Hz - 4 kHz - 12 kHz
  by default), and **Bass / Mid / Treble colour**.
- **Color focus** - 0 = the bands' colours blend, 1 = the band out the most takes the
  colour alone, so it jumps from band to band.
- **Chord turn** (276° in a fresh install) - the whole palette turns with the music's note: its
  place on the circle of fifths, as Beat Sync's `pitch` spectrum hue uses it, so a chord
  change moves every colour along while the bands keep their places relative to each
  other. Where no note stands out (drums, noise) it follows the sound's loudness and
  brightness instead. 0 = off.
- **Range memory** (4 s) - how long each band remembers its loudest and quietest: short =
  it reacts to every hit, long = only to what stands out from the last few bars.
- **Band attack / release** - how fast a band's activity rises at its hit and falls back:
  a longer release lets a band's colour linger between hits.
- **Saturation**, **Brightness min / max** - the brightness follows the most active band
  (through the Global *Response curve*); silence fades to Brightness min. A band has to be
  audible at all to take the colour, so a near-silent band's noise can't.

The line at the bottom of the page shows how active each band is and how far the chord
turn has moved the palette. Band Colors replaced RGB Frequency and Custom: a config or
preset saved in either loads into it.

### Global settings

- **Lamp transitions** - how the bulbs take a change:
  - `direct` (default) - the real-time control datapoint (DP 28), no fade: crisp flashes,
    beats and white pulses; colour and white can show at once.
  - `smooth` (experimental) - DP 28, chosen per command: big changes (a beat's flash, a white
    flash, the strobe) land instantly, small fade and glide steps use the bulb's own short
    fade - smoother, a little slower.
  - `gradient` - DP 28 with the bulb's short fade (~0.25 s) on every change.
  - `legacy` - the persistent colour datapoint (DP 24): the bulb fades every change over
    ~0.7 s, so at dance tempo the light never arrives before the next beat. Only for bulbs
    that don't change colour with the others; bulbs without the v2 datapoint layout always
    use it.
- **Lamp command rate** - commands per second per lamp (up to 60; 50 in a fresh install).
  With `direct` every command shows as a step, so smooth fades and glides want a high rate.
- **Min change threshold** - skips sends that would barely change the colour.
- **Response curve** (`linear` / `log` / `exp2`) - reshapes the level before it becomes light,
  in Color Steps and Band Colors only: `log` brings out quiet detail, `exp2` the opposite.
- **Invert brightness** - quiet parts bright, loud parts dark, in every mode.

Colours go out at the datapoint's own resolution (hue in degrees, saturation and
brightness in 0.1 % steps), not rounded through 8-bit RGB.

### Presets and built-in looks

- **Built-in look** + **Apply** - sets the colour mode, Beat Sync, the shared clock, the pulses and
  the pulse sequencer (with its strobes and sweeps), Chase and Group Switch together; the
  line under the list says what each look does. The colours follow the music: the hue step
  from the notes or the loudness, Chase and Group Switch turning each lamp's own hue
  (`hue_shift_relative`) by a step the music sets.

  | Look | In short |
  |---|---|
  | *Groove - one color per bar* | a new colour each bar by the notes, white walking the groups on the beats, colour sweeps into phrases |
  | *Calm - slow color flow* | slow neighbouring hues, one soft white per bar, slow colour sweeps; also for music without a steady beat |
  | *Club - punchy* | big jumps when loud, white jumping between random groups, strobes, flash strobes, fast dark sweeps |
  | *Dance - white across groups* | white telling the 8-bar phrase, flash strobes along the walk, washed-out breaths, a dark sweep into each phrase |
  | *Chase focus* | only Chase moves (the sequencer off), its hue turn growing with the loudness |
  | *Group focus* | only Group Switch moves, with a short fade and the colour ramping across the groups |
  | *Strobe - rolls into the phrase* | white on 16ths building up through the phrase, strobe rolls that swell and fade |
  | *Melody - the notes pick the colors* | Beat Sync's `spectrum` hue from the notes on the circle of fifths; also for music without a steady beat |
  | *Band Colors - instruments in color* | the [Band Colors](#band-colors) mode with white on the off-beats and dark sweeps |

  Your lamp setup, Chase width, intensity and rotators, Group Switch intensity and active
  groups, what the white walk steps through, beat detection band and sensitivity, lead time,
  true-white brightness and cool ratio, the strobe's brightness and max rate, Beat Sync's
  *Between hits* (fade, hue glide) and the Band Colors palette are left as they are. *Melody*
  sets the *Hue range* to the full circle (its `spectrum` hue spreads over it). The
  strobes and flash strobes need *Lamp transitions* `direct` or `smooth`.
- **Save As...** / **Saved** + **Load** - your own presets: the whole look, including Rhythm, Chase,
  Group Switch and the lamps' Chase order. Loading one updates every setting at once.

## Global Effects tab

What every colour mode shares - one set of settings, so trying another mode keeps all of it -
in three tinted blocks:

1. **Beat clock** (teal) - the [Rhythm](#rhythm---the-shared-beat-clock) section, the shared
   beat clock. First, since everything else on the tab can follow it.
2. **Chase & Group Switch** (blue) - the two [overlays](#chase--group-switch) on top of the
   colour mode.
3. **Pulses & sequencer** (violet) - the [Dark and White pulses](#dark-and-white-pulses) and
   the [Pulse sequencer](#pulse-sequencer) with its strobes and sweeps.

The settings follow the **active colour mode** (picked on the Visualizer tab - the pulses
block names it): what it doesn't use is greyed out with the reason, and Beat Sync's own
per-beat pulse settings show only while Beat Sync is the mode.

**Live dots** - every feature's header (the strobes and sweeps inside the sequencer too) has a
dot left of its switch that shows what the feature is doing right now, like a tiny lamp, so
you can follow the show with the sections closed:

| Feature | The dot |
|---|---|
| Rhythm | Flashes on every beat, brightest on the bar's first - teal on the beat, amber on `flow`, violet on `free` |
| Chase / Group Switch | The colour of the lamps the highlight / the active group is on, pulsing each time it moves on |
| Dark pulses / Dark sweep | Goes black inside a ring of the show's colour while it dips the lamps |
| White pulses | Lights up with each white flash, warm or cool, as bright as the flash |
| Pulse sequencer | Whatever it's playing right now - a white flash, a dark pulse, the strobe or a sweep |
| Strobe / Flash strobe | The burst's flashes as they go, in their colours |
| Color sweep | The sweep's colour while it runs, pulsing from lamp to lamp |

An empty ring means switched off (or not used in this mode), grey means the show is stopped,
and a faint colour means on and waiting - the colour it showed last.

![Global Effects tab: the Beat clock block with the Rhythm section open, the Chase & Group Switch block and the Pulses & sequencer block, every feature on](GlobalEffects.png)

In the picture: the Rhythm section is open; Chase, Group Switch, the pulses and the
sequencer are all on, with their sections closed. The mode is Beat Sync, so the Dark and
White pulses' headers say the sequencer places them (their probability and trigger are
greyed out).

### Rhythm - the shared beat clock

One beat detector that every layer can follow, so the flash, the colour changes, the pulse
sequencer, Chase and Group Switch move on the same beats instead of each reacting to
different hits (`dsp/beat_clock.py`).

- **Beat Sync (and Beat Sync White) follow the shared clock** - on in a fresh install. Their
  own beat detection settings are then unused (greyed out), their flashes go out ahead of
  the hits by *Lead time*, and their pulses can be triggered on accents or bar starts. The
  pulse sequencer needs it in these two modes (the other modes don't).
- **Beat detection band** - keep it on the kick drum (40-150 Hz): the cleanest beat.
- **Beat clock sensitivity** - how far above the recent average a kick must rise to count.
  Around 1.08-1.15 suits most music; once the tempo is locked, missed kicks are filled in
  anyway. *Min interval* and *Min energy floor* fine-tune it.
- **Lock to tempo** - once a steady tempo is found, only kicks near the expected beat count
  (off-beat hi-hats, snares and vocals are ignored) and a too-quiet kick is filled in.
- **Lead time** - once locked, each beat is sent this much early to cancel the Wi-Fi and
  bulb delay (~100-150 ms). Raise it if flashes look late, lower it if early.
- **Beats per bar** (4; 3 for waltz time) - the bar start lands on the beat that usually hits
  hardest. **Accent share** - what share of beats count as accents (0.25 = the hardest
  quarter).
- **Keep going (bars)** - when the beat gets lost while the music plays on (a breakdown),
  the lights keep moving on the last tempo for up to this many bars.
- **No beat? Follow the notes** - for music without a steady kick (classical, acoustic,
  ambient): the clock follows the tempo of the notes, or failing that a free pace that
  speeds up as the music swells. A clear beat takes over again by itself.

Rhythm choices elsewhere (*every 2 beats*, *every bar*, phrases of 1/2/4/8/16 bars) only
offer values that line up with the bar, so nothing drifts against the music.

### Chase & Group Switch

The two overlays on top of whichever colour mode runs (not Beat Sync White), each a section
with its on/off switch. Both are on in a fresh install, and both need the lamps' place set
on the [Devices & Setup tab](#devices--setup-tab). They can run together: Chase applies
first, then Group Switch.

#### Chase

A highlight travelling round the lamps in **Chase order**. Lamps sharing a number move
together as one position - e.g. give the two lamps on each of four walls the same number
(0, 0, 1, 1, 2, 2, 3, 3) and the chase steps wall by wall round the room.

- **Speed source** - `off`: a constant number of full rotations per second (0.5 = one lap
  every 2 s, however many lamps); `beat` / `intensity_peak`: still until a beat (its own
  bass detector) or a loudness peak, then steps on *Steps per hit* positions; `clock`:
  steps every N beats of the shared clock, by whole lamp-steps (the fresh-install choice).
- **Number of rotators** - highlights travelling at once, evenly spaced (2 = opposite
  sides). With as many rotators as positions nothing travels, so Chase does nothing (2
  rotators on 2 lamps). **Reverse direction** flips the way round.
- **Highlight width** - how many positions the glow spans: low = a crisp travelling spot.
  About a third of the lamps in the chase is a good start.
- **Scale with the lamp count** - Highlight width and Steps per hit as a **share of the
  loop** (% of the Chase positions) instead of lamps, so the look stays the same with any
  number of lamps: 25 % per beat is 2 lamps a beat on 8, 1 on 4, 4 on 16 - a lap a bar on
  each. A clock move is still whole lamp-steps (at least one). Ticking or unticking it
  converts the values with the lamps selected now, so nothing jumps; the line under it
  shows what the shares come to on your lamps. On in a fresh install; off in configs from
  before it existed. A built-in look's steps (in lamps) are converted into your share.
- **Falloff curve** - `linear`, or `bezier`, which lingers near the peak colour (try it if
  the colour feels too brief).
- **Intensity** - a brightness **boost multiplier** on the lamp's own brightness, never a
  fixed brightness: a lamp the mode has dimmed to black (a dark pulse) stays black.
- **Soft steps** + **Switch fade** - with only a few lamps the highlight can't really glide;
  this fades every lamp to its new colour over the Switch fade time instead of jumping
  (on in a fresh install, 200 ms).
- **Color**:
  - `complementary` - the opposite (+180°) of the lamp's own colour;
  - `hue_shift` - each position a progressively different fixed hue (a rainbow trail, from
    *custom hue* by *Hue shift step*);
  - `hue_shift_relative` (fresh install) - turns the lamp's own hue by the *Hue shift step*,
    keeping its saturation - a nudge that follows the Beat Sync colours;
  - `custom` - one fixed hue; for the clearest effect pick one far from your usual palette.
- **Hue shift step from** (both hue_shift modes) - `fixed`, or the music sets the step
  between *Step min* and *Step max*: `intensity` (loudness), `brightness` (bass-heavy vs
  bright), `intensity_brightness`, or `pitch` (the standing-out note's tension in the key;
  drums are filtered out first). The line under the sliders shows the current step.
- **Chase dwell x** - per lamp, in the Devices & Setup list.

#### Group Switch

Lamps take turns by **Effect group**: one group is fully "active" at a time with a hard,
instant switch - a clean alternation instead of Chase's travelling gradient. Same speed
sources as Chase (`off`, `beat`, `intensity_peak`, `clock` - every N beats) and the same
colour modes, without width or falloff. Needs at least two groups, and does nothing with
one group or with every group active at once.

- **Active groups at once** - that many groups active together, evenly spaced (four groups,
  2 active: groups 1+3, then 2+4). White pulses that follow the group land on all of them.
- **Fade across groups** (off) - spreads the group colour over *all* groups in equal hue
  steps back to the lamps' own colour (with `complementary` and three groups: own colour ->
  halfway -> opposite), the ramp moving with the active group. Needs at least three groups
  per active group.
- **Switch fade** (0 = the hard step) - every group's colour glides to its new place over
  about that long.
- **hue_shift_relative** - the active group turns its lamps' hue by the step, the groups
  behind it part of the way. The shifts never build up: with both overlays relative, a lamp
  is at most Chase's step plus Group Switch's step from the base colour.

### Dark and white pulses

The **Dark pulses**, **White pulses** and **Pulse sequencer** sections are **one set of
settings for every mode**, so trying another mode keeps the pulses as they were. Which
pulses a mode gets:

| Mode | Pulses |
|---|---|
| Beat Sync | its [per-beat pulses](#beat-sync), or the sequencer's while it runs |
| Peak Flash, Color Steps, Band Colors | the sequencer's: dark and white pulses, strobe, flash strobe, color sweep, dark sweep |
| Beat Sync White | the sequencer's dark pulses and dark sweeps only (it's white already); without the sequencer its own per-beat dark pulses |

What the active mode doesn't use is greyed out, with the reason in the tooltip.

**Dark pulses** (on) - a brief dip toward black (*depth*, *duration*, *attack*, *release*):
a rhythm-synced breath before the next hit. In Beat Sync and Beat Sync White a beat that
comes during one flashes when it ends. *Dark pulse desaturate* lets the colour's saturation
move with the dip: it falls as the light dims and comes back as it returns - at 1 (with
depth 1) the saturation reaches zero just as the brightness does, so the colour washes out
as it fades and comes back from white. 0 (the default) keeps the colour. Not in Beat Sync
White (white has no saturation).

**White pulses** (on) - a short **true-white** flash: the bulb's own white LEDs, never mixed
from RGB. With [Lamp transitions](#global-settings) `direct` or `smooth` the colour and white
**crossfade** (the colour dims as the white swells and comes back as it fades), and the
white's brightness really follows *attack*, *duration* and *release* along the *White
release curve*. Settings:

- *White pulse brightness*, and per lamp the *True white x* column.
- **Warm/cool** - how each flash's colour temperature is picked: `random` (by *White pulse
  cool ratio*, the chance of cool), `alternate` (cool, warm, cool...), `bar` (the downbeat
  coolest, flashes between beats warmest), `loudness` (warm when quiet, cool when loud) or
  `phrase` (cooling toward the phrase's end). `bar` and `phrase` need the shared clock.
- **Hybrid warm/cool** - the chance a flash glides its temperature from one end to the
  other instead (cool to warm when Warm/cool picked cool, warm to cool when warm). The
  glide follows the flash's **light**, not the clock: halfway through its light, halfway
  through the change - so the change happens while the flash is bright. (Light = the area
  under the brightness curve: attack/2 + duration + release x 1/2 for linear and
  ease_in_out, 2/3 for ease_in, 1/3 for ease_out.) A flash strobe keeps one temperature.
- **Rotating** - how many lamps flash at once as the white walks (1, 2 opposite, 3/4 evenly
  spaced): the sequencer's walk, and Beat Sync's `rotate`. The sequencer's walk through the
  groups can have its own, *Rotating in groups* (see [Pulse sequencer](#pulse-sequencer)).

A safety ceiling guarantees the lamps a colour window at least every 1.5 s of continuous
white, so a lamp can never look stuck in white. Warm white builds up slower than cool
(~0.5 s), so very short warm flashes come out dimmer.

### Pulse sequencer

On in a fresh install, in **every colour mode** (Beat Sync White takes only its dark
pulses and dark sweeps). Instead of a probability roll on every beat, it places the white and dark pulses
the way a lighting operator or a drummer would, on a 16th-note grid of the
[shared beat clock](#rhythm---the-shared-beat-clock) (`effects/pulse_sequencer.py`). It needs
*Lock to tempo*, and in Beat Sync and Beat Sync White *follow the shared clock*, so their
flashes and the pulses go by the same beats. Until the clock has locked, Beat Sync rolls
its per-beat pulses and the other modes have none.

- **White pattern** - which 16ths flash: downbeats, every beat, off-beats, a 3-3-2
  syncopation, a gallop, straight 16ths - or `auto`, sparse when quiet and busier as it gets
  louder. *White density* is the chance each step flashes.
- **Group walk** - each flash goes to the next lamp group, so the white travels round the
  room: `forward`, `backward` (e.g. against the Group Switch colours), `pingpong`, `random`
  or `all`. **Walk through** - the Effect groups (`groups`), the Chase order lamp by lamp
  (`chase_order`), or the two by turns, a phrase each (`alternate`): one phrase walks the
  groups, the next the Chase order, switching on the phrase start (a drop starts a new phrase
  too), so each phrase brings a new movement. How often follows *Phrase length*. With only one
  of the two set up it stays on that one. **Rotating in groups** - how many groups flash at
  once in the groups' walk: `same as Rotating`, or a number of its own, e.g. 2 opposite lamps
  in the Chase order but one group at a time. *Double chance* sometimes repeats a flash in the
  same group an 8th later.
  On a small setup (one or two lamps, or no groups to walk through, so a flash covers
  everything) the white flashes are half as long, at most one a bar, and only while the
  music hits - in Beat Sync not after its hits stop, in the other modes not while it's calm.
- **Thinning** - calming the flashes the way a drummer would:
  - *Accent focus* drops the light positions first (16ths, then the "ands", then beats 2
    and 4, then 3 - the downbeat stays);
  - *Phrase build* starts each phrase sparse and fills it in toward its end;
  - *Repeat the groove* decides once per phrase which steps flash and repeats it in every
    bar, so the eye can follow it (off: every step rolled anew).
- **Dark pattern** - a breath before the downbeat (`before_downbeat`), only before a new
  phrase, before the backbeats too, or dark 16ths in fills (`stutter`), with its own
  density and length.
- **Phrases** (16 bars in a fresh install) - *Fills* (denser flashes at a phrase's end), *Phrase
  accents* (a dark breath, then every lamp flashes on the new phrase) and *Follow drops* (a
  quiet-to-loud jump starts a new phrase right there).
- **Pulse dynamics** - the white pulse settings are the baseline and each flash is shaped
  by where it falls: the downbeat long and bright, 16ths short and crisp, fills snappier
  toward the phrase start, quiet parts softer. *Dynamics amount* 0 = all identical.
- **White release curve** (White pulses section) - the fade-out's shape: `linear`,
  `ease_in` (lingers, then drops), `ease_out` (drops fast, long soft tail), `ease_in_out`
  (S-curve), or `dynamic` - picked per flash like an instrument decays (`ease_in` on heavy
  beats, `ease_out` on light ones and fills, `ease_in_out` at the phrase start and in quiet
  parts).

The *downbeat* is placed on the beat of the bar that usually hits hardest, so after a few
bars it lines up with the real bar start. The sequencer has three optional extras:

#### Strobe

Now and then a short burst of fast cool-white flashes on every lamp at once - a roll into
the next phrase or bar, on top of the show (the colours and other pulses keep running
underneath). It fills the end of a bar and stops at the bar line, so the downbeat lands
clean. Needs *Lamp transitions* `direct` or `smooth`.

- **Strobe placement** (rarest first) - `phrase` (only into a new phrase), `half_phrase`
  (also into the phrase's second half), `bars` (any bar), `half_bars` (also mid-bar).
- **Strobe from loudness** - only when the music is at least this loud (`calm` = always,
  `groove`, `high`, `peak`); **Strobe chance** and **Strobe min gap** (bars) keep it occasional.
- **Strobe length** - half a beat to 4 beats.
- **Strobe max rate** - the rate follows the tempo: the fastest subdivision of the beat
  under this ceiling (e.g. 8.5/s at 128 BPM). A flash takes two commands, so the *Lamp
  command rate* limits it too (20/s allows 10 flashes/s).
- **Strobe on-time** (share of each flash the white is on), **Strobe brightness**, and
  **Strobe brightness wave** - `off` (all equal), `linear` or `bezier` (the burst swells from
  dark to full in the middle and back).
- **Strobe accents** - makes some flashes stand out in time with the music, so a long burst
  isn't one even rattle (on top of the wave):
  - `off` - every flash alike.
  - `meter` - the beats stand out from the 16ths between them: the bar's first beat most,
    then its middle beat, the other beats, the "ands".
  - `groove` - where the music itself has been hitting in the last bars (kick, snare,
    hats: the bass, mids and highs jumping up, each 16th of the bar averaged over about
    three bars), so the strobe plays along with the rhythm. Until a bar has been heard it
    uses the meter.

  **Accent brightness** - how much dimmer the weak flashes are (`1` = the weakest are left
  out: only the accents flash). **Accent length** - how much longer the accented flashes
  stay on (the strongest up to two flashes long, holding on over the next one, which then
  rests) and how much shorter the weak ones are (down to the shortest the lamps take). A
  flash never holds on over one at least as strong. The timeline shows each flash as long
  and as tall as it plays. The shorter the *Lamp command rate* interval, the shorter the
  weak flashes can get.
- **Color strobe** - the flashes are colours instead of white, dark in between (like the
  Real Time tab's *Color strobe*): each flash a colour of the palette under the switch.
  *Strobe brightness* and the wave set how bright they flash; the white LEDs stay off.
  **Color flow** decides the order:
  - `jump` - a new colour every flash, stepping round the palette so no two in a row are
    the same and each burst starts somewhere else.
  - `beat` - round the palette in order, in time with the music (like the colour flash
    strobe's gradient, but paced by the beat). **Next color every** (1/4 beat .. 4 beats)
    sets the pace: the next colour lands that often, counted from the burst's first flash.
    **Color glide** - `0` holds each colour and changes it on the beat in one step, `1`
    flows evenly (every flash a little further), in between holds and then blends, landing
    on the next colour right on the beat. **Each burst starts** - `continue` (where the
    last burst left off, so the bursts keep walking round the palette over the song) or
    `first` (the palette's first colour every time, e.g. red into blue).
- **Test strobe now** plays one burst on the selected lamps right away.

> Flashing light at these rates can trigger seizures in people with photosensitive
> epilepsy - the usual recommendation for venues is at most 4 flashes per second.

#### Flash strobe

Now and then one of the walk's white flashes is played as a short **strobe on just that
group** - a glitch along the way as the white travels round the room (with several
rotators, only the walk's own group strobes). Placement `bar_end` (the bar's last beat, a
roll into the next bar) or `beats` (any beat but the downbeat); loudness, chance and a
minimum gap keep it occasional.

It lasts as long as the white flash it replaces (attack + duration + release, never past
the bar line), and its flashes **follow that white flash's brightness curve** - times
*Flash strobe brightness* - so it blends in with the white pulses. The rate and on-time
are the strobe's; a flash too short for two strobe flashes stays plain. The all-lamps
strobe always wins: none starts once it's announced, and one running is cut short when it
begins. Needs *Lamp transitions* `direct` or `smooth`.

**Color** turns its flashes into colours, dark in between: the gradient under the switch
runs from its first colour on the first flash to its last on the last - red to blue starts
red and ends blue. Colour flashes don't follow the brightness curve: every one is at full
strength (times *Flash strobe brightness*), as long as the white flash would last.

#### Color sweep

Now and then a **colour of its own** runs once round the lamps in **Chase order**, fast, on
top of the show. It uses only its own settings - the Chase overlay can be off - and works
with any lamp transitions.

- **Sweep colour** - `custom` (your hue) or `dynamic`: each sweep one of the brightest
  colours the bulbs make (red, yellow, green, cyan, blue, magenta), far from what the lamps
  show at that moment and never the previous sweep's. Then saturation and brightness.
- **Sweep length** - half a beat to 4 beats for the whole round.
- **Rotators** - how many run at once, evenly spaced (every lamp is still lit once per
  sweep). **Width** - how many neighbouring positions are lit at once; a band of 2-3 reads
  more clearly than one spot. With **Scale with the lamp count** the width is a share of
  the loop instead (50 % = 4 spots on 8 lamps, 2 on 4; at least one) - on in a fresh
  install. **Sweep direction** forward or backward.
- **Sweep placement** - `phrase` (ends on the bar line into a new phrase), `bars` (any bar line)
  or `beats` (starts on any beat, over by the bar line). Loudness, chance and minimum gap
  keep it occasional. It never runs during the strobe.
- A white flash on a lamp being swept shows on top of the sweep colour, which stays full.
- **Test sweep now** plays it 4 times in a row on the selected lamps, with the settings
  above (the visualizer must be running).

#### Dark sweep

The same run round the lamps in **Chase order**, but with a **dark spot** instead of a colour:
each lamp dips toward black in turn, like a dark pulse passing by - easier to see than a
colour sweep. On top of the show, with any lamp transitions; a white flash on a lamp it
darkens dims with it (with `direct`, `smooth` or `gradient` lamp transitions).

- **Dark sweep depth** - how dark (1 = black). **Desaturate** - the colour's saturation
  falls as a lamp dims and comes back with the light; at 1 it reaches zero just as the
  brightness does, so the colour washes out on its way to black.
- **Attack** - how fast a lamp dims as the spot reaches it. **Release** - how slowly it
  comes back once the spot has moved on: a longer release leaves a dark tail behind the spot.
- **Length**, **Rotators**, **Width**, **direction**, **placement**, loudness, chance and
  minimum gap - as in the [color sweep](#color-sweep), with their own values.
- A dark sweep and a color sweep never run at the same time (they share the info panel's
  *Sweep* lane), and neither runs during the strobe. In Beat Sync White it dims the white
  (*Desaturate* is greyed out there - white has no saturation).
- **Test dark sweep now** plays it 4 times in a row on the selected lamps.

## Real Time tab

![Real Time tab: the stage with eight lamps arranged as in the room, each glowing in its current colour, the brush circle over them; the tool chips above, the Look and Brush & look settings on the right, the Hold and Tap pads below](RealTime.png)

The other tabs are settings: together they describe a show that then runs by itself. This
tab is the opposite - an **instrument**. Nothing on it is a setting of the show; what you
do here is laid over the running show as the very last step, lasts as long as you play it,
and is never saved. Let go, and the show is exactly what it would have been. (Only the
stage layout and the tools' settings are remembered. They aren't part of a preset: the
stage is your room, whatever look is loaded.)

It works with the show stopped too - then the looks play over darkness, on just the lamps
you touch - so it can be tried without music.

Everything played here is in pink; the settings' blue is for the show.

### The stage

The dark area is the room seen from above (or the wall, if that's how the lamps hang):
every lamp is a dot glowing in the colour it shows right now.

- **Arrange lamps** (once): drag each lamp to where it stands. The lamp you hold lights up
  white in the room, so you can tell which is which; Shift snaps to a grid. **Circle**,
  **Line** and **Grid** place them all in the Chase order to start from. New lamps appear
  along the bottom edge.
- **LIVE** in the corner lights up while anything is being played; the other corner shows
  the tempo the pads go by (as if 120 BPM while the beat clock isn't locked).
- A pink ring round a lamp is paint: a thick arc for a stroke's fading trail, a thin whole
  ring for held paint.

### Tools

Pick one above the stage (or with its key) and use the pointer on the lamps:

| Tool | Key | What the pointer does |
|---|---|---|
| **Brush** | Z | Drag over the lamps: they take the [look](#looks-and-the-palette) under the circle and keep it for the *Trail* time - a comet's tail behind the pointer. However fast you swipe, every lamp on the way is caught. Let go **while moving** and the brush is *thrown*: it glides on by itself, bounces off the stage's edges and slows to a stop (throw several; switch off with **Throw**). |
| **Curtain** | X | Press and pull, in any direction: a band of the look follows the pointer, its front edge square to the way you pull and its back edge trailing *Curtain width* behind. The faster you pull, the wider it stretches (*Curtain stretch*); stop, and it gathers up to its width. Let go **while moving** and it flies on across the stage at the speed it left your hand (**Throw**). With *Curtain width* all the way up there's no back edge: everything behind the front takes the look - with *Complement* a line with the opposite colours on its other side. |
| **Ripple** | C | Click: a ring of the look spreads from that point. Drag to leave a row of them. |
| **Spot** | V | Press: only the lamps under the pointer keep the show, all the others take the look - with *Blackout* a spotlight you point with. |

- **Mouse wheel** over the stage: the brush's radius - with the curtain picked, its width,
  also in the middle of a pull. **Shift + wheel**: the trail.
- **Right-click** anywhere on the stage: a ripple, whatever the tool.
- **Hold paint**: strokes stay on the lamps until **Clear** (Esc) instead of fading - and
  each stroke keeps the look it was made with, so one corner can burn in *Fire* while
  another shimmers in *Ocean*. **Ctrl + drag** with the brush erases.
- **Radius**, **Softness** (0 = everything inside the circle in full, 1 = fading from the
  middle out; also the softness of the curtain's edges) and **Trail** are on the right.
- **Curtain width** and **Curtain stretch** take the Radius's place while the curtain is
  picked. Width: how thick the band is, in stage heights (3.00, the top = no back edge).
  Stretch: how far behind in time the back edge follows the front - the band is its width
  plus the distance you pull in that time, so a slow pull keeps it thin and a fast swipe
  draws it out. 0 = always exactly its width. Lamps the back edge has passed fade over
  the *Trail* time.

### Looks and the palette

The look is what the tools and the pads paint with - picked on the right:

| Look | What it shows |
|---|---|
| **Palette** | The palette as a gradient: under the brush from its middle to its rim, behind the curtain from its edge back, through a wave from front to back - drifting round at *Speed*. |
| **Plasma** | The palette's colours flowing over the stage in slow swirls, each lamp where it stands. |
| **Rainbow** | Every hue, turning round the pointer. |
| **Flicker** | Each lamp flickers on its own between the palette's colours - fire with the *Fire* palette. |
| **Sparkle** | The show stays, and the lamps glint on top of it: short, crisp flashes at full brightness, about three a second on each lamp at Speed 1, in the palette's colours (whichever of two random picks stands out more from what the lamp shows). Pale palette colours also flash the lamp's white LEDs - with a white in the palette (*Snow*, *Ice*) the glints are real white, far brighter than any colour (needs Lamp transitions `direct` or `smooth`). |
| **Strobe** | Flashes through the palette's colours - on the 16ths at Speed 1, in time with the beat clock when it's locked. |
| **Complement** | The show's own colour turned round the colour wheel by *Hue turn* (180 = the complementary colour). The music's flashes and fades stay. |
| **Freeze** | The lamp keeps the colour it had when it was touched, while the show goes on around it. |
| **White** | The lamps' own white LEDs, warm or cool, over the show's colour. |
| **Blackout** | Dark. |

- **The palette**: the bar is the gradient; under it one swatch per colour - click to
  change it, right-click to take it out, **+** to add one (up to six). The small chips are
  ready-made palettes (Neon, Sunset, Ocean, Fire, Ice, Forest, Candy, Gold, RGB, Snow).
- **Speed** - how fast the look moves. **Brightness** - the look's own (the Visualizer
  tab's Brightness applies on top).
- **Music pulse** - how much the look's brightness follows the show under it: at 0 the look
  is steady; at 1 it's as bright as the show has that lamp at that moment, so it flashes
  and fades with the music, in the look's colours.

### Pads

Two rows under the stage, played with the mouse or the keyboard key in each pad's corner.
The keys work wherever the focus is on this tab (except while typing in a number box).

**Hold** pads (pink) are on for as long as they're held. **Shift + click** or a
**right-click** latches one on; a click lets it go. Several can be held at once.

| Key | Pad | |
|---|---|---|
| 1 | **Strobe** | Cool-white flashes on every lamp, timed by the lamps themselves like the sequencer's [strobe](#strobe): the fastest subdivision of the beat under *Strobe rate* while the beat clock is locked, at *Strobe rate* otherwise (never faster than the Lamp command rate allows). Needs Lamp transitions `direct` or `smooth`. At most 20 seconds in one go. |
| 2 | **Blinder** | Every lamp's white LEDs at full. |
| 3 | **Blackout** | Every lamp dark; the show keeps running underneath. |
| 4 | **Freeze** | The lamps hold what they show this instant. |
| 5 | **Flood** | The look on every lamp, the gradient running across the stage. |
| 6 | **Invert** | The whole show in its complementary colours. |
| 7 | **Color strobe** | Every lamp flashing through the palette's colours - works with any Lamp transitions. |
| 8 | **Storm** | Lamps popping at random in the look. |
| 9 | **Orbit** | A comet of the look circling the lamps. |

**Tap** pads (blue) fire once per press:

| Key | Pad | |
|---|---|---|
| Q / W | **Sweep ← / →** | A band of the look crossing the stage. |
| E / R | **Burst / Implode** | A ring spreading from the middle, or closing in on it. |
| T / Y | **Close / Open** | Two bands closing in from both sides, or opening from the middle. |
| U, Space | **Flash** | Every lamp flashes the look and fades. |
| I | **Chase sweep** | The sequencer's [color sweep](#color-sweep), once round the Chase order, with its own settings. |
| O | **Dark sweep** | The sequencer's [dark sweep](#dark-sweep), likewise. |

- **Wave length** - how long the tap pads' effects last: the time a sweep, burst, implode,
  close, open or ripple takes to cross the stage and a flash to fade, in beats of the
  beat clock - from a quarter of a beat to 32 beats (8 bars: a slow wash through the
  room). Also how many bars the Orbit takes to go round.
- **Snap to beat** - the tap pads and ripples wait for the next half beat, so a press a
  little early still lands on the music (one only just late goes at once).
- **Esc** / **Clear** wipes everything played: held paint, latched pads, waves in flight.

Flashing light can trigger seizures in people with photosensitive epilepsy - the two
strobe pads and the Strobe look are yours to use with that in mind.

## Info panel

Along the bottom of the window, on every tab (see the bottom of each picture above, e.g.
the [Visualizer tab](#visualizer-tab)):

- **First row** - the beats of the bar as dots (the downbeat bigger and golden), the tempo
  and whether the clock is locked, the phrase bar and loudness (while the sequencer runs),
  the drums share, the note and key (while something follows the pitch) and the mode.
- **Second row, whenever the mode uses the pulse sequencer** (in any mode; in Beat Sync
  White its dark pulses and dark sweeps only; while it waits for the beat clock to lock,
  the row stays in place and says so) - a timeline of the last two bars, scrolling left
  (the bright line is now):
  - **White** - each flash drawn as its envelope (up over the attack, flat through the
    duration, down over the release, as tall as it's bright), in its **warm (amber)** or
    **cool (blue-white)** white, a hybrid as a gradient; the walk's flashes carry their
    group number, gold outline = every lamp, yellow = played as a flash strobe;
  - **Dark** pulses;
  - **Strobe** - bursts in cyan, flash strobes in yellow (each flash as tall as the white
    curve at that moment; a strobe drawn over one is the one that took over); colour
    strobes show each flash in its own colour;
  - **Sweep** - colour sweeps in their colour, dark sweeps as a black bar edged in purple.

  Grey lines are bar lines, the golden one a phrase start. Below: the patterns playing now
  and the latest pulses in words.

## Diagnostics tab

![Diagnostics tab: update rates, the lamps' state and command counts, and the log](Diagnostics.png)

Audio callback, analysis and visual update rates; per lamp the online state, bulb type,
latency and command counts (sent, failed, skipped as unchanged); and a live log viewer.

## Manual control app

`AiramManualControl.exe` (`python manual_control.py`) - control the lamps without music.
It shares the settings file with the music app: the same lamps, keys, Chase order and
Chase settings.

- **Devices & Setup** - the same tab as in the music app.
- **Manual Color** - pick a colour and **Apply to Selected**; Turn On / Off.
- **White Balance** - brightness + colour temperature (0 = warmest .. 1 = coolest) on the
  white LEDs, plus **White Chase**: a warm or cool region (`target_temp`) travelling round
  the Chase order (its width in lamps, or with *Scale with the lamp count* a share of the
  loop, as in Chase).
- **Color + White** - white and colour on the same lamps at once, e.g. blue under cool white
  (reads colder) or red under warm white (warmer). Pick a lamp group or the selection, set
  both, apply - then the next group. Remembered per lamp. Needs *Lamp transitions* other
  than `legacy`.
- **Chase / Rotating Light** - the [Chase](#chase) overlay on its own ~30 Hz timer (no beat
  sync without audio).
- **Ambient Scenes** - synchronized looping animations: `color_cycle` (every lamp round the
  hue wheel together), `breathing` (brightness pulsing at one hue) and `temp_breathing`
  (warm-cool pulsing on white). *Speed* = cycles per second; the per-lamp *Phase offset
  (ms)* can stagger the lamps for a travelling wave.

Only one animation drives the lamps at a time - whichever you used last. The last applied
colour or white balance comes back on restart (turning lamps off doesn't change it).

**Why ambient scenes instead of the bulbs' own scenes?** Each bulb's built-in scene runs on
its own clock from whenever it was started, and nothing can start them in sync -
power-cycling them together with smart plugs doesn't work reliably either. Ambient Scenes
are computed once per tick from one clock on the PC and sent to every lamp together, so
they're synchronized by construction.

## Settings and log files

All in `%APPDATA%\AiramMusicLights\` (Linux: `~/.config/AiramMusicLights/`):

| File | What |
|---|---|
| `config.json` | lamps, keys, groups, presets and every setting - readable JSON, shared by both apps. Saved on exit **and every 20 s**, so a crash or power cut loses nothing. |
| `ui.ini` | which sections are open |
| `logs\app.log` | the log (rotating, 2 MB x 4) |
| `logs\crash.log` | the stack of every thread if the app ever crashes natively |

While either app is open the PC doesn't **idle**-sleep (Windows
`SetThreadExecutionState`, Linux `systemd-inhibit`); the display may still turn off, and
choosing Sleep yourself still works.

---

# Troubleshooting

## Chase, Group Switch or the white walk does nothing, or every lamp flashes at once

The lamps have no place yet: set *Chase order* and *Effect group* on the
[Devices & Setup tab](#devices--setup-tab). Group Switch needs two or more groups. With a
small setup see the box in [Quick start](#quick-start).

## A setting seems to do nothing

Hover it: a greyed-out setting says in its tooltip why it's unused (e.g. Beat Sync's own
detection while it follows the shared clock). For the sensitivities, see
[Three sensitivities](#visualizer-tab). Some settings only show in certain modes: Color
Steps' band influences, for instance, don't affect Beat Sync at all. The pulse
sections on the Global Effects tab are greyed out where the active mode doesn't use them -
white pulses in Beat Sync White, say, or every pulse while the sequencer can't run (it needs
*Lock to tempo*, and in Beat Sync / Beat Sync White *follow the shared clock*).

## Flashes look late or early

Adjust **Lead time** in the [Rhythm section](#rhythm---the-shared-beat-clock) (needs *Lock
to tempo*): raise it if late, lower it if early.

## A lamp won't respond

(But works in the phone app, which goes through the cloud.) The app rebuilds the
connection itself; if that doesn't help, it leaves the lamp out of the show, logs the
reason once and checks it every 15 s - the other lamps keep playing, and the lamp rejoins
by itself. While checking it also fixes:

- **a new IP address** (DHCP) - it finds the lamp on the network and updates the IP;
- **a new local key** (the lamp was reset and re-paired) - it fetches the key from the
  Tuya cloud with the credentials in `tinytuya.json`. **Refresh keys from Tuya cloud**
  does it for every lamp.

`Err 914` with an unchanged key means the lamp's local connection is stuck: switch it off
and on at the wall; the app picks it up within ~15 s.

## A lamp looks online but ignores the show

Some bulbs occasionally keep answering status queries but silently ignore every control
command - only switching them off and on at the wall helps. Colour commands aren't
acknowledged (waiting would slow everything down), so nothing fails on the app's side.
The app watches for it: every ~4 s it compares what the lamp *reports* with what it was
sent (with DP 28 transitions the colour is also written to DP 24 every 5 s for this). A
lamp that keeps reporting one colour while being sent many is flagged:

1. a warning in the log and one connection rebuild;
2. if that doesn't help, the lamp is left out and shown offline with the reason; it's
   re-checked every 15 s with a test colour and rejoins once it obeys (e.g. after the
   power-cycle).

Each time the log (search `not following` or `stuck-lamp report`) records what the lamp
had been put through:

```
'OV' (192.168.1.241) is not following commands - ... Rebuilding its connection.
[18.4 commands/s over the last 60s (1051 colour, 52 white, 97 colour<->white switches),
connected for 41.3 min; show: mode=beat_sync, fade=on, glide_hue=beat, white_pulses=on,
sequencer=on, chase=clock, group_switch=clock, lamp_command_rate=20/s, min_change=0.015]
```

If it turns out to follow the load, a lower **Lamp command rate** (e.g. 10/s) or a higher
**Min change threshold** (Global section) reduces it.

## The lamps don't change colour with `direct` / `gradient`

Your bulbs may not support the real-time datapoint: choose **Lamp transitions** `legacy`.

## Warm white flashes are dimmer than cool ones

Warm white takes longer to build up in the bulb (~0.5 s), so very short warm flashes come
out dimmer. Lengthen the white pulse, or favour cool (*White pulse cool ratio*).

## The Wi-Fi drops out on a laptop

The app keeps the PC awake, but not the Wi-Fi adapter's own power saving: Device Manager ->
your Wi-Fi adapter -> Power Management -> uncheck "Allow the computer to turn off this
device to save power".

## The app crashed

Look at `logs\crash.log` ([Settings and log files](#settings-and-log-files)) and attach it
and `app.log` to an issue.

## Setup wizard / cloud linking problems

See the snags and workarounds in `DEVICE_NOTES.md`; or add the lamps by hand with keys
from other tools ([Getting the lamps' local keys](#getting-the-lamps-local-keys)).

---

# Technical reference

## Architecture

```
 audio capture -> FFT / DSP -> colour mapping -> overlays / sequencer -> lamp manager -> N bulbs (LAN)
   (audio/)        (dsp/)       (color/)            (engine/, effects/)     (lamps/)
```

- **audio/** - WASAPI loopback (Windows) / PulseAudio monitor (Linux) capture, ring buffer.
- **dsp/** - windowed FFT, band energies, spectral features, beat detection, the beat clock,
  pitch, attack/release smoothing. Pure numpy.
- **color/** - colour mapping as pure functions on floats.
- **effects/** - Chase and Group Switch (shared with the manual app), the pulse sequencer,
  ambient scenes, and the Real Time layer (`realtime.py`): what the operator plays by hand,
  laid over the finished colours as the engine's last step - it reads no setting of the
  show and changes none.
- **engine/** - ties it together on independent update loops.
- **lamps/** - local Tuya control (tinytuya), discovery, one worker thread per lamp with its
  own rate limit, change threshold and recovery.
- **config/** - the JSON settings; **diagnostics/** - logging and metrics; **ui/** - PySide6.

The DSP and colour code has no dependency on the lamp layer and vice versa, so the
visualization math is tested with `pytest` alone, no bulbs needed.

## Local control: what's confirmed

Full breakdown with the datapoint table in `DEVICE_NOTES.md`.

- **Confirmed on real hardware:** local LAN control (no cloud) of colour, brightness and
  power, and the real-time control datapoint (DP 28) with colour and white together. Airam
  SmartHome bulbs are Wi-Fi only, no hub.
- They're on the **Tuya IoT platform** (product ID `cawpuqfm0ed5ykfj`), DP layout "Type B":
  `switch_led`=20, `work_mode`=21, `bright_value_v2`=22, `temp_value_v2`=23,
  `colour_data_v2`=24 - read from the bulbs' own `status()`, not assumed.
- The protocol is Tuya's local LAN protocol (TCP 6668, encrypted per device), via
  [`tinytuya`](https://github.com/jasonacox/tinytuya). No datapoint IDs are hardcoded:
  `tinytuya.BulbDevice` adapts to the layout each bulb reports.
- The Tuya cloud is used for one thing only: fetching the `local_key`s (at setup, and when
  a lamp's key changes). All show traffic is local.
- **Least verified:** the WHITE work_mode path (`LampDevice.set_white()`) used by Beat Sync
  White, White Balance and White Chase - test it with the manual app's White Balance tab
  before relying on it.
- The bulbs' own scene datapoint (DP 25) is deliberately not used - its encoding was never
  confirmed, and it wouldn't solve syncing anyway.

## Why it's smooth

Levels pass through **attack/release exponential smoothing** (`dsp/smoothing.py`: a rising
signal follows the attack time constant, a falling one the release), and every
intermediate value is sent - bass going from 30 % to 80 % becomes
`30 -> 35 -> 42 -> 51 -> 63 -> 74 -> 80`, not one jump. Beat Sync's flash and decay,
the white pulses and the overlays' switch fades are envelopes of their own. The lamp layer
rate-limits each lamp and skips sends that are effectively unchanged (`lamps/manager.py`).

## Update rates

| Stage | Config field | Default (fresh install) |
|---|---|---|
| Audio analysis (FFT) | `audio.analysis_update_hz` | 60 Hz |
| Colour engine | `network.visual_update_hz` | 30 Hz, but at least the lamp command rate |
| Per-lamp commands | `network.lamp_command_rate_hz` (*Lamp command rate*) | 50/s |

Separate on purpose: the FFT can run faster than the colour engine needs, and the engine
faster than a Wi-Fi bulb accepts commands. A failing lamp's worker backs off on its own
(exponentially, up to 16x its interval) without affecting the other lamps or the UI.

## Running the tests

```powershell
pip install -r requirements-dev.txt
pytest tests/
```

Several hundred tests: DSP, beat clock, colour mapping, the pulse sequencer, Chase / Group
Switch / ambient overlays, the Real Time layer and its tab, lamp workers and recovery, config round-trips (every setting
survives a save and reload, old config files included), and offscreen Qt tests that build
the real windows. No audio hardware or bulbs needed.

## Known limitations

- The WHITE work_mode path is the least verified on real hardware (see above).
- `tinytuya`'s scan and wizard APIs have shifted between versions; `lamps/discovery.py` and
  `tools/setup_wizard.py` try several call signatures, and the Devices tab lets you enter
  everything by hand regardless.
- The Tuya cloud linking (one-time) can be finicky depending on the account - see
  `DEVICE_NOTES.md`.
- Linux support is newer and less proven than Windows (see [Linux](#linux-from-source)).

## Development history

Phase 1 proved local control on one bulb (`tools/phase1_test.py`, `scan_devices.py`,
`setup_wizard.py`); then came the multi-lamp device list, loopback audio, the RGB/HSV
modes, per-lamp worker threads with backoff, Beat Sync / Peak Flash / Beat Sync White, the
Chase overlay and the manual app, crash-proof persistence and keep-awake. Later releases
added the shared beat clock, the pulse sequencer, Group Switch, music-driven colour (pitch,
key), lamp recovery, the dark theme with the info panel, the mode-dependent Quick
Controls and the pulse sequencer in every colour mode. (An early 8-band spectrum mode and
per-lamp colour modifiers were later removed.) Release notes: [Releases](https://github.com/juhaj77/tuya-music-sync/releases).

---

# License

[MIT](LICENSE) - free to use, modify and share.
