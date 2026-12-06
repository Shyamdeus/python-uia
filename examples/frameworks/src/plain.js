export const form = `
    <form aria-label="Draft editor">
        <label for="title-field">Draft title</label>
        <input id="title-field" required>
        <button data-testid="save-draft" type="submit">Save draft</button>
        <p role="status"></p>
    </form>`;

export function mount(root) {
    root.innerHTML = form;
    const editor = root.querySelector("form");
    editor.addEventListener("submit", (event) => {
        event.preventDefault();
        editor.querySelector('[role="status"]').textContent = "Draft saved";
    });
}
