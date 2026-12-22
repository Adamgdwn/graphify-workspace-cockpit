# Cockpit design guide

Last updated: 2026-12-22
Status: active. The owner chose one look for the whole cockpit on 2026-12-07
(direction A below). Screens move to it one at a time; the table at the end
shows which are done.
Audience: any coding agent (Claude Code, Codex or another) and the owner.
Nothing here depends on a particular model or tool.

## Why this exists

The cockpit has two looks. Start here, My workspace, the Harbor example map
and Search use a deep navy and teal look with large, clear headings. Most of
the Workspace tools still use an older grey-black and blue-purple look with
small, low-contrast text, uppercase code-style labels and cramped panels.
The main stylesheet held 827 hard-coded colours and no shared values, so
screens drifted apart as each was built.

The owner chose direction A: bring every screen to the newer look. The two
alternatives were a light theme for reading documents and a denser dark
console look. A light theme can be added later by changing the tokens
in `frontend/src/tokens.css`.

## Principles

1. **One look.** Every screen uses the tokens and components below. If a
   screen needs something new, add it here first, then build it.
2. **Content first.** The page is calm and dark. Teal is kept for actions,
   links and the selected item, so the eye goes there.
3. **Readable.** Body text is 14 to 15 px. Nothing a person needs to read
   is under 12 px. Text meets WCAG AA contrast (4.5:1) against its
   background; the token table says where each text colour may be used.
4. **Plain words.** Sentence case for headings, buttons and labels ("Save
   decision", not "Save Decision"). Buttons start with a verb. Name things
   the way the owner would say them, not the way the code does.
5. **Nothing covers content.** Floating controls sit in a corner that
   content does not use, and never over text, cards or tables.
6. **One scroll.** The page scrolls. Panels do not scroll inside the page,
   except a map canvas or a list in a menu.

## Tokens

Defined once in `frontend/src/tokens.css`, which loads before every other
stylesheet. New and restyled CSS uses `var(--gf-…)`, not raw colour, size or
spacing values. The exceptions are map drawing colours (orbs, glows, edge
gradients), which may stay local to the map stylesheet.

### Colour

| Token | Value | Use |
|---|---|---|
| `--gf-bg` | `#09131c` | Page background (with `--gf-bg-glow` as a soft radial at top left) |
| `--gf-header` | `#0b1921` | Top navigation bar |
| `--gf-strip` | `#0d1c25` | The one-line guide strip under the header |
| `--gf-surface` | `#0d1d28` | Panels and cards |
| `--gf-surface-raised` | `#142732` | Secondary buttons, chips, rows that lift on hover |
| `--gf-input` | `#10212b` | Text inputs, selects and text areas |
| `--gf-menu` | `#132630` | Drop-down menus and popovers |
| `--gf-hover` | `#25404a` | Hover and focus fill for menu items |
| `--gf-line` | `#2a404e` | Borders and dividers |
| `--gf-line-strong` | `#42606c` | Input and button borders |
| `--gf-ink` | `#e5f1f5` | Headings and main text |
| `--gf-ink-soft` | `#b7cbd2` | Body paragraphs and descriptions |
| `--gf-muted` | `#a7bac4` | Labels, counts and metadata |
| `--gf-faint` | `#7f98a3` | Least important metadata only. Allowed on `bg`, `surface`, `surface-raised` and `input`; not on selected or hover fills, where it falls below 4.5:1 |
| `--gf-accent` | `#96e6d9` | Primary button fill |
| `--gf-accent-ink` | `#082428` | Text on the primary button |
| `--gf-link` | `#9ce3d9` | Links |
| `--gf-selected-bg` / `-line` / `-ink` | `#18373c` / `#3c6365` / `#bdf8ed` | The selected tab, filter or toggle |
| `--gf-focus` | `#b4eee4` | Keyboard focus outline |

Status and evidence tones, used for small dots, chip text and left borders,
never for large fills:

| Token | Value | Meaning |
|---|---|---|
| `--gf-documented` | `#84eee4` | Documented or recorded connection |
| `--gf-good` | `#8fe3a8` | Current, passed, included |
| `--gf-warn` | `#ffbf75` | Older copy, stale, needs a look |
| `--gf-danger` | `#ff9a8f` | Diverged, failed, holds unique work |
| `--gf-info` | `#96c8ff` | Neutral information |
| `--gf-proposed` | `#c1a6ff` | Proposed or not yet confirmed |

Every text colour above was checked against every surface on 2026-12-07.
All meet 4.5:1 except `--gf-faint` on the selected and hover fills.

### Type

- Family: `--gf-font` ("Segoe UI", then the system font). Code, paths and
  handles use `--gf-font-mono`.
- Sizes: `--gf-text-xs` 12 px (metadata only), `-sm` 14 px (secondary
  text, controls), `-base` 15 px (body), `-md` 17 px (card titles), `-lg`
  22 px (section headings), `-xl` 26 to 34 px (page titles on tool
  screens), `-display` 32 to 52 px (the large titles on Start here and My
  workspace).
- Page and section headings: weight 640 to 650, letter spacing -0.03em to
  -0.05em at the larger sizes. Body: weight 400, line height 1.5.
- Small uppercase monospace labels (11 to 12 px, letter spacing 0.1em) name a
  panel, as in "3D EVIDENCE MAP". Use at most one per panel, never for
  form labels, buttons or body text.

### Space, shape and layout

- Spacing steps: 4, 8, 12, 16, 24, 32 and 48 px (`--gf-space-1` to `-7`).
- Corners: 5 px for controls, 8 px for menus, 12 px for panels.
- Page container: up to `--gf-page-max` (1560 px) wide, centred, with
  `--gf-page-pad` on each side. Every screen uses the same container, so
  the left edge of content lines up with the logo.
- Running text stops at `--gf-reading` (75 characters) wide.

## Page structure

Every screen has, from top to bottom:

1. The header: logo, then Start here, Overlaps and gaps, Stale copies, Map
   and Search (the owner's two jobs, the map and one search; owner decision
   2026-12-09), and on the right More (every other screen), the AI button,
   help and the connection status. The Harbor example pages keep Start here,
   Map and Search.
2. On a Workspace tool, one guide strip: the tool name and one sentence on
   what to do there.
3. The page container with a page title (`--gf-text-xl`) and one short
   line under it in `--gf-ink-soft`.
4. Content in panels or plain sections.

Empty space is fine; empty panels are not. When a list is empty, show the
empty state inside the page flow, not in a full-height dark box.

## Components

The shared classes for these live in `frontend/src/ui.css`, loaded after the
old stylesheet: `gf-page` and `gf-page-head` (the tool screen container and
its title), `gf-btn` and `gf-btn-primary`, `gf-label`, `gf-input`, `gf-help`,
`gf-panel` with `gf-panel-head`, `gf-panel-title` and `gf-panel-body`,
`gf-chip` (tone through `data-tone="good|warn|danger|info|muted"`),
`gf-stats` and `gf-stat`, `gf-message` (also toned) and `gf-details`. A
screen-specific stylesheet sits beside its component (for example
`components/workspaceScope.css`) and holds only what the shared classes do
not cover. When a screen moves over, delete its old rules from
`frontend/src/styles.css`.

- **Primary button.** One per view, for the main action. `--gf-accent`
  fill, `--gf-accent-ink` text, weight 650, 10 by 15 px padding, 5 px
  corners. Example: **Choose workspace folders →** on Start here.
- **Secondary button.** `--gf-surface-raised` fill, `--gf-line-strong`
  border, `--gf-ink` text, 6 by 12 px padding. Hover brightens by about 15%.
- **Toggle and filter buttons.** Secondary buttons. The selected one uses
  the three `--gf-selected` tokens and `aria-pressed="true"`.
- **Links.** `--gf-link`, underlined, `text-underline-offset: 3px`. A link
  that leaves the page for another screen ends with "→"; one that opens
  outside the cockpit ends with "↗".
- **Panels and cards.** `--gf-surface` fill, `--gf-line` border, 12 px
  corners, 16 to 24 px padding. A card that reports a count shows the number
  large, a plain label under it, and one link to act on it.
- **Status chips.** Small rounded label: status tone for the text and a
  6 px dot, `--gf-surface-raised` fill, `--gf-line` border. Do not fill
  chips with bright colour.
- **Tables.** Header row in `--gf-muted` at `--gf-text-xs`, weight 600, not
  uppercase. Rows divided by `--gf-line`. Cells in `--gf-text-sm`. Numbers
  right-aligned.
- **Forms.** Label above the field, `--gf-text-sm`, weight 600. Inputs use
  `--gf-input` with a `--gf-line-strong` border, 6 px corners and 10 by 14 px
  padding. Help text under the field in `--gf-muted`.
- **Empty states.** One sentence on why it is empty and one link or button
  for what to do next.
- **File paths.** Show the portable handle or the last two parts of the
  path, in `--gf-font-mono`. Put the full path in a `title` attribute or
  behind a copy button. Never repeat the same full path in running text.
- **The AI assistant button.** A 40 px round "AI" button with a home slot
  in the page: on the map, in the title row between the title and the search
  box (the owner's choice, 2026-12-09); on screens without a slot, in the top
  bar beside help. It moves with the page, so it never covers content. The
  owner can drag it anywhere; it then floats at that spot (saved in the
  browser as `copilot_float_pos`), and the house button in the open panel
  puts it back home. The panel opens under the button and closes with
  Escape. When the local model service is offline, the button is dashed, says
  so on hover, and the empty panel explains how to start it. A screen that
  wants the button in its own title row renders an empty slot and passes it
  up (see `copilotHome` in `tabs/Map3D.tsx`).
- **Connection status.** A dot with a text label ("Connected", "AI
  offline", "Backend offline"), not a bare coloured dot. The dot uses
  `--gf-good`, `--gf-warn` and `--gf-danger`.

## Accessibility

- Every interactive element is reachable by keyboard and shows a 2 px
  `--gf-focus` outline with 2 to 3 px offset.
- Colour is never the only signal: pair a tone with a word or icon.
- Check each restyled screen at 1440 by 900 and at 390 px wide.

## Checking a change

Any agent can do this with the tools it has:

1. Start the backend and frontend (`scripts/start.sh`, or the two commands
   in it) and open `http://localhost:5173/#<screen>`.
2. Take a screenshot before and after the change at 1440 by 900, and look at
   it. A passing typecheck and build do not show whether a screen looks
   right.
3. Run `npm run build` in `frontend/` (typecheck and build).
4. Show the owner the after screenshot. A screen is done when the owner has
   looked at it.

Tool screens show the owner's real data. Keep those screenshots on the
machine, outside the repository and OneDrive. Images for docs or the public
README come only from the Harbor example pages (`#start`, `#explore`,
`#harbor-search`).

Stop the servers when finished; nothing should keep running in the
background. On Windows, stopping the shell that started them can leave the
`node` (port 5173) or `python` (port 8000) process running: check the ports
and end those processes too.

## Moving screens to the new look

One screen per change. For each screen: replace its raw values with tokens,
apply the components above, fix the copy, check it as described, and update
this table in the same commit. Pull `main` before starting a screen and
push when it is done. Before starting a screen, mark it "in progress" with
the agent and date, then commit and push that line, so two agents never take
the same screen.

| Order | Screen | Route | State | Main problems seen 2026-12-07 |
|---|---|---|---|---|
| — | Start here (example) | `#start` | Done | Reference for the look |
| — | My workspace | `?workspace#start` | Done | — |
| — | Harbor example map | `#explore` | Done | — |
| — | Search records | `#records`, `#harbor-search` | Done | — |
| 1 | Scope | `#scope` | Built 2026-12-07; owner looked 2026-12-07 | Tree checkboxes float away from their folders; the list scrolls inside the page; no guide strip; full Windows paths |
| 2 | Code map, rebuilt as the 3D map | `#map` | Built 2026-12-08 as the 3D map (slice M1 of "The map as a working tool" in the plan); owner looked again 2026-12-09, M1 done. Slice M3 (click a point, link or result to see what connects it) built 2026-12-09, waiting for the owner's look; the old 2D map is removed after that look (its link left the map head on 2026-12-09; the route stays until then). Slice M4 (similar items in folders not chosen) built 2026-12-09: a line in the map's head and a section in the side panel, checked at 1440 by 900 and 390 wide; waiting for the owner's look. The map's head is one row (title and scope line, search, view buttons) so the canvas gets the height: a deliberate exception to a separate toolbar row. The old 2D map stays at `#map-2d` until M3 and is not restyled. Overlap lines built 2026-12-10 at the owner's request: amber lines join folders (or parts inside a folder) that share files, from the Overlaps findings less those marked known or dismissed; clicking a line or point says what is shared and links to Overlaps and gaps. Checked at 1440 by 900 and 390 wide; waiting for the owner's look. Built 2026-12-10 at the owner's request (beyond M8): a picked point lights its own lines and neighbours and fades the rest; what the code names outside the chosen folders is off the map until switched on; a "Repeated code" view groups files copied into the same projects as amber hubs joined to each project holding a copy, with "This is intended" (and Undo) per family. Checked at 1440 by 900 and 390 wide; waiting for the owner's look. Slice R1 built 2026-12-22: a coverage line under the scope name (folders mapped, copies checked and when) opens the reasons in the side panel, and a folder not compared for copies is a grey outline instead of a solid point. Checked at 1440 by 900 and 390 wide with made-up folders; waiting for the owner's look | Old look; about 15 controls in one row; does not name the scope it shows; shows only the inside of the chosen folders |
| 3 | AI button and connection status | all screens | Built 2026-12-09: button in the map's title row (top bar elsewhere), still draggable; status labelled. Waiting for the owner's look | Button covers content mid-screen; status is an unlabelled dot |
| 4 | Command Center | `#dashboard` | To do | Narrow, left-aligned; title-case labels; older colours |
| 5 | Findings and Working copies | `#findings` | To do | Tiny text; content in a small scrolling box; long paths repeated in next steps |
| 6 | Documents and Scan changes | `#documents`, `#changes` | To do | Blue-purple Search button; small form text |
| 7 | Decisions, Recommendations, Work queue | `#decisions`, `#recommendations`, `#work-queue` | To do | Full-height empty dark panels; small low-contrast text |
| 8 | Ask, Importance criteria, Settings | `#ask`, `#importance`, `#settings` | To do | Older colours; Settings in a narrow column |
| 9 | Browser tab icon | all | To do | No favicon (404) |
| 10 | Overlaps and gaps (new) | `#overlaps` | Built 2026-12-09 in the new look (plan slice M5), checked at 1440 by 900 and 390 wide; waiting for the owner's look. "Inside one project" added 2026-12-09 (slice M2), checked at 1440 by 900 and 390 wide | New screen, built in the new look from the start |
| 11 | Front door: home, main menu, one search, help | `#start`, header, `#search`, help | Built 2026-12-09 (Claude), checked at 1440 by 900 and 390 wide; waiting for the owner's look. Search results for documents now carry a text snippet (slice M2), checked at both widths. Help's text is rewritten; its older look is not restyled yet | New-user audit 2026-12-09: the home does not say what the tool is for; overlaps and stale copies are buried in a 13-item menu; four search boxes with different scopes; help describes screens that no longer exist |
| 12 | Clean-up (new): one list of waste, grouped by kind | `#waste` | Built 2026-12-09 (Claude, plan slice M6), checked at 1440 by 900 and 390 wide with the owner's scope and with an eight-project answer as test data; waiting for the owner's look. It takes Stale copies' place in the header (Stale copies moves under More) and the home's second card | New screen, built in the new look from the start |
| 13 | Suggestions: options with cost and benefit for each clean-up and overlap item | `#waste`, `#overlaps` | Built 2026-12-09 (Claude, plan slice M7), checked at 1440 by 900 and 390 wide on the owner's scope, including a real ask and a choice; waiting for the owner's look | New panel, built in the new look from the start |
| 14 | Progress (new): what is new and what is gone since the last check | `#progress`, home | Built 2026-12-09 (Claude, plan slice M8), checked at 1440 by 900 and 390 wide on the owner's data before any check is kept, and with a test answer for the changes; waiting for the owner's look. Under More, and a fourth card on the home | New screen, built in the new look from the start |

When all rows are done, remove the old colour rules from
`frontend/src/styles.css` and set `body` to the page tokens.
