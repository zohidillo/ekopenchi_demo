# Ekopen ERP
## CSS build (Tailwind CSS v4 + DaisyUI v5, no Node)

The UI CSS is built locally with the Tailwind standalone CLI and the DaisyUI standalone plugin;
the client machine never builds anything.

- Source: `frontend/app.css` (theme `ekopen`, colours, `@source` paths).
- Build: `scripts/build_css.sh` (downloads the pinned `tailwindcss` binary to `tools/bin/` and
  `daisyui.mjs` / `daisyui-theme.mjs` to `frontend/vendor/` once; both folders are git-ignored),
  then writes the minified `static/css/app.css`.
- While editing templates: `scripts/build_css.sh --watch`.
- **Always run the build and commit `static/css/app.css` after changing a template or `frontend/app.css`**:
  Tailwind only emits the classes it finds in `templates/` and `static/js/`, so a class used in a new
  template is missing until the CSS is rebuilt. The test `test_built_css_present_and_small` checks that the
  file exists and stays under 150 KB.
- Third-party browser files live in `static/vendor/<lib>/<version>/` with their LICENSE (jQuery, Chart.js,
  bootstrap-icons). No CDN, no Google Fonts: the UI works with the internet off
  (`test_no_external_urls_in_ui`).

Dev-only tools (Playwright for `tools/ui_check.py`) are in `requirements-dev.txt`, not in `requirements.txt`.

## Documentation

All project documents (Uzbek) are in [`docs/`](docs/):

- [`docs/CLIENT_SETUP.md`](docs/CLIENT_SETUP.md) - steps on the client machine (migrations, Docker update)
- [`docs/OZGARISHLAR.md`](docs/OZGARISHLAR.md) - change log by branch
- [`docs/VIEW_AUDIT.md`](docs/VIEW_AUDIT.md) - audit of every web view
- [`docs/UX_HISOBOT.md`](docs/UX_HISOBOT.md) - UX redesign report (Tailwind + DaisyUI, offline)
- [`docs/BACKEND_UX_TAKLIFLAR.md`](docs/BACKEND_UX_TAKLIFLAR.md) - backend changes that would improve UX further

## Portfolio demo

The isolated ERP demo has a separate Compose project and synthetic fixtures. See the [demo setup](docs/portfolio/DEMO_SETUP.md) and [portfolio verification](docs/portfolio/TEST_REPORT.md).
