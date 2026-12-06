---
name: Music Hackspace
description: The band's running order, read from your seat with an instrument in your hands, carried through every page of the jam.
colors:
  bg: "#0b0b0c"
  panel: "#121214"
  panel-2: "#17171a"
  raised: "#1e1e21"
  line: "#2a2a2c"
  line-strong: "#3d3c3a"
  ink: "#f2efe9"
  muted: "#8f8b84"
  faint: "#6b6862"
  accent: "#ff6a1a"
  accent-ink: "#1a0b02"
typography:
  countdown:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "160px"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "-0.04em"
    fontFeature: "tnum"
  display:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "44px"
    fontWeight: 600
    lineHeight: 1.08
    letterSpacing: "-0.03em"
    fontFeature: "tnum"
  page-title:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "30px"
    fontWeight: 600
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "28px"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-0.02em"
  stat-value:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "24px"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "-0.025em"
    fontFeature: "tnum"
  title:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "22px"
    fontWeight: 600
    letterSpacing: "-0.02em"
    fontFeature: "tnum"
  choice-lg:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "24px"
    fontWeight: 500
    letterSpacing: "-0.02em"
  choice:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "17px"
    fontWeight: 500
  choice-sm:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 500
  panel-title:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 600
  body:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.5
  mono:
    fontFamily: "Geist Mono, ui-monospace, Consolas, monospace"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.6
rounded:
  none: "0px"
  control: "2px"
  panel: "2px"
  circle: "50%"
spacing:
  grid-gap: "14px 12px"
  row-top: "16px"
  row-bottom: "18px"
  word-gap: "22px"
  open-bleed: "24px"
  number-column: "56px"
  settings-gap: "40px"
  page-x: "64px"
  column-gap: "72px"
  side-column: "340px"
  topbar-x: "16px"
  session-x: "24px"
  complete-x: "32px"
  panel-gap: "24px"
  panel-pad: "20px"
  tile-pad: "14px"
components:
  count-in:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.accent-ink}"
    typography: "{typography.page-title}"
    rounded: "{rounded.control}"
    padding: "0 22px"
    height: "84px"
    width: "100%"
  count-in-hover:
    backgroundColor: "#ff8340"
  count-in-disabled:
    backgroundColor: "#1b1b1d"
    textColor: "{colors.faint}"
  row:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.ink}"
    typography: "{typography.display}"
    rounded: "{rounded.none}"
    padding: "16px 0 18px"
  row-open:
    backgroundColor: "{colors.panel}"
    padding: "0 24px"
  word-toggle:
    textColor: "{colors.muted}"
    typography: "{typography.choice}"
    rounded: "{rounded.none}"
    padding: "2px 0"
  word-toggle-hover:
    textColor: "{colors.ink}"
  word-toggle-on:
    textColor: "{colors.accent}"
  mode-option:
    textColor: "{colors.muted}"
    padding: "12px 0 14px"
    rounded: "{rounded.none}"
  mode-option-on:
    textColor: "{colors.accent}"
  search-field:
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.none}"
    padding: "9px 0"
  stepper-button:
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "34px"
    width: "34px"
  band-line:
    textColor: "{colors.ink}"
    typography: "{typography.headline}"
    padding: "10px 0"
  you-tag:
    textColor: "{colors.accent}"
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.accent-ink}"
    rounded: "{rounded.control}"
    padding: "8px 20px"
  button-primary-disabled:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.muted}"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "8px 20px"
  button-secondary-filled:
    backgroundColor: "{colors.panel-2}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "36px"
    padding: "0 14px"
  panel:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
    padding: "20px"
  stat-tile:
    backgroundColor: "{colors.panel-2}"
    textColor: "{colors.ink}"
    typography: "{typography.stat-value}"
    rounded: "{rounded.panel}"
    padding: "14px"
  turn-box:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.muted}"
    rounded: "{rounded.panel}"
    height: "98px"
  turn-box-you:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.accent-ink}"
  toggle-switch:
    backgroundColor: "{colors.line-strong}"
    rounded: "{rounded.control}"
    width: "36px"
    height: "20px"
  toggle-switch-on:
    backgroundColor: "{colors.accent}"
  slot-chip:
    backgroundColor: "{colors.panel-2}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "4px 10px"
  slot-chip-on:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.accent-ink}"
---

# Design System: Music Hackspace

Scope: the whole app. Start (`/start`: `start-page/src/App.tsx` and `start-page/src/start/`), Session (`/session`: `templates/session.html`, `static/session/session.css`, canvases drawn by `static/session/session.js`), Complete (`/complete`: `start-page/src/complete/`), My sessions (`/my-sessions`: `templates/my_sessions.html`) and the shared top bar (`templates/topbar.html`). The shared tokens live twice and are kept in sync by hand: the `@theme` block in `start-page/src/index.css` (start and complete pages) and `:root` in `static/style.css` (Flask pages). The start page adds its own `--ro-*` aliases in `start-page/src/start/start.css`; they carry the same values (`--ro-open` is `panel`, `--ro-rule` is `line`, `--ro-rule-strong` is `line-strong`) plus `faint`, which exists only there.

## Overview

**Creative North Star: "Running Order"**

The app is the band's setlist, read from your seat with an instrument in your hands. The start page states it most purely: five numbered lines (instrument, artists, genre, key/tempo/length, mode) carry oversized values, each line is itself the button that opens its picker in place underneath, and a sticky right column lists the band with your own part struck through and tagged "You", then a single orange Count in. The other pages inherit the same world (ground, ink, rules, type, the one orange and the 2px corner) while keeping their own working layouts: the session is a mixing desk of waveforms and transport, the complete page a results sheet, My sessions a plain list.

The world is a near-black stage with warm white ink, small sentence-case labels, one-pixel rules and one signal orange. Hierarchy comes from size and weight (44px values against 13px labels; a 160px countdown against 14px status), not from colour. Orange marks only what is chosen, what is you, and the one thing to press next.

Rejected by the user and binding: costume themes (fake hardware, vintage props, skeuomorphic gear) and condensed or all-caps type. The benchmark for "professional" is pro music software (Ableton, Splice, Native Instruments). Desktop only.

**Key Characteristics:**
- A setlist in type: numbered lines, 44px values, 13px labels, hairline rules between lines.
- One signal orange per view: the primary action, chosen states, the player, and the hero on the path.
- Flat: no glows, no inset highlights; shadows only under floating overlays.
- Every corner 2px; circles stay circles.
- Geist throughout with tabular figures for numbers; Geist Mono only for real machine data.
- Sentence case everywhere, including status and buttons.

## Colors

A near-neutral black and warm-white pair with one saturated orange; everything else is a step of grey.

### Primary
- **Signal Orange** (`accent`): the mark of a choice, the player, and go. Per view it fills exactly one primary action (Count in, Play/Pause, Finish once it is ready, Play again, Open, Send jam request). It marks chosen states (chosen word toggles with a 2px orange under-rule, the chosen mode's top rule and name, the outline on a chosen photo, the chosen time slot, checked toggle switches, the top match's outline and score bar, the "your average" scale markers, pressed metronome text). It marks the player ("You", the mic icon and live mic waveform, the mic dot while listening, the played part of the timeline, your-turn blocks and the your-turn box, your own messages in the jam thread). On the complete page it marks the hero at the end of the path (hero box, path end, hero stop and label, hero card). It is also the focus ring, text selection and caret. Contrast 6.9:1 on the page, 6.5:1 on a panel.
- **Orange Ink** (`accent-ink`): text and marks on Signal Orange only (button labels, the your-turn box and its beat dots). 6.7:1 on orange.

### Neutral
- **Stage Black** (`bg`): the page and the top bar.
- **Panel** (`panel`): the first tonal lift. The start page's open running-order line (its Open Row), the session's mic scope, timeline, turn box and mute buttons, the complete page's panels, My sessions' rows, the menu and the jam dialog.
- **Panel Two** (`panel-2`): a second lift for things inside a panel: the complete page's stat tiles, artist pads, path boxes and stop cards, secondary buttons and the jam text area; the session timeline's section bands.
- **Raised** (`raised`): hover and pressed fills (menu rows, pressed mute buttons), disabled primary buttons, avatars, the call blocks on the timeline, skeleton placeholders.
- **Warm Ink** (`ink`): values, headings, band lines, chosen and hovered text, the slider thumb, sparklines and the other score bars. 17.1:1 on the page, 16.3:1 on a panel.
- **Muted Ink** (`muted`): labels, line numbers, unchosen words, notes, status text, action words ("Choose", "Change"). 5.8:1 on the page, 5.5:1 on a panel, 4.9:1 on raised.
- **Faint Ink** (`faint`, start page only): empty values ("Choose an instrument" at 44px), your struck-out instrument, removed style tags, disabled Count in and stepper glyphs. 3.5:1.
- **Hairline** (`line`): 1px rules between running-order lines, band lines and player rows; panel and tile borders.
- **Strong Rule** (`line-strong`): borders that must read as controls (secondary buttons, stepper buttons, search underline, unchosen mode top rules), link underlines, slider and scale tracks, the unplayed waveform, toggle switches when off.

### Named Rules
**The One Signal Rule.** Orange means "this is chosen", "this is you", or "press this next". Each view has at most one orange-filled action; everything secondary (New session, Save, Jam, Delete, Cancel) is neutral. Orange never decorates, never marks a heading, never fills a hover, and never colours plain status text.

**The Faint Is Not Text Rule.** Faint Ink (3.5:1) carries only large text (the 44px empty values, the 28px struck instrument) and disabled or removed states. Body-size reading text is Muted Ink or brighter.

**The Neutral Data Rule.** Data that is not the player's own is drawn in palette neutrals: sparklines and the other score bars in Warm Ink, map markers in ink, a light grey and Muted Ink, emphasised words in Warm Ink at a heavier weight. Colour never encodes a category.

## Typography

**Display Font:** Geist (variable, self-hosted: bundled by @fontsource on the Vite pages, `static/fonts/geist.woff2` on the Flask pages; ui-sans-serif, system-ui fallback)
**Label/Mono Font:** Geist Mono (machine data only)

**Character:** One grotesque at many sizes, tightened as it grows (-0.04em at 160px, -0.03em at 44px, about -0.02em from 22px to 34px). Weight carries state: 600 for set values, headings and primary buttons, 500 for choices and empty values, 400 for labels and notes.

### Hierarchy
- **Countdown** (600, 160px, 1, -0.04em, tabular figures, Signal Orange): the 3-2-1 before the backing track starts, alone on a dimmed overlay.
- **Display** (600, 44px, 1.08, -0.03em, tabular figures): the running-order values. Secondary words inside a value ("from your artists", "Auto tempo", "/ 2 bars", the "+" and "/" separators) drop to Muted Ink at weight 400 in the same size. An empty value is Faint Ink at weight 500.
- **Page title** (600, 30px, -0.025em): "Session complete"; Count in uses the same voice. My sessions' heading sits at 28px.
- **Headline** (600, 28px, 1.2, -0.02em): band lines in the start page's right column; mode names use 26px at 500. The session's turn label is the same voice, scaled to its box (up to 34px; the count into your turn up to 52px).
- **Stat value** (600, 24px, 1, -0.025em, tabular figures): the complete page's measurements and the session's loading timer.
- **Title** (600, 22px, -0.02em, tabular figures): the Length stepper's readout ("1:20").
- **Choice** (500; 24px for instruments, 17px default and search results, 15px for keys, sections, trading and the "more" toggles): word toggles.
- **Panel title** (600, 16px): complete page panel headings ("How you played", "Players like you").
- **Body** (400, 15px to 16px, 1.5): the start page lede (max 60ch), the search input, the complete page's settings line.
- **Label** (400, 12px to 14px, 1.5): line labels, column heads, notes (max 72ch), status, clock, buttons at 14px, badges at 12px. The "You" tag is 12px, 600, +0.02em, orange.
- **Mono** (400, 12px, 1.6): the generation prompt in "See the prompt" and the session's loop info, nowhere else.

### Named Rules
**The Sentence Case Rule.** Every label, button and status line is sentence case at normal tracking: "Play again", "Your hero", "Jam 1", "Your turn", "Send jam request". No uppercase, no condensed widths, no wide-tracked eyebrows.

**The Tabular Geist Rule.** Numbers (line numbers, BPM, lengths, scores, percentages, clocks, the countdown) are Geist with tabular figures. Geist Mono appears only where the text is literally what the machine receives or reports (the prompt, loop info).

## Layout

**Start page.** A two-column grid inside a 1440px container: the running order takes the flexible left column, the band column is fixed at 340px, separated by a 72px gap, with 64px page padding; the top bar's side padding is raised to 64px here so its brand lines up with the running order. Each running-order line is a three-column grid: a 56px number column, the label and value, and an action word right-aligned on the baseline. Pickers indent by the same 56px. An open line bleeds 24px past the column on both sides and fills with Panel; the rules above and below it disappear so it reads as one lifted strip. The band column is sticky (84px from the top) so Count in never scrolls away.

Inside pickers: word toggles wrap in a flowing line (22px by 4px gaps). Instruments show five (Guitar, Piano, Bass, Drums, Voice) plus a "4 more" toggle. Artists: a search line, then 14 featured photos (a spread across genres) in a 7-column grid with 14px by 12px gaps (cells about 110px); any other artist is found by search and joins the grid once picked. The key/tempo/length picker is three equal columns 40px apart, each under a 13px Muted head on a Hairline: Key (Any, the 12 roots in a 6-column grid of two rows, Major and Minor), Tempo (Auto, a 60 to 180 BPM slider and its scale), Length (a minus/plus stepper that adds or removes a whole section at the current tempo, the credit cost in a note beneath). Below them a Hairline and a "Song structure" sentence with a Change toggle that reveals Sections and Each section word toggles. Modes are a 2-column split.

**Session.** A full-height column with 24px padding and 24px gaps. A top row holds the mic icon, the live mic waveform (96px canvas, takes the room) and, in call and response, the turn box (98px tall, 260px to 400px wide). Below: a one-line harmony readout, the 200px timeline, then a centred transport (Play, clock, Save, Finish), the mic status line, the next-section form and a centred row of 72px mute buttons.

**Complete.** A 1320px column with 32px side padding and 24px gaps: the summary panel full width (a 4-up grid of stat tiles, minimum 220px), then two panels side by side (You sounded most like; Players like you), then the path to your hero full width.

**My sessions.** A 760px column, 32px by 24px padding, a 28px heading, a muted lede, and a list of rows 12px apart.

Desktop only. The start page has no breakpoints. The session and complete pages carry a few collapse rules (session below 640px, complete below 900px, 700px and 520px) that keep them usable in a narrow window; they are not a mobile design and should not be extended into one.

## Elevation & Depth

Flat. Depth is one or two tonal steps (Stage Black to Panel to Panel Two) and one-pixel rules: hairlines between lines, a 2px top rule on mode options, a 2px under-rule on chosen words. No glows and no inset highlights anywhere, including the session's your-turn box, which fills orange flat. Shadows exist only under layers that float over the page.

### Shadow Vocabulary
- **Menu overlay** (`box-shadow: 0 12px 32px rgb(0 0 0 / 0.45)`): the top bar's menu panel.
- **Dialog overlay** (`box-shadow: 0 20px 60px rgba(0,0,0,0.5)`): the jam dialog, over a `rgba(5,6,8,0.7)` backdrop.
- Photo labels on the complete page's artist pads carry a `0 1px 2px rgba(0,0,0,0.7)` text shadow and a bottom scrim gradient for legibility over images; this is not elevation.

### Named Rules
**The Float-Only Shadow Rule.** A shadow means "this sits above the page and will go away" (a menu, a dialog). Nothing that lives in the page flow casts one.

**The No Cards Rule.** On the start page, and on any new surface, nothing is boxed: groupings are made with one-pixel rules and alignment, and the only filled surfaces are the open line and Count in. Known exception, kept deliberately at the user's request: the session, complete and My sessions pages keep their existing layouts, so the session's bordered mic scope, timeline, turn box and mute buttons, the complete page's bordered panels with nested stat tiles, pads and cards, and My sessions' bordered rows remain. Restyle them within the palette; do not copy them onto new surfaces.

## Shapes

Square by default. Every corner is 2px (`rounded.control` and `rounded.panel` are both 2px): Count in, buttons, panels, tiles, photo cells, the stepper buttons, the slider thumb (a 2px-rounded square, not a circle), toggle switches and their knobs, focus rings, the menu and the dialog. Word toggles, rows, inputs and mode options have no radius and no box at all: they are text with a rule. Circles stay circles where the object is round by nature: avatars, the scale marker, beat dots, the mic dot, path stops, the spinner. Photos are square crops, desaturated at rest on the start page (grayscale 0.55, brightness 0.82) and shown in full colour on hover or when chosen.

**The 2px Ceiling Rule.** No corner exceeds 2px. Anything that would need a larger radius to look right is the wrong component.

## Components

### Count in (signature button)
The start page's single start action, and its largest block of colour.
- **Shape:** full column width, 84px tall, 2px corners, 22px side padding; "Count in" (30px, 600) left and "Start the session" (14px, 500) right.
- **Color:** Signal Orange with Orange Ink text.
- **Hover / Active:** a lighter orange (#ff8340); presses down 1px.
- **Focus:** a 2px Warm Ink ring offset 3px (orange would vanish against itself).
- **Disabled:** near-black fill (#1b1b1d) with Faint Ink text; the reason appears below it in a polite live-region hint.

### Buttons (other pages)
- **Shape:** 2px corners; 14px to 16px Geist at 600 for primary, 500 to 600 for secondary.
- **Primary:** Signal Orange with Orange Ink (Play/Pause at 8px 20px and at least 96px wide; Play again at 48px tall; Open; Send jam request). One per view. The session's Finish is secondary until the take is ready, then turns primary.
- **Secondary:** transparent or Panel Two with a 1px border (Strong Rule on the session and My sessions, Hairline on the complete page) and Warm Ink text, or Muted Ink for Delete; hover brightens the border or text. Disabled drops text to Muted Ink and the border to Hairline.
- **Press:** Play again scales to 0.97 and drops 1px; Count in drops 1px.

### Running-order line (signature row)
- **Structure:** number, label above a 44px value, action word ("Choose" when empty, "Change" when set, "Done" when open). The whole line is one button with `aria-expanded`.
- **States:** hover brightens the action word to Warm Ink and lifts an empty value from Faint to Muted; open fills with Panel and bleeds 24px.
- **Motion:** the picker opens by height and opacity over 0.34s with an expo-out curve (cubic-bezier 0.16, 1, 0.3, 1); reduced motion is honoured.

### Word toggles (chips, as type)
- **Style:** bare text in Muted Ink with a transparent 2px under-rule, no background, no radius.
- **State:** hover to Warm Ink; chosen turns Signal Orange with an orange 2px under-rule (`aria-pressed`); disabled drops to 45% opacity.
- **More / Change toggles:** 15px Muted Ink with a Strong Rule underline, never orange.

### Photo cells (start page pickers)
- **Style:** square image (about 110px at 1440px wide) with 2px corners, desaturated at rest, a 13px caption beneath clamped to two lines; artists without a photo get a flat dark tile with the name bottom-left.
- **State:** hover restores colour and brightens the caption; chosen adds a 2px orange outline offset 2px and bolds the caption; keyboard focus uses a Warm Ink outline on the image.

### Inputs / Fields
- **Search:** no box. 16px text on a Strong Rule underline, with "14 featured below" right-aligned on the same line in 12px Muted Ink.
- **Tempo slider:** 4px track with 2px corners, orange fill up to the value and Strong Rule beyond; an 18px Warm Ink square thumb with 2px corners. While tempo is Auto the fill is removed and the thumb turns Muted Ink, so only the chosen "Auto" word is orange; the value line reads "Auto tempo" (a seeded tempo between 75 and 130 BPM).
- **Length stepper:** two 34px square buttons with a Strong Rule border and 2px corners around a 22px Title readout; hover borders go Warm Ink, disabled glyphs go Faint.
- **Session form fields and the jam text area:** Panel or Panel Two fill, 1px Hairline border, 2px corners, Warm Ink text.

### Toggle switches (top bar menu)
- 36px by 20px, 2px corners, Strong Rule track with a 16px Warm Ink square knob; checked turns the track Signal Orange and slides the knob 16px; disabled at 45% opacity.

### Mode options
- Two columns, each a 2px Strong Rule on top, a 26px name and a 13px blurb. Chosen: the top rule and name turn orange. Call and response reveals a "Trading" row of small word toggles with a note.

### Band column
- "The band" label, then band parts at 28px between Hairlines. Lines enter and leave with a 6px vertical slide and fade (0.18s) and reflow by layout animation. The last line is yours: your instrument struck through in Faint Ink (2px strike) with the orange "You" tag, or "Your instrument" in Faint Ink before you choose.
- Below Count in: a muted meta note about the sections or the exchanges, and a "See the prompt" text link that reveals the prompt in Geist Mono under a Hairline.

### Session instruments (signature)
- **Mic waveform:** the live mic drawn in Signal Orange on a Panel strip; the mic icon is Muted until the mic is on, then orange.
- **Timeline:** the played part of the waveform in Signal Orange, the rest in Strong Rule, chord names in 13px Warm Ink with alternate chord regions shaded in Panel Two, bar lines and beat ticks in Strong Rule; in call and response a lane of Raised "Listen" blocks and orange your-turn blocks. The canvases read the CSS tokens at load, so they follow the palette.
- **Turn box:** Panel with a Hairline at rest (muted label); counting into your turn it takes an orange border and an orange number; on your turn the whole box fills Signal Orange with Orange Ink text and a row of beat dots that tick off. Flat, no glow.
- **Countdown:** the 160px orange number over a `rgba(11,11,12,0.86)` veil, with a 14px muted hint.
- **Mute buttons:** 72px Panel tiles with a Hairline border, a 24px icon over a 12px label; pressed goes Raised with orange text.

### Complete page results
- **Panels:** Panel fill, Hairline border, 2px corners, 20px padding, a 16px panel title and a 14px muted note. Values that are placeholders carry a dashed "Sample data" badge; while analysing, skeletons in Raised pulse and sweep (1.8s, still under reduced motion).
- **Stat tiles:** Panel Two, 14px padding; a 14px muted label, a 24px tabular value, a scale (4px Strong Rule track, the "your average" marker as an ink circle with a 2px orange ring) and an ink sparkline.
- **Artist pads:** photos under a dim layer and bottom scrim; the top match gets a 2px orange ring and an orange score bar, the others ink bars.
- **Players like you:** rows between Hairlines with a 40px initial avatar, an 11px bordered instrument chip, a tabular score and a secondary Jam button.
- **Path to your hero:** a "You played" box and an orange-bordered hero box with orange text; a map whose path runs from Muted Ink to Signal Orange, neutral markers, the hero stop and label in orange; stop cards ("Jam 1", "Your hero") in Panel Two, the hero card with an orange border.
- **Jam dialog:** Panel with a Strong Rule border and the dialog shadow; time slots as small 2px chips (chosen fills orange); your own messages in orange bubbles, theirs in Raised.

### Navigation (shared top bar)
- 48px Stage Black bar with a Hairline beneath and 16px side padding (64px on the start page). Brand in Warm Ink at 600; "My sessions" in Muted Ink brightening to Warm Ink on hover. A 36px menu button that takes a Panel fill and Hairline border on hover or when open; the menu is a Panel with a Strong Rule border, 2px corners and the menu shadow, holding 12px muted group headings and rows that go Raised on hover, each with a toggle switch.

## Do's and Don'ts

### Do:
- **Do** express every new setting on the start page as a running-order line: number, 13px label, 44px value, action word, picker opening in place.
- **Do** keep one orange-filled action per view, and make every other button neutral.
- **Do** mark selection with Signal Orange text and a 2px orange rule (or a 2px orange outline or ring on images and boxes), and nothing else.
- **Do** keep reading text at Muted Ink or brighter (5.5:1 on a panel, 4.9:1 on raised); reserve Faint Ink (3.5:1) for large or disabled text.
- **Do** put a short note directly under the control it qualifies, in 13px Muted Ink (the credit cost under Length, "Your instrument is left out of the band").
- **Do** set numbers in Geist with tabular figures.
- **Do** read colours from the shared tokens, including in canvas and SVG drawing, and change `index.css` and `static/style.css` together.
- **Do** keep the focus ring visible: 2px orange; Warm Ink where the background is orange.

### Don't:
- **Don't** use costume themes: fake hardware, knobs, LEDs, wood, vintage props or skeuomorphic gear.
- **Don't** use condensed or all-caps type, or wide-tracked uppercase labels, anywhere including canvas text.
- **Don't** use orange for headings, hover fills, decoration, categories or plain status text; it is for the primary action, chosen states, the player and the hero.
- **Don't** add glows, inset highlights or shadows on in-flow surfaces; shadows belong to menus and dialogs only.
- **Don't** add new cards or boxed panels; the bordered panels on the session, complete and My sessions pages are a kept exception, not a pattern.
- **Don't** round any corner beyond 2px, or turn a square control into a pill.
- **Don't** use Geist Mono for labels or numbers.
- **Don't** introduce colours outside the palette (no greens for success, no blues for links).
- **Don't** design for mobile; the app is desktop only.
