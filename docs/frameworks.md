# Run the same workflow across web frameworks

The samples render separate draft editors using real framework code. Each editor exposes a field named **Draft title** and a button named **Save draft**. The same Python script discovers those controls, fills the title, and verifies that **Draft saved** appears.

## Set up the sample sites

Install Python 3.11 or newer, uv, and Node.js 22. From the repository root, install the Python package and Chromium, then start the bundled sample sites.

```shell
uv sync
uv run playwright install chromium
npm --prefix examples/frameworks ci
npm --prefix examples/frameworks run dev -- --port 5173 --strictPort
```

Open [the sample index](http://127.0.0.1:5173/) in a browser to try the pages manually. In another terminal from the repository root, run the automation.

```shell
uv run python examples/framework_sample.py
```

```text
plain: verified
react: verified
vue: verified
svelte: verified
htmx: verified
web-components: verified
```

To watch the React case, run the sample in a visible Chromium window.

```shell
uv run python examples/framework_sample.py --framework react --headed
```

## What each sample exercises

| Sample | Browser behavior | What Python UIA uses |
| --- | --- | --- |
| [Plain HTML](../examples/frameworks/src/plain.js) | A native form updates a status element after submit. | The associated label and native button role. |
| [React](../examples/frameworks/src/react.jsx) | Editing the title replaces the keyed Save button with a fresh DOM node. | The button's unique test ID and unchanged role and name let the previous UIA ID resolve to the replacement. |
| [Vue](../examples/frameworks/src/vue.js) | Vue binds the title and inserts confirmation after a reactive update. | The input's label, native submit behavior, and the visible confirmation. |
| [Svelte](../examples/frameworks/src/Editor.svelte) | Svelte binds the field and conditionally renders a confirmation. | The same control lookup and postcondition work after the component updates. |
| [HTMX](../examples/frameworks/src/htmx.js) | A local request returns an HTML fragment that HTMX inserts into the page. | Verification waits for the swapped content to become visible. |
| [Web Components](../examples/frameworks/src/web-components.js) | A custom element renders the form inside an open shadow root. | The scanner discovers the inner controls and verification can see their confirmation. |

## Follow an individual scan

```shell
uv run python-uia scan http://127.0.0.1:5173/react --wait-for-text "Save draft"
```

Look for the textbox and button in `elements`. The CLI waits for the app to mount before scanning. In the [sample script](../examples/framework_sample.py), the button is discovered before the input changes. After React replaces it, Python UIA revalidates the reference before clicking. If several controls match a saved reference or the role or name changes, inspect a fresh inventory and choose the intended control.

The samples demonstrate the specific behaviors above. For a new site you operate, first scan a local or staging page. A well-labeled custom widget or a stable test ID gives the scanner useful information when rerenders replace nodes. Canvas-only rendering and closed shadow roots are outside the alpha's DOM scanner coverage.
