# Changelog (design)

## 2026-12-16, design pass

### Pass B, robustness
- `app/main.py`: HTML exception handler (`ERROR_PAGES`) for browser requests; 401, `/webhooks` and non-HTML
  clients unchanged.
- `templates/error.html`: new.
- `templates/base.html`: skip link, `main#main`, font preloads, `fonts.css` linked directly, `theme-color`
  `#003a2a`, busy state for the Buy and resend buttons (reset on `pageshow` from the back/forward cache).
- `static/fonts/fonts.css`: "Alegreya Fallback" and "Hanken Grotesk Fallback" metric-matched faces.
- `static/style.css`: `@import` removed; fallbacks added to `--font-display` and `--font-body`; `.skip-link`,
  `.notice-actions`, `.btn[aria-busy]`.
- `templates/success.html`: deck named "Language: Product".
- `tests/test_shop.py`: `test_browsers_get_html_error_pages`.
- `docs/design-pass-2026-12-16/`: `metrics.py` (fallback metrics), `shoot.py` (screenshots and console),
  `shifts.py` (Slow 4G layout-shift harness).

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
