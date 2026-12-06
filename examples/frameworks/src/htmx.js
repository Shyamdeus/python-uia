import htmx from "htmx.org";

htmx.config.allowEval = false;
htmx.config.allowScriptTags = false;

export function mount(root) {
    root.innerHTML = `
        <form aria-label="Draft editor" hx-get="/saved.html" hx-target="#result">
            <label for="title-field">Draft title</label>
            <input id="title-field" required>
            <button data-testid="save-draft" type="submit">Save draft</button>
            <div id="result"></div>
        </form>`;
    htmx.process(root);
}
