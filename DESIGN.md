---
name: Local AI Lab
description: Night instrument panel for two local AI machines.
colors:
  signal-teal: "#36d6c3"
  ink-on-teal: "#08201c"
  focus-blue: "#60a9ff"
  ready-green: "#4cd38c"
  warning-amber: "#f5b951"
  failure-red: "#f19186"
  session-purple: "#a78bfa"
  text: "#eaf0f6"
  text-dim: "#8a9eb3"
  text-nav: "#a8bacd"
  bg: "#0b0f14"
  rail: "#0f151c"
  rail-face: "#101720"
  panel: "#131a22"
  panel-raised: "#19222c"
  drawer: "#111820"
  line: "#212e3b"
  line-strong: "#2e4052"
  hover: "#1e2a36"
typography:
  title:
    fontFamily: "\"Space Grotesk\", -apple-system, BlinkMacSystemFont, \"SF Pro Text\", Inter, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "\"Space Grotesk\", -apple-system, BlinkMacSystemFont, \"SF Pro Text\", Inter, system-ui, sans-serif"
    fontSize: "1.15rem"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.02em"
  body:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", Inter, system-ui, sans-serif"
    fontSize: "14.5px"
    fontWeight: 400
    lineHeight: 1.45
    letterSpacing: "0em"
  label:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "0.66rem"
    fontWeight: 700
    lineHeight: 1
    letterSpacing: "0.09em"
rounded:
  card: "0.68rem"
  nav: "0.48rem"
  control: "0.45rem"
  pill: "999px"
spacing:
  rail: "0.85rem 0.65rem 0.9rem"
  page: "1.15rem 1.4rem 1.8rem"
  card: "1.05rem 1.2rem"
  section: "1.4rem"
components:
  button-primary:
    backgroundColor: "{colors.signal-teal}"
    textColor: "{colors.ink-on-teal}"
    rounded: "{rounded.control}"
    padding: "0.7rem 1rem"
  button-outline:
    backgroundColor: "transparent"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    padding: "0.7rem 1rem"
  button-hit:
    backgroundColor: "transparent"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    padding: "0.55rem 0.9rem"
    height: "44px"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.text-dim}"
    rounded: "{rounded.control}"
    padding: "0.25rem 0.8rem"
  card:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.text}"
    rounded: "{rounded.card}"
    padding: "{spacing.card}"
  input:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    padding: "0.38rem 0.6rem 0.38rem 1.9rem"
  chip:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.text-dim}"
    rounded: "{rounded.pill}"
    padding: "0.22rem 0.58rem"
  nav-link:
    backgroundColor: "transparent"
    textColor: "{colors.text-nav}"
    rounded: "{rounded.nav}"
    padding: "0.56rem 0.68rem"
---

# Design System: Local AI Lab

## Overview

**Creative North Star: "The Instrument Rail"**

The Instrument Rail is the left column of the Local AI Lab. It tells you which section you are in, whether a host is up, and that a routing check is not a grade. The rest of the page is the bench: machines, models, and the records those machines produced.

Plain words come first. A control says what it does. Load, Unload, and Confirm are the actions that change a shared machine, so they are at least 44px tall. Technical names stay on the page. Plain English mode swaps labels and leaves every measurement alone.

Depth is a stack of tones. The page is darkest, the top bar is a step up, and a card is a step up from that. Signal teal marks a live host, the selected tab, and a primary action. Cards do not float. A shadow appears on a toast or a tooltip, which actually sit above the page.

**Key Characteristics:**

- Rail is 228px, 64px when collapsed, and a top bar below 52rem.
- Signal teal is `#36d6c3`. It is the live color and the primary action.
- Body type is 14.5px SF Pro Text. Labels and meters use ui-monospace.
- Load, Unload, and Confirm are at least 44px tall. Other small buttons stay small.
- Reduced motion stops the slot shimmer and the tab hover transitions.

## Colors

Night panels, one signal color, and four status colors. Normative values live in `assets/ui.css` `:root`. `assets/app.css` has an older palette; `ui.css` loads last and wins.

### Primary

- **Signal teal** (`#36d6c3`): Live host dot, selected tab, primary button, and ready engine text. Text on a signal-teal fill is **Ink on teal** (`#08201c`).

### Secondary

- **Focus blue** (`#60a9ff`): Keyboard focus ring, 2px, 2px outside the control. The same hex is the info blue.

### Tertiary

- **Ready green** (`#4cd38c`): A model or host that is up.
- **Warning amber** (`#f5b951`): Tight memory, a guardrail, a wait.
- **Failure red** (`#f19186`): Offline, failed, or a destructive confirm.
- **Session purple** (`#a78bfa`): A live session count. It is a status, not a second brand color.

### Neutral

- **Text** (`#eaf0f6`): Body copy on night panels.
- **Dim text** (`#8a9eb3`): Secondary meter labels, including "Kernel & Power". Passes on a panel (`#131a22`).
- **Nav text** (`#a8bacd`): Top-bar links, section tabs, and the sentence "Routing checks, not scores." Passes on the rail-face token (`#101720`).
- **Night** (`#0b0f14`): Page background.
- **Rail** (`#0f151c`): Rail token. The painted bar runs from **Rail face** (`#101720`) down to `#0d131a`.
- **Panel** (`#131a22`): Card and table ground. Cards add a top tone of `#141c24`.
- **Raised panel** (`#19222c`): Inset wells and receipts.
- **Drawer** (`#111820`): Model drawer and dialog ground.
- **Hairline** (`#212e3b`): Default border.
- **Strong hairline** (`#2e4052`): Inputs, the bar's hairline, and toasts.
- **Hover** (`#1e2a36`): Hover fill on top-bar controls and rows.

**The Signal Rule.** Signal teal is for live state and the primary action. Status green, amber, red, and purple report a condition. They do not decorate a card.

## Typography

**Display font:** Space Grotesk (SIL OFL 1.1, bundled as `assets/space-grotesk.ttf`, no web requests) for titles,
headings and dialog titles; added 27 Nov at Ian's request for more character than the system font.
**Body font:** SF Pro Text, then Inter, then system-ui.
**Label font:** ui-monospace, for meters, shortcuts, and group labels.

**Character:** Plain sentences at body size. Uppercase mono labels mark a group or a meter name. They are not headlines.

### Hierarchy

- **Headline** (700, 1.15rem, −0.02em): The sticky page title.
- **Title** (700, 1.25rem): One section heading. Machine cards are a smaller title under the Machines heading, not a second page title.
- **Body** (400, 14.5px, line-height 1.45): Explanations, table cells, and the routing-check reminder. The reminder is 0.875rem (14px) so it stays body text.
- **Label** (700, 0.66rem, 0.09em, uppercase): Rail group names and meter keys such as Kernel & Power.

### Named Rules

**The Plain Label Rule.** A control uses the action's name. Plain English mode may shorten the surrounding words. It does not change a number, a unit, or a host name.

## Layout

The page is one column under a sticky top bar. The bar holds the brand, six primary tabs (Lab, AI Models, Code, Tests, Rankings, See What They Built), and the utility controls. A second row carries the section tabs for the active group: Lab (Overview, Live session, Telemetry, Lab map), AI Models (Models, Run a model), Code (Terminal workspace), Tests (Benchmarks, Blind judging), Rankings (Leaderboard), See What They Built (Showcase). The bench order is Machines, Live session, Telemetry, Leaderboard, Models, Run a model, Benchmarks, Blind judging, Showcase, Lab map, then the publishing footer.

Below 80rem the Showcase tab shortens to "Showcase" and the utility labels collapse to icons. Below 70rem, the run form stacks. Below 52rem, the primary tabs and section tabs wrap onto multiple rows, the network and live pills hide, and the bar keeps Alerts, the theme control and Plain English. Below 34rem, the fleet chip hides the model name and keeps the host.

The network pill ("n/n online") stays in the top bar at desktop widths. Sections clear the sticky bar by 4.6rem when jumped to.

Rankings has two views: **Leaderboard** and **Technical breakdown**. The breakdown is a report, not a score table: a model-family switch, an engine speed ladder from measured sweeps, weight bars, decode and prefill charts over the measured contexts, and a cross-model matrix with average scripted scores. Blank cells mean unmeasured, never zero. The breakdown shows a loading line while it fetches and a readable error if it fails, rather than an empty dark card.

Live session opens on the first real agent run per box, not on a synthetic GPU-runner or sandbox entry with no transcript. The pickers list agent runs before host jobs, and the Overview activity list does the same. The runs explorer's summary and status chips count aborted runs alongside live, done, failed and stale, so the totals match the rows it lists.

The Code tab has its own switch: **Write Code** shows the agent panel and the editor; **Command Lines** shows the terminal workspace. Write Code opens an empty `main.py`; it does not seed a sample file. The filename is editable, **New** makes a fresh buffer, and the **Files** menu switches between buffers stored in this browser. The agent can create the first file from an empty editor. Local and MiniMax replies stream into the agent log as they arrive; Claude, Grok and DeepSeek show a status line and return when their workspace run finishes. The log keeps a live Working counter and a Finished/Error marker. When a reply carries a fenced code block, the transcript collapses it to a line count with "Show full reply"; the editor gets the code, not the log. A fenced language that differs from the open file creates the conventional file instead (`index.html`, `style.css`, `app.js`) and opens its preview. A request that names HTML, CSS or JavaScript opens that conventional file before the prompt is sent, so the model answers in the right language. Any reply with a code block also offers "Save code as <file>" for when the automatic extraction misses. A reply cut off before its closing fence still saves the partial code and shows a truncation warning. Run writes the buffer to a temporary folder on the selected host and runs it with `python3` (20 s timeout); other file types use Preview. Preview is inline and live for HTML, SVG, Markdown, CSS, JavaScript, JSON and text, in a sandboxed frame; HTML, SVG and Markdown open it automatically. Markdown uses the bundled markdown-it renderer, so tables, task lists, strikethrough, links and fenced code all render properly. The agent picker offers Local, Claude, Grok, DeepSeek and MiniMax. Local has a Model list of every preset in the catalog, running or loadable; a loadable model starts on first use, so the first reply can take one to four minutes. The router request waits up to five minutes. Local and MiniMax return an edited file; Claude, Grok and DeepSeek edit a temporary workspace on the target host and the result comes back to the editor. Chat answers without editing. Cloud agents send the file to their provider; DeepSeek needs `DEEPSEEK_API_KEY` on the host. Compare is not wired yet. Command Lines is the real shell path: one tab bar with `+ host` for a shell and a `+ Agent host` menu for OpenCode, Claude, Grok or DeepSeek, a Split view toggle, and a footer with the active model and endpoint. MiniMax runs on the strix hosts as MiniMax Code: the host menus carry OpenCode, Claude, Grok, DeepSeek and MiniMax, with MiniMax launched through `mise exec -- mcode` and DeepSeek through the `dsh-tui` profile. OpenCode and Grok also open a model list of every preset in the catalog; OpenCode runs `opencode mini --model lab/<preset>`, Grok runs `grok -m lab-<preset>`, and "Default model" opens the harness's own default. The list marks each preset as running, installed, or elsewhere; the AI Models page remains the source of truth for files and memory. Write Code's MiniMax agent still uses `mmx` on this Mac for file rewrites. On a coarse pointer, terminals show a full-pane "Tap to type" target and a sticky key bar with Esc, Tab, Ctrl+C, arrows, Enter and Keyboard; the bar follows the visual viewport above the iOS keyboard. Touch controls are at least 40 px, the terminal uses a 12 px font, split view is hidden on phones, and form controls use 16 px text so iOS does not zoom the page. Split view keeps one active terminal per pane; turning it on fills the second pane with a session from the other host, or opens a shell there when none exists. Quick-add targets an empty pane first.

## Elevation & Depth

Depth is tonal. A card is lighter than the page and edged with a hairline. It does not cast a shadow. The active top-bar tab and a running model row keep a 3px inset stripe because that state is easy to miss in a dense list. Decorative left stripes are not part of the system.

### Shadow Vocabulary

- **Toast** (`box-shadow: 0 12px 28px #000b`): A floating notice at the bottom right.
- **Tooltip** (`box-shadow: 0 10px 26px #000a`): The tab label and the mini meter tip.

### Named Rules

**The Tonal Layer Rule.** Panels separate by tone and a 1px edge. A shadow means the thing is floating above the page.

## Shapes

Corners are small and consistent. Cards are 0.68rem. Buttons, inputs, and drawers are about 0.45rem. Filter chips and status pills are full pills. The top bar does not use large radii.

Focus is a 2px focus-blue ring, 2px outside the control. It is the same ring on links, buttons, inputs, and summaries.

## Components

### Buttons

- **Shape:** 0.45rem radius.
- **Primary:** Signal teal fill, ink-on-teal label, 0.7rem 1rem, weight 600. Used for Smoke test.
- **Outline:** Transparent fill, signal-teal border, same padding. Used for Capture and Compare.
- **Hit:** Transparent fill, at least 44px tall, padding 0.55rem 0.9rem. Used for Load, Unload, and Confirm only.
- **Ghost:** Hairline border, dim text, the original compact padding. Used for Copy, Expand, and transcript tools.
- **Hover / Focus:** Hover lightens the fill to the hover tone or strengthens the border. Focus always draws the focus-blue ring.

### Chips

- **Style:** Pill, night fill, hairline, dim label.
- **State:** The selected chip is `#143332` with a `#2c746c` border and signal-teal text.

### Cards / Containers

- **Corner style:** 0.68rem.
- **Background:** Panel, with a slightly lighter top (`#141c24` to `#111820`).
- **Shadow strategy:** None. See Elevation.
- **Border:** 1px hairline.
- **Internal padding:** 1.05rem 1.2rem.

### Inputs / Fields

- **Style:** Night fill, strong hairline, 0.45rem radius. Search has a leading icon and 1.9rem of left padding.
- **Focus:** Focus-blue ring.
- **Error / Disabled:** Disabled controls drop to 45% opacity. A failed action uses failure red for the message.

### Navigation

- **Style:** Eight text links with a 1.12rem icon. Group labels say Monitor and Workbench. Active item uses a teal inset stripe and the wash `#163336` to `#13252a`.
- **Keyboard:** 1–9 jump sections. P toggles Plain English. `/` focuses model search. Arrow keys move inside a tab list.
- **Dialogs:** The glossary and the model drawer trap Tab, set the page inert, and return focus to the control that opened them. Escape closes the glossary first, then the drawer.
- **Phone:** The primary and section tabs wrap onto multiple rows. Alerts, the theme control and Plain English stay on screen.

### Toast

- **Style:** Raised night fill at 95% opacity, strong hairline, 0.48rem radius, the toast shadow.
- **Motion:** Enters in 0.18s. Reduced motion does not add a new entrance. The slot shimmer on a loading meter is off when the user asks for less motion.

## Accessibility and contrast

Both systems keep body text on its own ground: Night text on the night panel, Day and Industry text on their light surfaces. Dim labels are chosen to pass on the panel they sit on, not on the page behind it. Amber warnings use the darker amber token on light grounds so they stay readable, and the Overview host state turns failure red when a box is offline instead of staying neutral.

Industry needed its own light-background pass for the run empty state, the Code menus and the split toggle; those surfaces do not inherit the night palette. The technical breakdown announces loading and failure in text rather than leaving a blank card. Keyboard focus keeps the same 2px focus-blue ring in every theme, and the model card's arrow-key tabs and the theme menu's Up/Down/Escape handling work without a pointer.

## Delivery

The page installs as an app: `assets/sw.js` serves a network-first shell cache named `benchmaxxer-shell-v8`, which holds the page, CSS, JS, images and the Barlow/Space Grotesk fonts for offline opening. The cache only answers when the lab cannot be reached; live data and every POST pass straight through, so a cached reading is never shown as current.

`bench.py` builds its asset map recursively (`assets/**`), so `assets/fonts/*.woff2` and the other nested files are served with the right type. When a shell file changes, bump the cache name in `sw.js`; the activate handler deletes the old cache. The Lab map reloads in the palette that matches the saved theme, including on first load.

## Do's and Don'ts

### Do:

- **Do** keep the six primary tabs as the way to move between jobs, with the section row inside a job.
- **Do** use Signal teal for a live state and the primary action.
- **Do** keep Load, Unload, and Confirm at least 44px tall.
- **Do** keep Alerts, the theme control and Plain English reachable on a phone.
- **Do** separate panels by tone and a hairline.

### Don't:

- **Don't** add brochure chrome: hero metrics, gradient text, glass panels, or marketing cards.
- **Don't** grow every compact button to 44px. Copy and transcript tools stay compact.
- **Don't** hide the engine name by clipping the fleet chip.
- **Don't** put a left stripe on a card that already has a full border and a text label.
- **Don't** report a routing check as a score.

## Themes

The control beside Alerts offers four themes. The first two are the Instrument Rail system described above; the
second two are the Industry system imported from Claude Design's `BenchmaXXer v6` canvas (4 Dec 2026). The menu opens
on the saved choice, Up/Down move through the options, and Escape or Tab closes it and returns focus to the control.

| Value in `lab.theme` | Label | System | Ground | Corners |
|---|---|---|---|---|
| `dark` (default) | Night | Instrument Rail | `#0b0f14` | 0.68rem cards |
| `light` | Day | Instrument Rail, light tokens | `#edf3f4` | 0.68rem cards |
| `industry` | Industry | Industry, light | `#f2f2f3` | 0 (2px controls) |
| `industry-dark` | Industry dark | Industry, dark | `#161d25` | 0 (2px controls) |

`applyTheme()` in `assets/app.js` writes `data-theme` on `<html>`, stores `lab.theme`, updates `meta[theme-color]`,
and reloads the Lab map in the matching light or dark palette. The boot script in `index.html` applies the stored
theme before the first paint. `assets/ui.css` maps every existing semantic token (`--bg`, `--panel`, `--line`,
`--text`, `--dim`, `--teal`, `--drawer-bg`, `--surface-hover`, `--on-teal`) to the Industry palette, then adds
component overrides for the app bar, cards, leaderboard rows, Code workspace and the model sheet. Terminals keep
their dark canvas in every theme.

### Industry tokens

- Ground `#f2f2f3`, surface `#e9e9ea`, raised `#f7f7f8`, text `#1d1f20`, muted `#5d5d60`, accent `#5980a6`, divider
  `#d4d4d7`. Dark: ground `#161d25`, surface `#1d252e`, raised `#232c36`, text `#eceef1`, muted `#8f9aa6`, accent
  `#94bce3`, divider `#2d3742`.
- Display face **Barlow Condensed 600**; body **Barlow 400/500/700**. Both are bundled under `assets/fonts/` as
  woff2 (SIL OFL 1.1, `assets/fonts/OFL.txt`) so the page makes no web-font requests.
- Body 13px/1.45 in the Industry shell. Card section headings 16px Barlow Condensed with a 1px bottom rule. Labels
  12px muted. Fact values 12px ui-monospace. Stat values 16px tabular.
- Status pills come in three sizes: `pill-lg` in the app bar, `pill-md` on rows, `pill-sm` inside cards. The new
  model card's `not measured` badge is the small size.

### Model card (v6)

The model drawer is now a 980px sheet with a header, a chip row, three tabs, a main column and a sticky right rail.

- Header: 28px square monogram, `host / preset` in mono, a Copy button, then previous/next/close. The architecture
  name sits underneath.
- Chips: plain text generation or images, format, engine, ROCm version, quantization, context and host. Each chip
  has a 7px colour square.
- Tabs: **Model card** (summary, Details, How to use), **Evaluation (n)** (measured rows, specifications, fit,
  storage and recipes), **Captures (n)** (saved captures only).
- Details is a two-column table: 40% muted label, mono value, right-aligned.
- How to use prints a copyable `curl` request against the lab router at `http://127.0.0.1:18150/v1` and states the
  503 priority rule.
- The rail carries state and Load/Unload (44px), the recipe line, "Try it in coding space", memory per machine, and
  four stat tiles (Runs, Captures, Context, Machine). A `not measured` badge replaces the prototype's `sample data`
  badge when no run is saved. Values are live; nothing on this sheet is invented.
- The tab strip is a real tab list: each tab names its panel, and Left/Right move one tab, Home/End jump to the ends.
  When a Load or Unload request fails the button recovers its enabled state instead of staying disabled.
- Focus trapping, Escape order (glossary first, then the sheet), prev/next and focus return are unchanged.

### Machine cards (Overview)

Each machine is one card: `BOSGAME M5 · strix1` with a ROCm badge and an Online state, the product photo, and a
2×2 segmented gauge block (CPU, RAM available, GPU pool free, storage free) with the thread count and uptime
underneath. Below it sit the current-work list, the loaded model, a `Serving` / `Idle` / `Offline` status with the
engine and quant badges, three actions (Open coding space, Watch live activity, Open command line) and the live
session preview. The work list and preview can be paused while you read them. Gauges fill from the used percentage;
the values stay in the host's own units. The photo is the BOSGAME product image and stays local to the dashboard.

### Machine strip

A single bar under the section tabs reads "Live: machine readings" on the left, then one non-wrapping group:
"Run on" and both host pills. A pill carries the host dot, name, running model and free GTT. Clicking a pill opens
Run a model and sets that machine as the target. Below 92rem the power/temperature pair drops, below 78rem the
engine drops, below 66rem the model name shortens, and below 34rem only the dot and host remain. Both pills stay on
one row; the model name ellipsizes instead.

## Remaining v6 gaps

The export includes more screens than this pass rebuilt. These remain, in rough priority order:

1. **Leaderboard layout.** v6 has a wide rank table with inline speed bars, thermal column and a bordered Details
   button. The current table keeps the v5 columns and the score breakdown.
2. **Benchmarks and Outputs.** v6 merges coverage, captures and timings into one card with tabs; the current app
   already has tabs but different card geometry and copy.
3. **Code and Command Lines.** The structure is close; v6's toolbar and model pickers use different spacing and
   chip treatments. Only the surface colours were ported.
4. **Load settings.** v6 exposes context, temperature, batch size and flash attention in the model card and saves
   them as a preset. `/load` accepts no such options, so the card shows the recipe read-only.
5. **Sample-data labels.** v6 marks prototype values with a `sample data` tag. Production uses `not measured` only
   where a value is genuinely absent; do not copy prototype numbers.
6. **Motion.** v6 uses staggered row entrances and a spring slide for the sheet. The current sheet keeps the existing
   0.18s slide; reduced motion already suppresses it.
