import { createApp } from "vue";

export function mount(root) {
    createApp({
        data: () => ({ title: "", saved: false }),
        template: `
            <form aria-label="Draft editor" @submit.prevent="saved = true">
                <label for="title-field">Draft title</label>
                <input id="title-field" v-model="title" required>
                <button data-testid="save-draft" type="submit">Save draft</button>
                <p v-if="saved" role="status">Draft saved</p>
            </form>`,
    }).mount(root);
}
