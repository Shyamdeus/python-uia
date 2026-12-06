import { mount as mountComponent } from "svelte";

import Editor from "./Editor.svelte";

export function mount(root) {
    mountComponent(Editor, { target: root });
}
