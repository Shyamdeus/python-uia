import { form } from "./plain.js";

class DraftEditor extends HTMLElement {
    connectedCallback() {
        if (this.shadowRoot) return;
        const view = this.attachShadow({ mode: "open" });
        view.innerHTML = form;
        view.querySelector("form").addEventListener("submit", (event) => {
            event.preventDefault();
            view.querySelector('[role="status"]').textContent = "Draft saved";
        });
    }
}

customElements.define("draft-editor", DraftEditor);

export function mount(root) {
    root.append(document.createElement("draft-editor"));
}
