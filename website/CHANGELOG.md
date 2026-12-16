# Changelog (design)

## 2026-12-16, design pass

### Pass A, structure
- `static/style.css`: `.point h2` replaces the dead `.point h3` rule; `.points` top padding `--space-2xl`;
  header hairline drawn at content width; `.reveal-slot` stacks the hint/cue and the answer; mini-card answer
  uses `visibility` in a reserved slot instead of `display: none`; 44px phone nav links; `text-wrap: pretty` on
  `.plain` and `.tags` items; 2px padding under `.blank`.
- `templates/_sample_card.html`: answer and hint wrapped in `.reveal-slot`.
- `templates/product.html`: mini-card answer and a "Show the answer" cue wrapped in `.reveal-slot`.
- `templates/success.html`: heading moved into the felt `page-head` band.
- `templates/index.html`: "Preview" button reads "Preview deck".
- `docs/design-pass-2026-12-16/AUDIT.md`: the combined audit.
- `screenshots/before/`: baseline at 390 and 1440 for 12 pages, console log and layout-shift report.
