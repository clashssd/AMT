# AutoMT — dev guide (how to add features & work with AutoMT)

> Keep AutoMT non-public: it lives in `auto-plugins/`, hidden from the public
> extension list. Do NOT market it in CHANGELOG / site / release notes.

## 1. Architecture in one paragraph

AutoMT = a **second Electron window** opened from the AMT titlebar button. The
core ships two pieces of mechanism; the content is all plugin:

- **Core (mechanism, no AutoMT knowledge):**
  - `electron/ipc.js` → `window:manage` IPC: `open | show | hide | close` by window id.
    `amtm` = the main AMT window (found via `!w._managedId`, never recreated).
    Any other id = a new frameless `BrowserWindow` loading `http://127.0.0.1:PORT/<url>`.
  - `electron/preload.js` → `window.api.windowManage(action, opts)`.
  - `electron/main.js` tags the main window `win._managedId = 'amtm'`.
  - `backend/main.py` → `GET /automt` (FileResponse `auto-plugins/automt-shell/index.html`,
    404 JSON if missing) + `app.mount('/automt-shell', StaticFiles(...))` (before the
    frontend catch-all) so the shell's `style.css`/`index.js` are served same-origin.
  - `backend/ai_engine/extensions.py` **dual-root**: `_scan_roots()` →
    `[(extensions,'extensions'), (auto-plugins,'auto-plugins')]`.
    - `list_for_api()` **filters OUT** `root=='auto-plugins'` → public list hides AutoMT.
    - `collect_contributes()` includes **both** roots → the AutoMT button is buildable
      from the hidden plugin's `contributes`.
    - `remove_extension()` on an auto-plugin → `{ok:false, code:'protected'}`.
- **Plugin (content):** `auto-plugins/automt-shell/` — `manifest.json` +
  `index.html` + `index.js` + `style.css`.

The AMT-side button is rendered by `frontend/js/core/init.js` `mountAutoMT()`:
fetch `/api/extensions/contributes`, find command `id==='automt.open'`, show
`#winBtnAutoMT` (in `#winTitlebar` `#winTbCenter`), click →
`window.api.windowManage('open', {id:'automt', url:'/automt'})`. Auto-hides when
the command is absent (plugin not installed / backend down).

## 2. The window-manager contract (what a window id can do)

```js
// from any renderer, via preload:
await window.api.windowManage('open',  {id:'automt', url:'/automt'}); // open (reuses if alive)
await window.api.windowManage('show',  {id:'amtm'});                  // focus AMT (AutoMT stays open)
await window.api.windowManage('hide',  {id:'automt'});
await window.api.windowManage('close', {id:'automt'});                // close AutoMT, AMT stays
```

- `open` reuses the existing managed window if it's still alive (no duplicate).
- `amtm` is the main window id; `close {id:'amtm'}` closes the whole app.
- Both windows can be open simultaneously; they close independently.

## 3. AutoMT shell files (what to edit to add a section)

- `auto-plugins/automt-shell/manifest.json`
  - `capabilities: ["ui","windows","events"]`
  - `contributes.commands[]` → entries surface as the titlebar button(s).
  - `contributes.views[]` / `configuration[]` → declarative UI the frontend can read.
  - `activation: ["startup"]` (always active once installed).
- `auto-plugins/automt-shell/index.js`
  - `SECTIONS[]` = the bento cards (id, title, empty, and for non-empty: the
    window id + url to `open`). Add a new section by appending to `SECTIONS`
    and it renders as a Double-Bezel bento card.
  - Titlebar: AMT button → `windowManage('show',{id:'amtm'})`; close →
    `windowManage('close',{id:'automt'})`.
- `auto-plugins/automt-shell/style.css` — Ethereal Glass theme (matches AMT's
  theme vars). Keep GPU-safe (transform/opacity only) + `prefers-reduced-motion`.
- `auto-plugins/automt-shell/index.html` — standalone shell; loads
  `/frontend/css/*` (AMT theme) + `/automt-shell/style.css` + `/automt-shell/index.js`.

## 4. Add a real AutoMT section (end-to-end)

1. **Backend route + data** (`backend/main.py`): add `GET /automt/<section>`
   that returns the section's HTML/JSON (or a dedicated static file under
   `auto-plugins/automt-shell/`). Mount it before the frontend catch-all.
2. **Declare it** in `auto-plugins/automt-shell/index.js` `SECTIONS[]`
   (set `empty:false`, add `id` + `url`). It becomes a clickable bento card.
3. **Optional declarative UI**: add a `contributes.views[]` entry so the AMT
   frontend can render the section panel from data (`collect_contributes()`).
4. **Rebuild** (section content is bundled): `node scripts/build.js all`
   (PyInstaller ships `auto-plugins/` → `_internal/auto-plugins/`; electron-builder
   packages it into `resources/`).
5. **Verify**: launch `release/win-unpacked/AMT Chat.exe`; the AMT titlebar shows
   the AutoMT button; clicking it opens the AutoMT window; the new card is there.

> Note: `sync-frontend` copies `frontend/` → `dist/amt-backend/_internal/frontend`;
> PyInstaller's spec ships `auto-plugins/` → `_internal/auto-plugins/`. A new
> section that adds files under `auto-plugins/` needs the build step, not just
> `sync-frontend`.

## 5. Add a NEW auto-plugin (a whole new paid/hidden feature)

1. `mkdir auto-plugins/<name>`; add `manifest.json`
   (`kind`, `capabilities`, `provides`, `permissions`, `activation`,
   optional `contributes`), `index.js` (and `index.html`/`style.css` for UI).
   - For backend logic: add `backend.py` with `init(ctx)` (+ optional
     `on_request`/`on_shutdown`); set `"backend": true`. `ctx` hands are scoped
     by `capabilities` (9 P0 hands + P1 `ui.windows`).
   - P1 sandbox: add `permissions.sandbox.imports` to restrict what the backend
     may `import` (default allow-list = SAFE modules only).
2. Do **NOT** put it in `extensions/` (that's the public catalog).
3. It auto-activates on `startup` (or your `activation` events), is hidden from
   the public list, and its `contributes` flow into `/api/extensions/contributes`.
4. Rebuild `node scripts/build.js all`.

## 6. How a user verifies AutoMT is present (without marketing it)

- Open the app → the AMT titlebar shows an **AutoMT** button (center).
- Click it → a separate AutoMT window opens (AMT stays open).
- In AutoMT: the **AMT** button refocuses AMT; **Close** closes only AutoMT.
- Sections render as bento cards (empty-state placeholders until content added).

## 7. Verify the whole platform (CI-green checks)

```
# repo: C:\Users\berds\Desktop\AMT\worktrees\dev
python -m pytest tests/          # 796 passed, 2 skipped
node tests/run_js_tests.js       # 21 node groups, EXIT 0
node scripts/build.js all        # setup.exe + release.zip in release/
```

- `tests/test_automt_shell.js` (13 source-checks) covers the shell manifest,
  `windowManage` calls, the `/automt` route + `/automt-shell` mount, the
  auto-plugins root filter, and the `window:manage` IPC + `init.js mountAutoMT`.
- `tests/test_p1_integration.js` covers activation/sandbox/contributes.

## 8. Gotchas

- **AutoMT ships by default** (auto-plugins/ is in the repo + bundled). It is only
  *hidden from the public extension list*, not hidden from end users — anyone who
  installs 1.4.0 sees the button. To truly not ship it, remove `auto-plugins/`
  from the spec's `datas` + delete the dir (a build change, not yet done).
- Keep AutoMT out of CHANGELOG / site / release notes (non-public requirement).
- `amtm` is never recreated by `window:manage` (main window is owned by the app).
- The AutoMT window is frameless; close/AMT buttons live in the shell's own
  `.automt-titlebar`, not the native frame.
