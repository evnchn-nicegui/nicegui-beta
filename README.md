# NiceGUI beta streams

Ten ideas for [NiceGUI](https://github.com/zauberzeug/nicegui) which used to be stuck for lack of time. Each one now works on NiceGUI 4.2, on its own branch, and starts with one command.

> [!WARNING]
> **This is a draft, written mostly by AI agents and meant mainly as material for AI agents.**
> No human has reviewed the code line by line. Treat each branch as a working sketch to learn from, take apart or rewrite, not as something to merge as it is.
>
> It is an unofficial experiment by [evnchn](https://github.com/evnchn), not a NiceGUI release, and nothing here is promised for NiceGUI. APIs can change or disappear. Please do not use it in production.

|       | Stream                                                                              | Hand-written lines             | Test lines                     |
| ----- | ----------------------------------------------------------------------------------- | ------------------------------ | ------------------------------ |
| ⭐ 1  | [A modern look with one switch](#1-a-modern-look-with-one-switch)                   | 890                            | 81                             |
| ⭐ 2  | [Dashboards your users can rearrange](#2-dashboards-your-users-can-rearrange)       | 480                            | 394                            |
| ⭐ 3  | [Derived values which update themselves](#3-derived-values-which-update-themselves) | 420                            | 456                            |
| ⭐ 4  | [Typing together in one editor](#4-typing-together-in-one-editor)                   | 379                            | 218                            |
| ⭐ 5  | [500 bytes instead of 1 MB](#5-500-bytes-instead-of-1-mb)                           | 87                             | 171                            |
| ⭐ 6  | [Close the lid, keep your text](#6-close-the-lid-keep-your-text)                    | 47                             | 99                             |
| ⭐ 7  | [A strict Content Security Policy](#7-a-strict-content-security-policy)             | 78                             | 86                             |
| ⭐ 8  | [One event, many processes](#8-one-event-many-processes)                            | 12 in core, 144 in the package | 28 in core, 257 in the package |
| ⭐ 9  | [Content before JavaScript](#9-content-before-javascript)                           | 486                            | 210                            |
| ⭐ 10 | [CAD parts you can click](#10-cad-parts-you-can-click)                              | 289                            | 132                            |

To run a demo you only need [uv](https://docs.astral.sh/uv/). The first start takes a while because it fetches the branch.

## 1. A modern look with one switch

Left is NiceGUI 4.2, right is the same app with `look="modern"`. Light and dark mode, no component code touched.

![A modern look with one switch](media/look.png)

```python
ui.run(look='modern')
```

```bash
uv run https://raw.githubusercontent.com/evnchn-nicegui/nicegui-beta/showcase/demos/look.py  # add --classic to compare
```

- **Code:** [`stream/look`](https://github.com/evnchn-nicegui/nicegui-beta/compare/main...stream/look)
- **Background:** [discussion 2534](https://github.com/zauberzeug/nicegui/discussions/2534), [discussion 5608](https://github.com/zauberzeug/nicegui/discussions/5608)
- **Catch:** It relies on Quasar's class names, so a major Quasar update needs a visual check. AG Grid, ECharts and CodeMirror are not restyled.
- **Open question:** Is a second look something you want to maintain in core?

## 2. Dashboards your users can rearrange

Drag tiles, resize them, and save the layout from Python. Based on GridStack.

![Dashboards your users can rearrange](media/dashboard.gif)

```python
with ui.dashboard(on_change=save) as dashboard:
    with ui.dashboard_item(x=0, y=0, w=8, h=4), ui.card():
        ui.echart(...)
```

```bash
uv run https://raw.githubusercontent.com/evnchn-nicegui/nicegui-beta/showcase/demos/dashboard.py
```

- **Code:** [`stream/dashboard`](https://github.com/evnchn-nicegui/nicegui-beta/compare/main...stream/dashboard)
- **Background:** [discussion 5596](https://github.com/zauberzeug/nicegui/discussions/5596)
- **Catch:** Adds GridStack as a bundled library.
- **Open question:** Is this core, or a package like `nicegui-highcharts`?

## 3. Derived values which update themselves

Compute a value from any number of bindable properties. Effects can be async, restart on change and end with their page.

![Derived values which update themselves](media/reactive.gif)

```python
is_ready = binding.computed(lambda: bool(name.value) and agree.value)
ui.button('Submit').bind_enabled_from(is_ready, 'value')
```

```bash
uv run https://raw.githubusercontent.com/evnchn-nicegui/nicegui-beta/showcase/demos/reactive.py
```

- **Code:** [`stream/reactive`](https://github.com/evnchn-nicegui/nicegui-beta/compare/main...stream/reactive)
- **Background:** [PR 6142](https://github.com/zauberzeug/nicegui/pull/6142)
- **Catch:** Only bindable properties are tracked, not dictionaries, `app.storage` or in-place list changes. Once an effect or computed value exists, writing an unbound property takes about 2.5 µs instead of 0.3 µs.
- **Open question:** Update after every write, as here, or once per event handler?

## 4. Typing together in one editor

Edits are merged, cursors show who is where, and Python always has the text. Python can write into it as well, without disturbing anybody.

![Typing together in one editor](media/coediting.gif)

```python
notes = SharedText('# Release party')

@ui.page('/')
def page():
    ui.codemirror(language='Markdown').share(notes, name='Ada')
    ui.markdown().bind_content_from(notes, 'value')
```

```bash
uv run https://raw.githubusercontent.com/evnchn-nicegui/nicegui-beta/showcase/demos/coediting.py
```

- **Code:** [`stream/coediting`](https://github.com/evnchn-nicegui/nicegui-beta/compare/main...stream/coediting)
- **Background:** [PR 6151](https://github.com/zauberzeug/nicegui/pull/6151)
- **Catch:** `ui.codemirror` only, one process, no persistence yet. A person with edit access can send a malformed update which blocks the server for up to 5 s.
- **Open question:** A `SharedText` object, as here, or the string ids from the earlier draft?

## 5. 500 bytes instead of 1 MB

Toggling `loading` or selecting a row in a table with 10,000 rows no longer sends all rows again. No API change.

![500 bytes instead of 1 MB](media/diffs.gif)

```python
table.props('loading')  # 435 bytes instead of 929 kB
```

```bash
uv run https://raw.githubusercontent.com/evnchn-nicegui/nicegui-beta/showcase/demos/diffs.py
```

- **Code:** [`stream/diffs`](https://github.com/evnchn-nicegui/nicegui-beta/compare/main...stream/diffs)
- **Background:** [PR 5728](https://github.com/zauberzeug/nicegui/pull/5728), [PR 6611](https://github.com/zauberzeug/nicegui/pull/6611)
- **Catch:** It works per prop, so editing one row still sends all rows. Tables with custom slots do not benefit. Building a page with 3,000 elements takes 3.8 ms instead of 2.2 ms.
- **Open question:** Should this follow once PR 6611 has landed? A trial merge has two small conflicts.

## 6. Close the lid, keep your text

With a long `reconnect_timeout`, a page survives sleep and dead networks, while closed tabs still leave the server within about 5 s.

![Close the lid, keep your text](media/sleep.gif)

```python
ui.run(reconnect_timeout=300)
```

```bash
uv run https://raw.githubusercontent.com/evnchn-nicegui/nicegui-beta/showcase/demos/sleep.py
```

- **Code:** [`stream/sleep`](https://github.com/evnchn-nicegui/nicegui-beta/compare/main...stream/sleep)
- **Background:** [discussion 2410](https://github.com/zauberzeug/nicegui/discussions/2410)
- **Catch:** The default stays at 3 s, so apps have to opt in. Sleep was simulated by stopping the browser, not yet tested with a real laptop lid or phone.
- **Open question:** Would you raise the default?

## 7. A strict Content Security Policy

Even if untrusted HTML slips through, the browser refuses to run the script hidden in it. No `unsafe-eval`, no `unsafe-inline`.

![A strict Content Security Policy](media/csp.png)

```python
app.config.strict_csp = True
```

```bash
uv run https://raw.githubusercontent.com/evnchn-nicegui/nicegui-beta/showcase/demos/csp.py  # add --off to compare
```

- **Code:** [`stream/csp`](https://github.com/evnchn-nicegui/nicegui-beta/compare/main...stream/csp)
- **Background:** [discussion 4864](https://github.com/zauberzeug/nicegui/discussions/4864)
- **Catch:** Inline handlers like `onclick="..."` in your own HTML are blocked too. Styles, images and connections are not restricted.
- **Open question:** Is `app.config` the right place for the switch?

## 8. One event, many processes

Draw on one server and the line appears on the other one. Core only gains `Event.emit_locally`; the rest is the small separate package [`nicegui-distributed`](nicegui-distributed).

![One event, many processes](media/multiworker.gif)

```python
chat = DistributedEvent[str]('chat')
chat.subscribe(ui.notify)  # in every process
```

```bash
docker run -d --rm -p 127.0.0.1:6379:6379 redis:alpine
uv run https://raw.githubusercontent.com/evnchn-nicegui/nicegui-beta/showcase/demos/multiworker.py 8091 &
uv run https://raw.githubusercontent.com/evnchn-nicegui/nicegui-beta/showcase/demos/multiworker.py 8092
```

- **Code:** [`stream/multiworker`](https://github.com/evnchn-nicegui/nicegui-beta/compare/main...stream/multiworker)
- **Background:** [discussion 1539](https://github.com/zauberzeug/nicegui/discussions/1539)
- **Catch:** Needs Redis and sticky sessions. It does not make `uvicorn --workers 4` work on a single port.
- **Open question:** Is Redis the right first transport?

## 9. Content before JavaScript

On a throttled Slow 4G connection the page is visible after 1.7 s instead of 4.1 s, and crawlers get text instead of an empty page.

![Content before JavaScript](media/ssr.gif)

```python
@ui.page('/', ssr=True)
```

```bash
uv run https://raw.githubusercontent.com/evnchn-nicegui/nicegui-beta/showcase/demos/ssr.py
```

- **Code:** [`stream/ssr`](https://github.com/evnchn-nicegui/nicegui-beta/compare/main...stream/ssr)
- **Background:** [PR 4557](https://github.com/zauberzeug/nicegui/pull/4557)
- **Catch:** The page becomes clickable about 1 s **later** on that connection. Rendering needs a V8 engine (optional dependency) and blocks the event loop: 3 ms for this page, 85 to 275 ms for 1,000 rows with a label and a button.
- **Open question:** Is a faster first paint worth a later first click?

## 10. CAD parts you can click

Show vertices and triangles, a trimesh object or a CadQuery assembly, and find out which face was clicked. **This is the work of [as-bw](https://github.com/as-bw)**, brought to NiceGUI 4.2 here.

![CAD parts you can click](media/mesh.gif)

```python
block = scene.facetmesh(part.vertices, part.faces, faces)
block.facet_meshes[3].material('orange')
```

```bash
uv run https://raw.githubusercontent.com/evnchn-nicegui/nicegui-beta/showcase/demos/mesh.py
```

- **Code:** [`stream/mesh`](https://github.com/evnchn-nicegui/nicegui-beta/compare/main...stream/mesh)
- **Background:** [PR 4810](https://github.com/zauberzeug/nicegui/pull/4810)
- **Catch:** Made for parts with up to some hundred faces. Deleting thousands of faces is slow. Upstream it waits for other changes to `ui.scene`.
- **Open question:** Mesh first and CadQuery second, as you suggested in the PR?

## How much of this can you trust?

- Every branch is one commit on top of the same NiceGUI commit (`8ba56afb7`, 24 December 2026). Only the CAD branch has two, to keep the author of the original.
- The complete NiceGUI test suite passed on every branch, 1646 to 1687 tests each, on macOS with Chrome. Linux, Windows, Firefox and Safari were tested only here and there.
- The code was written and reviewed mostly by AI agents, and measured in real browsers. No human has reviewed it line by line yet.
- With the strict Content Security Policy forced on for the complete suite, 3 of 1651 tests fail. All three run a hidden script on purpose, which is what the policy blocks.

## Refactoring without fear

A big refactoring is hard to review, so [`stream/split-nicegui-js`](https://github.com/evnchn-nicegui/nicegui-beta/compare/main...stream/split-nicegui-js) comes with a proof. It splits `nicegui.js` into nine modules and bundles them into one file again. The script `same_script.mjs` then compares the syntax trees of the old and the new file. It allows a different order only where the browser cannot notice: for functions, and for plain values which are declared before any code runs.

```console
$ git show main:nicegui/static/nicegui.js > old.js
$ node same_script.mjs old.js nicegui/static/nicegui.js
Same program: 28 functions and values, 5 statements in order.
```

It rejected all nine faults we planted, such as `==` changed to `===` or a missing `await`, and it caught a real mistake during the split. It cannot help when code is meant to change; that takes tests.

## Rules of this repository

- `main` is a plain copy of NiceGUI. `showcase` holds this page. Everything else is a `stream/*` branch.
- A stream gets in when it runs, has tests and has a demo. It leaves when it is merged into NiceGUI or given up.
- Experiments which are not ready for this page stay in [evnchn/nicegui](https://github.com/evnchn/nicegui).
