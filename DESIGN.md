---
name: Cloud SQL Playground
description: A bilingual SQL task workspace with dark navigation and light working surfaces.
colors:
  primary: "#245bcc"
  primary-hover: "#1849b1"
  primary-active: "#143a92"
  workspace: "#f4f6fa"
  surface: "#ffffff"
  navigation: "#101e34"
  navigation-hover: "#1c2f4c"
  navigation-muted: "#b4c5df"
  text: "#19283d"
  muted: "#596b83"
  border: "#dce3ed"
  input-border: "#77869b"
  input-border-hover: "#596b83"
  secondary-hover: "#eef3fa"
  mode-background: "#eaf1fc"
  mode-text: "#34557b"
  success: "#11754d"
  success-background: "#e9f6ee"
  danger: "#b42332"
  danger-background: "#fff0f2"
  warning-background: "#fff3db"
  warning-text: "#72521a"
typography:
  display:
    fontFamily: "Inter, Noto Sans Thai, sans-serif"
    fontSize: "42px"
    fontWeight: 600
    lineHeight: 1.45
    letterSpacing: "-.025em"
  headline:
    fontFamily: "Inter, Noto Sans Thai, sans-serif"
    fontSize: "25px"
    fontWeight: 650
    lineHeight: 1.35
    letterSpacing: "-.025em"
  title:
    fontFamily: "Inter, Noto Sans Thai, sans-serif"
    fontSize: "15px"
    fontWeight: 600
    lineHeight: 1.65
  body:
    fontFamily: "Inter, Noto Sans Thai, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.65
  label:
    fontFamily: "Inter, Noto Sans Thai, sans-serif"
    fontSize: "12px"
    fontWeight: 500
    lineHeight: 1.65
  metadata:
    fontFamily: "Inter, Noto Sans Thai, sans-serif"
    fontSize: "11px"
    fontWeight: 400
    lineHeight: 1.65
  code:
    fontFamily: "ui-monospace, monospace"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.9
rounded:
  key: "4px"
  badge: "5px"
  control: "7px"
  message: "8px"
  brand: "10px"
  panel: "12px"
spacing:
  xs: "4px"
  sm: "8px"
  control: "12px"
  md: "16px"
  stack: "18px"
  lg: "24px"
  workspace: "28px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    padding: "8px 15px"
  button-primary-hover:
    backgroundColor: "{colors.primary-hover}"
  button-primary-active:
    backgroundColor: "{colors.primary-active}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    padding: "8px 15px"
  button-danger:
    backgroundColor: "transparent"
    textColor: "{colors.danger}"
    rounded: "{rounded.control}"
    padding: "8px 15px"
  button-link:
    backgroundColor: "transparent"
    textColor: "{colors.primary}"
    padding: "2px 0"
  input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    padding: "10px 12px"
    width: "100%"
  panel:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.panel}"
  navigation-active:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    padding: "11px 13px"
  status-success:
    backgroundColor: "{colors.success-background}"
    textColor: "{colors.success}"
    rounded: "{rounded.badge}"
    padding: "3px 8px"
  mode-banner:
    backgroundColor: "{colors.mode-background}"
    textColor: "{colors.mode-text}"
    padding: "8px 28px"
---

# Design System: Cloud SQL Playground

## Overview

**Creative North Star: "The SQL Task Workspace"**

The primary priority is an easy-to-use SQL workspace with clear results. Dark global navigation anchors the application; light, bordered surfaces keep editing, results and relationships legible. The density supports repeated SQL practice through visible task labels and a distinct working area.

The layout follows a dashboard pattern, implemented directly in the existing React application. It is a working implementation choice, not a permanent preference.

**Key Characteristics:**

- Dark global navigation paired with a light SQL workspace.
- Locally served Latin and Thai UI typography with monospace for technical values.
- Bordered, gently rounded panels with flat depth and restrained blue action emphasis.
- Explicit mode notices and keyboard-operable task tabs.

## Colors

Cool neutral surfaces pair with a darker blue accent that preserves readable white button text. Frontmatter values are normative; sidecar tonal ramps are illustrative extensions, not additional implementation tokens.

### Primary

**Task Blue** marks Run, login, selected routes, active task tabs and relationship edges. Hover and active shades distinguish interaction states.

### Neutral

**Workspace Mist** is the page ground; **Working White** carries editor, results and login surfaces. **Navigation Navy** anchors the rail and login introduction. **Ink**, **Slate** and **Rail Slate** separate headings, supporting labels and supporting text on dark surfaces. **Panel Line** and **Input Line** separate panels and field boundaries.

### Semantic Feedback

**Success Green** marks completed operations and history status, with a pale green fill. **Danger Red** marks errors and destructive controls, with pale red feedback. **Warning Amber** distinguishes live-mode notices and idle warnings. **Mode Blue** carries the explicit mock-mode notice and small tab counts.

**The Task Accent Rule.** Use blue for actionable or selected task state; give success, danger and warnings their existing semantic treatments.

## Typography

**Display and Body Font:** Inter, Noto Sans Thai, sans-serif, served locally through Fontsource. Inter weights 400–700 and Thai weights 400–600 are imported. The headline's requested 650 weight is retained from the stylesheet; it is not evidence of an independently loaded 650 face.

**Label/Mono Font:** ui-monospace, monospace for the static SQL preview, identifiers, account names, countdowns, result timings and keyboard hints. Monaco retains its own editor rendering.

### Hierarchy

- **Display:** login introduction; decreases to 35, 29 and 28 px across responsive breakpoints.
- **Headline:** workspace and login form headings; the mobile workspace heading decreases to 23 px.
- **Title:** section headings, with 12 px variants in dense sidebar/results regions.
- **Body:** base UI text; login introduction prose uses a 1.9 line-height and a 40ch measure.
- **Label:** task labels, controls and tabs. Button labels use weight 600.
- **Metadata:** modes, schema identifiers and status details; small technical sublabels can reach 10 px.
- **Code:** the static login preview. Other technical roles use smaller local monospace sizes.

**The Two Scripts Rule.** Keep Latin and Thai in the shared UI stack; preserve monospace and tabular numerals for technical values.

## Layout

Desktop uses a sticky 216 px global rail, a 64 px topbar and a mode banner. The editor grid adds a 208 px dataset/session sidebar, 24 px gap and 28 px outer padding. The working column uses `minmax(0, 1fr)` and an 18 px vertical stack. Other pages have a centered 1200 px maximum width.

At 1100 px, the rail narrows to 180 px, the dataset sidebar to 185 px, and editor padding/gap to 22/18 px. At 800 px, navigation becomes a wrapping horizontal bar and the topbar becomes 45 px high. At 600 px, the editor stacks with 18 px padding and dataset controls span the sidebar grid. Toolbar actions wrap. Tables scroll locally; the relationship graphic retains a 540 px minimum width inside its scrolling panel.

Login pairs an introduction with a form capped at 370 px. Below 600 px it stacks, hiding the static SQL preview and story footer to prioritize the form.

## Elevation & Depth

The interface uses no box shadows. Depth comes from dark/light regions, thin borders, header fills and interaction states. Keyboard focus uses an outline. The sidecar carries exact focus and transition values because frontmatter cannot represent them.

**The Flat Workspace Rule.** Separate working regions with borders and tonal fills; preserve the current flat panel treatment.

## Shapes

Controls and navigation use the control radius; larger query, data and preview panels use the panel radius. Messages and shared-link containers use the message radius; badges/account labels use the badge radius. Keyboard hints and tab counts use the key radius. Data tabs have square edges and a narrow active underline. Empty-state containers use a dashed boundary.

## Components

### Buttons

Primary buttons use blue surfaces, white semibold text and compact padding. Query toolbar padding is 7/12 px, sidebar action padding is 7/9 px, and full-width login submit padding is 11 px. Secondary controls use white surfaces and panel-line borders. Destructive controls use red text and a pale red border; link actions underline on hover.

Hover, active shades, disabled opacity (0.5) and keyboard outlines distinguish states. Background and border-color transitions last 0.16 seconds; reduced-motion preference removes transitions.

### Cards / Containers

Query/data panels are white, thin-bordered, panel-rounded and clipped. Headers/toolbars use 12/16 px padding. The data panel has a 240 px minimum height. The login form is an unboxed column within its white region.

### Inputs / Fields

White inputs/selects use `--input-border` (#77869b) and the control radius. Hover uses `--input-border-hover` (#596b83). Focus changes the border to `--accent` and uses a solid, opaque 3 px `--focus` outline with a 3 px offset; on light surfaces, `--focus` resolves to Task Blue (#245bcc). Keep the stronger field boundary from the stylesheet rather than restoring the former pale border. Login input padding is 11/12 px. Labels stay visible; semantic roles and text identify errors and operation feedback.

### Navigation

Inline SVG icons accompany text links. Inactive links use Rail Slate; hover lightens the navy surface and text. Active links use Task Blue with white text. Mobile navigation moves into the wrapping horizontal rail; logout retains a dark secondary surface.

### Task Tabs and Data Views

Results and ER diagram share one panel. Selected tabs use blue text, a 2 px underline and `aria-selected`. Arrow keys, Home and End switch selection with roving focus. Import/reset opens relationships; a successful query opens results. Results use sticky headers, row separators, hover fill and local overflow scrolling.

### Status Badges and Mode Notice

Compact badges use 10 px semibold text and semantic fills. The visible mode notice explains whether SQL/expiry use fixtures or real API operations. Text carries meaning alongside color. Countdown zero waits for backend confirmation and does not initiate client-side deletion.

## Do's and Don'ts

### Do:

- **Do** keep the dark global navigation and light working surfaces distinct.
- **Do** use locally served Inter and Noto Sans Thai, with monospace for technical values.
- **Do** retain visible focus, semantic feedback and keyboard-operable task tabs.
- **Do** keep mode notices explicit and data overflow inside its own panel.

### Don't:

- **Don't** replace task labels or mode text with color-only meaning.
- **Don't** add floating shadows to the current flat workspace panels.
- **Don't** treat fixture captures as proof of live AWS deployment or backend security.

Evidence: `frontend/src/styles.css`, `frontend/src/main.jsx`, `frontend/src/pages/Login.jsx`, `frontend/src/pages/Editor.jsx` and `frontend/src/components/ModeBanner.jsx`. Reviewed fixture captures: `frontend/docs/screenshots/login-desktop.png`, `frontend/docs/screenshots/editor-desktop.png`, `frontend/docs/screenshots/schema-desktop.png`, `frontend/docs/screenshots/editor-mobile.png`. Captures and browser checks block remote requests; they do not prove API Gateway/RDS security, deployed CORS, natural idle cleanup or Excel file opening. The SQL operating priority and code-first build path are confirmed; the Dashboard adaptation remains the implementation's working style choice. Finish review reported no material UI issue; this records the inspected build without asserting an approved concept workflow.
