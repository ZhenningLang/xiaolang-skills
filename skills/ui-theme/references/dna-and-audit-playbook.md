# DNA Extraction, Surface Audit & Visual Verification Playbook

## 1. The 6-Layer Reference DNA Checklist

A theme transplant fails when it only copies background and accent hex codes. Before writing `DESIGN.md`, capture concrete measurements for all 6 layers from the live reference showcase:

| Layer | Exact Questions to Answer | Common Mistake When Skipped |
|---|---|---|
| **1. Surface & Framing** | Exact canvas, card, nested-card, and divider colors? Border width & opacity? Radius (`0px`, `4px`, `12px`)? Soft shadow, hard offset shadow, or `none`? What decorative motifs are explicitly *absent*? | Inventing noisy corner brackets or background square grids that the reference never used |
| **2. Atmosphere & Post-FX** | Does the reference use film grain, vignette, phosphor bloom, halftone texture, glass blur, or raw flat matte? If the reference uses WebGPU/Canvas post-FX, what portable SVG/CSS equivalent reproduces it cleanly across browsers? | Flat, lifeless charts when the reference's signature look actually came from additive bloom and subtle grain |
| **3. Typography & Casing** | Exact display, body, and mono families? Numeric `tabular-nums` enforced? Uppercase headings/chrome vs. untouched casing inside `<input>`, `<textarea>`, `<code>`, `<pre>`, `<td>`? | Mangling user-entered values or IDs with global `text-transform: uppercase`, or leaving jittering proportional digits in tables |
| **4. Chart Grammar** | Line vs. translucent Area? Static dots hidden (`dot={false}`) vs. hover-only `activeDot`? Bar top radius & peak highlighting? Horizontal-only gridlines vs. full grid? Axis spine/tick lines hidden? Compact Y-axis formatter? Pie/donut ring thickness, gap color, center HUD readout? | 26 of 27 interior charts staying on default Recharts styling: white static dots, clipped 10-digit Y-axis labels, bright blue bars, and glaring `#fff` pie outlines |
| **5. Telemetry Meters & Inline Bars** | Discrete segmented LED cells, thin hairlines, or flat bars? Semantic threshold coloring (for example `>=80%` nominal, `40–79%` warn, `<40%` critical) vs. explicit hue for non-threshold ratios (such as budget spent)? | Plain Tailwind `bg-emerald-500` / `bg-violet-500` rounded-full strips surviving inside tables and KPI cards |
| **6. Alarms, Status & Motion** | Which severity tiers flash vs. stay steady? Exact beat duration and ON/OFF colors? Does `prefers-reduced-motion: reduce` pause all flashing? | Static lifeless red text for critical incidents — or flashing warnings that drown out real emergencies |

### Preventing the "Timid Micro-Tweak" Trap (Visual Delta / Must-Demolish List)
When retrofitting an app that already looks reasonably clean (for example, an existing dark dashboard with its own brand teal, pill buttons, and rounded cards), merely nudging background hexes and fixing WCAG contrast ratios passes every automated check while leaving the user saying *"this looks no different from before"*. Before writing code, list at least 3 concrete **Must-Demolish Old Motifs** in `DESIGN.md`:
- **Primary CTA & accent inversion**: explicitly retire the old brand accent on buttons/active tabs if the reference uses monochrome inversion or a different accent grammar.
- **Corner & container geometry**: explicitly strip old `999px` / `rounded-full` pill buttons/chips and replace card-per-KPI wrapping with the reference's real framing (such as 1px hairline full-width grids or architectural sharp corners).
- **Structural hierarchy**: move panel headers, table bands, and chart chrome onto the reference's layout rhythm rather than repainting old boxes in place.

---

## 2. Portable Technical Patterns (Hard-Won Guardrails)

### SVG Phosphor Bloom Without Flat-Line Clipping
When applying an SVG `<filter>` to chart curves or narrow bars via CSS (`filter: url(#theme-trace-bloom)`):
- Never hide the host `<svg>` with `display: none` (Chromium and Safari disable filters inside `display: none`). Mount it with `position: fixed; width: 0; height: 0; overflow: hidden; pointer-events: none;`.
- **Avoid `filterUnits="objectBoundingBox"` on line charts**: a completely flat horizontal line (`y = 0` everywhere) has bounding-box height `0`, causing `objectBoundingBox` filters to clip the entire line out of existence! Use `filterUnits="userSpaceOnUse"` with generous fixed bounds (for example `x="-80" y="-80" width="3200" height="1600"`) so flat lines and tall bars never vanish.
- Apply trace bloom to `.recharts-area-curve` / `.recharts-line-curve` while leaving `.recharts-area-area` unfiltered so the glowing line crowns a crisp translucent fill.

### Recharts Global Hygiene
In addition to upgrading individual chart components, add a global CSS floor for `.recharts-wrapper` so no unmigrated chart looks broken:
- Strip default white outlines on pie/donut sectors (`.recharts-pie-sector path { stroke: var(--background); stroke-width: 2px; }`).
- Enforce theme-consistent dark/light tooltips (`.recharts-default-tooltip`), axis tick font/color (`.recharts-text`), and gridline policy.
- Format multi-digit Y-axis numbers compactly (`4.0B`, `380M`, `32.0k`, `1.0k`) and allocate sufficient Y-axis `width` (`44–56px`) with non-negative left margins so ticks never clip.

### Legacy Color Rescue & Stale Cache Traps
- **Dark theme on a legacy light codebase**: include targeted rescue overrides for legacy utility classes (`bg-white`, `bg-slate-50`, `bg-red-50`, `text-slate-900`, etc.) and `.prose` blocks so unvisited pages never render unreadable black-on-black text.
- **Dark strokes on dark surfaces**: grep specifically for near-black strokes (`#0f172a`, `#1e293b`, `#111827`, `#000000`) inside chart components — they become invisible on dark backgrounds.
- **Returning-user `localStorage` trap**: if you remove a theme switcher or change the default theme/language, returning users may still have an old mode cached in `localStorage`. Either lock default boot resolution (allowing explicit `?theme=...` query overrides) or apply a one-time versioned migration key so returning users get the new default without breaking future manual toggles.

### Structural Information Density (Beyond Pure Skinning)
During Stage 3 & Stage 4, inspect high-traffic screens for wasted vertical space that undermines the reference aesthetic:
- Watch for `<Card className="flex ...">` bugs where a base `Card` component already declares `flex-col`, accidentally stacking horizontal status strips into giant vertically-centered boxes.
- Merge sparse status banners (like a single running-job status card) into the top KPI grid row when desktop width permits so primary charts sit above the fold.

---

## 3. Side-by-Side Visual Verification Checklist (Stage 5)

### Setting Up a Local Mock Preview Entry (When Local Data or Auth Is Missing)
When an existing app cannot render populated dashboards locally (blocked by remote login or empty databases), prefer adding a permanent, zero-risk local preview entry before falling back to a standalone showcase route:
- **Hard production guard**: gate any local auth stub or mock data handler behind an explicit opt-in environment variable (such as `LOCAL_PREVIEW_MOCK=1`) AND refuse to activate in production mode. Never weaken real auth middleware or default configs.
- **Realistic edge-case fixtures**: seed the mock endpoints with multi-billion/multi-thousand numbers, 0% / 50% / 95% meters, multi-slice donuts, and at least one active critical alarm + warning + nominal state so real screens expose layout and typography bugs immediately.
- **One-command ergonomics**: expose a single documented command (for example in `Makefile` or `package.json`) so future UI changes can be previewed in seconds.

### Visual Comparison Checklist (Direct Inspection Required)
Never pass Stage 5 on a sub-agent's text summary alone — the orchestrating agent must open and visually inspect every captured PNG (`1440×900` desktop and `390×844` mobile, across both modes if `--polarity dual`). Place the **Before baseline** (for retrofits), **After preview**, and **Reference screenshot** side-by-side and check every item:

1. **5-Foot Squint / Generation-Gap Test**: Shrink Before and After to thumbnail size. Can you tell in one second that the product moved to a new design system — not just a slight hex tweak? If not, fail Gate 5 and execute the Must-Demolish list.
2. **First-glance atmosphere & geometry**: Does the page immediately read as the same visual family as the reference (corner radii, border hairlines, primary CTA polarity, zero leftover `999px` pills)?
3. **Interior charts & mobile overlap**: Are real data curves, bars, and donuts rendered with the reference's stroke/fill/bloom/reticle grammar, zero clipped Y-axis ticks, and zero vertical chart overlap or KPI wrapping at `390px`?
4. **Inline progress bars & chips**: Are all hand-rolled width-percentage bars and status chips aligned with the theme's meter and corner-radius rules?
5. **Alarms & states**: Do active critical alerts stand out immediately (with animation if the reference uses one) while warnings and nominal states stay calm and legible?
6. **Typography, locale & clean health**: Are headings, mono numerals, and localized copy clean with zero leaked i18n keys (`foo.barBaz`), zero mangled input/code casing, zero browser console errors, zero failed assets/fonts, and excluded routes completely untouched?
