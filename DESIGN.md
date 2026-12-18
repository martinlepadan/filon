---
name: Filon
description: Catalogue de convention pour suivre ses candidatures de stage, une encre sur papier journal gris.
colors:
  ink: "#141414"
  ink-2: "#33312d"
  muted: "#5a5751"
  paper: "#e3e1da"
  sheet: "#ebe9e3"
  sheet-2: "#d6d3cb"
  rule: "#b4b0a7"
  rule-strong: "#85817a"
  hall-red: "#c8322d"
  hall-ink: "#f6f4ee"
  biro: "#22409a"
  late: "#a8231d"
  late-soft: "#e6cdc6"
  accent-soft: "#d0ccc3"
typography:
  display:
    fontFamily: "Archivo, Arial Narrow, system-ui, sans-serif"
    fontSize: "40px"
    fontWeight: 900
    lineHeight: 0.9
    letterSpacing: "-0.01em"
    fontVariation: "'wdth' 62"
  headline:
    fontFamily: "Archivo, Arial Narrow, system-ui, sans-serif"
    fontSize: "44px"
    fontWeight: 800
    lineHeight: 1.02
    letterSpacing: "-0.005em"
    fontVariation: "'wdth' 68"
  title:
    fontFamily: "Archivo, Arial Narrow, system-ui, sans-serif"
    fontSize: "32px"
    fontWeight: 800
    lineHeight: 1.02
    letterSpacing: "-0.005em"
    fontVariation: "'wdth' 68"
  title-sm:
    fontFamily: "Archivo, Arial Narrow, system-ui, sans-serif"
    fontSize: "21px"
    fontWeight: 800
    lineHeight: 1.1
    fontVariation: "'wdth' 68"
  code:
    fontFamily: "Archivo, Arial Narrow, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 800
    lineHeight: 1
    fontVariation: "'wdth' 68"
  item-title:
    fontFamily: "Archivo, Arial Narrow, system-ui, sans-serif"
    fontSize: "15.5px"
    fontWeight: 650
    lineHeight: 1.25
    fontVariation: "'wdth' 88"
  body:
    fontFamily: "Archivo, Arial Narrow, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.5
    fontFeature: "'tnum'"
  prose:
    fontFamily: "Archivo, Arial Narrow, system-ui, sans-serif"
    fontSize: "16.5px"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "Archivo, Arial Narrow, system-ui, sans-serif"
    fontSize: "13.5px"
    fontWeight: 400
    lineHeight: 1.4
rounded:
  none: "0px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "14px"
  lg: "22px"
  gutter: "28px"
  section: "44px"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    rounded: "{rounded.none}"
    padding: "6px 14px"
    height: "36px"
  button-primary-hover:
    backgroundColor: "{colors.ink-2}"
    textColor: "{colors.paper}"
  button-outline:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "6px 14px"
    height: "36px"
  button-outline-hover:
    backgroundColor: "{colors.sheet-2}"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.ink-2}"
    rounded: "{rounded.none}"
    padding: "6px 8px"
  input:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "6px 10px"
    height: "36px"
  segmented-on:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    rounded: "{rounded.none}"
    padding: "4px 14px"
    height: "34px"
  cell:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "9px 11px 10px"
  cell-hover:
    backgroundColor: "{colors.sheet}"
  hall-marker:
    backgroundColor: "{colors.hall-red}"
    textColor: "{colors.hall-ink}"
    typography: "{typography.code}"
    width: "30px"
  tab-active:
    textColor: "{colors.ink}"
    padding: "10px 14px 12px"
  panel:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    width: "540px"
  toast:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    rounded: "{rounded.none}"
    padding: "8px 10px 8px 16px"
---

# Design System: Filon

## Overview

**Creative North Star: "Catalogue de convention"**

Filon is printed like a convention catalogue: grey newsprint, one black ink, every internship offer a numbered cell packed edge to edge inside its hall. The halls are the pipeline stages, lettered A to F in spot red, and each cell carries a table code (A1, B3) the way a stand number does. Over this printed sheet, the student's own ballpoint pen does the deciding: it circles a code she loves, strikes a title she closed, and draws today's route between up to three stops. Print is the app's voice and the pen is hers, and the two never trade places.

Density is high but orderly. Cells share their borders instead of floating apart, the masthead sits on a red rule, and depth is almost absent: the only things that lift off the page are a dialog and the side panel, which is a sheet pulled from the pile. Dark mode is the same newsprint inverted: warm near-black ground, bone ink, the same red, and a lighter biro so the pen stays legible.

The system rejects the SaaS tracker kit (floating rounded cards, pastel status badges, uppercase tracked labels) and the cream-paper editorial look it replaced.

**Key Characteristics:**
- One ink on grey newsprint; spot red and ballpoint blue each carry exactly one meaning.
- Archivo variable in two widths: condensed heavy for headings and codes, normal width for text, tabular figures everywhere.
- Square corners, 1.5px ink lines, cells that share their borders.
- Hand-drawn SVG pen strokes (circle, strike, line) as the signature, always in biro.
- Flat page; shadows only on dialogs and the side panel.
- Plain French in sentence case, addressing the student as « tu ».

## Colors

A monochrome print palette with two inks of meaning: hall red for the catalogue's own structure and for lateness, biro blue for the student's marks.

### Primary
- **Press Ink** (#141414): all text, every outline, filled primary buttons, the active segment, the toast. In dark mode it becomes bone (#e8e5dd).

### Secondary
- **Hall Red** (#c8322d): the hall letter markers A–F, the F of the wordmark (Filon is hall F of its own catalogue) and the favicon, the 3px masthead rule and the rule under the sort's heading. Identical in both themes.
- **Late Red** (#a8231d): overdue dates, warnings, refusals, a withdrawn ad. It is the darker cousin of hall red so text stays readable (dark: #f08a7e).

### Tertiary
- **Ballpoint** (#22409a): only what the student decided herself. The circle around a coup de cœur's code, the stroke through a closed title, the route line and stop circles in Aujourd'hui, selected reasons and chips, the « Coup de cœur » sort button, checked prep items, focus rings, caret and text selection (dark: #93a9ff).

### Neutral
- **Newsprint** (#e3e1da): the page ground (dark: #1a1918).
- **Lifted Sheet** (#ebe9e3): the side panel, dialogs, inputs, hovered cells (dark: #232220).
- **Folded Sheet** (#d6d3cb): newsprint one fold darker, for outline-button hover, the current table row, inline code (dark: #2c2b28).
- **Grey Ink** (#33312d): secondary text, inactive tabs, meta lines.
- **Faint Ink** (#5a5751): placeholders and closed rows; still 5:1 on newsprint.
- **Hairline** (#b4b0a7): 1px row dividers inside lists and tables.
- **Strong Hairline** (#85817a): dividers inside a cell or segmented control, dashed empty-hall outline.

### Named Rules
**Cursor.** One small orange triangle (#e8642c, light outline) everywhere you point or act; text fields keep the text cursor. It is the one orange in the system and lives only in the pointer. A card being moved is a copy held by its middle under the pointer, tilted 1.5°, with the lift shadow. The dock icon and favicon are the wordmark's F: paper on hall red, square.

**The Spot Red Rule.** Hall red appears only on hall letters (the wordmark's F included), the masthead rule and the sort's heading rule; late red only on what is overdue or wrong. Never use red for emphasis, buttons or decoration.

**The Pen Is Hers Rule.** Ballpoint blue marks only a decision the student made (or the focus of her keyboard). The app never writes in biro on its own behalf.

## Typography

**Display Font:** Archivo variable, condensed (`wdth` 62–72), weights 800–900
**Body Font:** Archivo variable, normal width, weights 400–700 (fallback Arial Narrow, system-ui)
**Label/Mono Font:** DejaVu Sans Mono only inside prose code samples

**Character:** One family in two widths, like a catalogue set in a single grotesque: the condensed heavy cut shouts the hall names, table codes and day counts; the normal cut reads the offers. Figures are tabular throughout so dates and counts line up in columns.

### Hierarchy
- **Display** (900, 40px, 0.9, `wdth` 62): the Filon wordmark in the masthead only (32px under 760px). Its F sits in a red hall marker, the rest in ink.
- **Headline** (800, 44px, 1.02, `wdth` 68): view titles such as « Aujourd'hui » and section titles; prose h1 at 46px.
- **Title** (800, 21–36px, 1.02–1.1, `wdth` 68–72): panel title (32px), dialog h2 (30px), sort card title (36px), hall names (21px), panel section heads (19px at `wdth` 72), stats chart heads (24px).
- **Day count** (800, 30px, 1, `wdth` 66): the dates in the route.
- **Code** (800, 15–16px, 1, `wdth` 68): table codes on cells and in the panel.
- **Item title** (650, 15.5px, 1.25, `wdth` 88): cell and row titles, slightly narrowed.
- **Body** (400, 15px, 1.5): interface text; prose at 16.5px/1.6 capped at 72ch.
- **Label** (400, 13.5–14px): meta lines, fact labels, hints, in grey ink.

### Named Rules
**The Sentence Case Rule.** Headings are condensed and heavy but always sentence case with near-zero tracking (-0.005em). Nothing is set in uppercase with letter-spacing.

**The Two Widths Rule.** Width carries the hierarchy, not extra families: condensed for structure and numbers, normal for reading. Do not add a second typeface.

**No Italic Rule.** Archivo ships here without an italic cut, and the browser must never slant it by hand (`font-synthesis-style: none`). Emphasis (`em`) is set at weight 650; a mention such as « doublon ? » is bold; a tool still to work on is underlined in dots. Characters the subset lacks (← → ⌫, fullwidth ＋) are not used in interface text: use `+`, words, or the SVG icons.

## Layout

A full-width page with a 28px gutter (16px under 760px) under a sticky masthead: wordmark and period on the left, centered text tabs, a filled « Trier » button, the theme toggle on the right. Below, the Aujourd'hui route: a wavy biro line above the stops, through a pen circle at the head of each one (up to three, in fixed places), running on to the right edge so it stays long however little is planned, a one-line toolbar (search, view switch, Filtres, Ajouter une offre pushed right), then the board.

The board is a six-column grid with 12px between halls and zero between cells; each hall scrolls on its own and ends at the bottom of the window. The halls share the width at minmax(140px, 1fr); Clos, folded to its one line, takes half a hall (minmax(100px, .5fr)). All six fit from 1001px up (about 160px a hall at 1024, 212px at 1280). A hall is never cut without a way to reach it: when they no longer fit, the board scrolls sideways, with a thin scrollbar and the next hall peeking in at the edge.

### Responsive rules
Widths are designed for, in order, 1920, 1440, 1280, 1024, 768 and 390 pixels, and for a 200-400% zoom.
- **Above 1200px:** the side panel docks right (clamp(440px, 40vw, 540px), 512px at 1280), the main area pads to its left, and the board compresses to six narrow halls (Clos at .7fr) showing only code and title. The route drops the « who » line, and the table view hides its optional columns.
- **1001-1200px:** the panel still docks, but the board keeps full cells and scrolls sideways in the room left. Opening a cell scrolls it into view.
- **1080px and under:** the period under the wordmark goes; tabs never wrap.
- **1000px and under:** halls stop sharing the width (minmax(190px, 1fr), Clos 120px) and scroll sideways with proximity snapping. The panel lays over the page with the lift shadow. The board gets room after its last hall, as wide as the panel, so any hall can be scrolled out from under it. The compare tray hides while a panel is open; the panel has its own « Comparer ».
- **860px and under:** the masthead takes two lines, wordmark and theme toggle above, tabs below.
- **760px and under (phone):** 16px gutter, 32px wordmark. « Trier » leaves the tab row for the first line, next to the theme toggle, so it is always in sight. Tabs scroll and fade at the right edge while more lie past it. The route becomes a short list: one stop a line, pen circle then date then what, « Voir les autres » on the title line. Halls are 84vw columns snapped one at a time; the panel takes the whole screen; dialogs pad 16px.
- **560px high and under (or zoomed 200-400%):** nothing sticks. The masthead scrolls away, halls and tables show all their rows and the page scrolls. In the sort, the card keeps a usable height and the decision buttons follow it in the flow instead of being covered.
- The toast always sits above the compare tray, never on it.

Spacing is a loose 4px-based rhythm: 4, 8, 14, 22 inside components, 28 for page gutters, 44 between major columns in stats and split views. Two-pane views (Veille, Entretiens) use a 250px sticky aside and a fluid main, stacked under 1200px.

## Elevation & Depth

The page is flat print: structure comes from ink lines and from the lighter "sheet" tone, never from shadow. Only two things lift: dialogs and the side panel, as sheets taken off the pile. The sort's stacked deck offsets cards by 6px/8px and 12px/16px with no shadow.

### Shadow Vocabulary
- **Lift** (`box-shadow: 0 18px 44px rgba(20,20,20,.24), 0 3px 8px rgba(20,20,20,.12)`): dialogs, and the panel when it overlays content (1000px and under).
- **Backdrop** (`--backdrop`: ink at 38% in light, black at 62% in dark): the veil behind a dialog, dark enough to read in both themes.
- **Panel edge** (`box-shadow: -14px 0 34px rgba(20,20,20,.14)`): the docked side panel's left edge.

### Named Rules
**The Flat Print Rule.** Cells, halls, buttons, banners and the toolbar never carry a shadow. If something needs to stand out, give it a 1.5px ink outline or the sheet tone.

## Shapes

Square everywhere (0px radius), including inputs and dialogs that browsers would round. Lines come in three weights: 1.5px ink for outlines of cells, controls and section rules; 1px hairline for row dividers; 3px hall red for the masthead rule. Adjacent cells overlap by one line width (margin-top: -1.5px) so they share a single border, like a printed grid. An empty hall says so in plain grey text, with no frame. The only dashed line is the drop slot, in biro, that appears while a card is held over another hall. The only curves in the system are the pen's hand strokes.

## Components

### Buttons
Printed and blunt.
- **Shape:** square, 1.5px ink outline, min-height 36px (32px small, 40px on coarse pointers), 14px semibold.
- **Primary:** filled ink with paper text; hover steps to grey ink.
- **Outline:** transparent with ink outline; hover fills with the folded sheet.
- **Ghost:** no outline, grey ink; hover draws the ink outline.
- **Sort buttons:** 52px tall, condensed heavy 24px labels on the sheet, hover inverts to ink; the coup de cœur button is outlined and filled in biro.

### Chips
- **Style:** square, 1px grey-ink outline, 13–14.5px text, no fill. Used for sort reasons, setup choices and stack tags.
- **State:** selected turns biro (outline doubled with an inset 1px, text bold biro). No pills, no tinted fills.

### Cards / Containers
- **Cell:** transparent on newsprint, 1.5px ink outline shared with its neighbour, 9px 11px padding, exactly as wide as its hall header. Content order, always the same: a top line (table code on the left, « Contact » after it for a person, the note or priority pushed right), title (650, narrowed), organisation on its own, one meta line (place, pay, type), then a hairline and the next step with its date pushed right. Hover lifts to the sheet tone; the current cell gets an inset 2px ink ring.
- **Drop slot:** while a card is held over another hall, an empty cell opens at the top of that hall, as wide as the hall and as tall as the card (up to 160px): dashed biro outline on the sheet, « Déposer dans « Relancé » » in biro. The whole strip of the hall, top to bottom, takes the card.
- **Folds:** secondary material sits under its heading with a small chevron (the veille's bookkeeping sections, the withdrawn ads, the long tail of tools in the stats), one click away and never deleted.
- **Banners and notes:** 1.5px ink outline (late red for a withdrawn ad), no left stripe, no fill.

### Inputs / Fields
- **Style:** sheet background, 1.5px ink outline, square, 36px high.
- **Focus:** 2px biro outline offset 1px; the search box shows it on focus-within. On a cell the ring is drawn over its own border (offset -2px), so the hall never clips it.
- **Error:** message in late red under the form.
- **Checkboxes and radios:** drawn in CSS, never left to the engine (WebKitGTK paints native boxes white in dark mode). The box is a 17px square in a 1.5px ink outline on the sheet. A checked checkbox fills with ink and shows a paper tick; a checked radio is the same square with a small filled square inside. Where the box records her own decision (the prep checklist, setup chips), the fill is biro. In forced-colors mode they fall back to the native controls.
- **Date fields:** an empty date (`.is-empty`, set by the script) shows its placeholder at 35% so it never reads as a date already chosen.

### Navigation
- **Tabs:** plain text 15px in grey ink; hover goes to ink; the current tab is bold ink with a 4px ink bar under it. A single filled ink « Trier » button sits after the tabs.
- **View switch:** a segmented control in a 1.5px ink frame with hairline dividers; the active segment fills with ink.

### Hall header
A 1.5px ink frame holding a red square with the hall letter (condensed 800 20px), the stage name in condensed title type, and the count in a hairline-separated cell on the right. The hall scrolls as a whole and its header stays on top, so header and cells always share one width.

### The pen
Three hand strokes stored as SVG masks so they take the biro colour of either theme: a loose circle (coup de cœur code, route stops, the sort's decision stamp), a rising strike (closed card title), and a wavering line (the route between stops). They are always biro, always drawn over printed content, never used as decoration.

### Side panel
A lifted sheet (540px, narrower between 1001 and 1350px, see Responsive rules) docked right with a left ink rule and the panel-edge shadow, slide-in 0.28s on the expo-out ease. Sticky header with hall marker, code and condensed title; facts as a two-column definition list; sections headed in condensed 19px with chevron disclosures.

## Do's and Don'ts

### Do:
- **Do** set every surface on newsprint (#e3e1da) in press ink (#141414), lifting only to the sheet (#ebe9e3) for the panel, dialogs, inputs and hover.
- **Do** outline with 1.5px ink and let neighbouring cells share one border.
- **Do** use condensed Archivo 800 in sentence case for headings, hall names, codes and day counts, and normal-width Archivo for reading text.
- **Do** keep hall red to hall letters and the masthead rule, and late red to what is overdue or wrong.
- **Do** draw the student's decisions with the pen strokes in biro (#22409a), and nothing else in biro except focus and selection.
- **Do** write labels in plain French, sentence case, addressing the student as « tu ».

### Don't:
- **Don't** round corners or float cards apart with gaps and shadows.
- **Don't** set uppercase tracked labels, kickers or eyebrows above headings.
- **Don't** use pills, tinted status badges, left accent stripes or emoji.
- **Don't** join meta facts with middle dots; separate them with space or put them in their own line.
- **Don't** add shadows to anything but dialogs and the side panel.
- **Don't** use red or blue for emphasis, branding or buttons beyond their single meaning.
