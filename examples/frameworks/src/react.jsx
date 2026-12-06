import React, { useState } from "react";
import { createRoot } from "react-dom/client";

function Editor() {
    const [title, setTitle] = useState("");
    const [revision, setRevision] = useState(0);
    const [saved, setSaved] = useState(false);

    function submit(event) {
        event.preventDefault();
        setSaved(true);
    }

    return (
        <form aria-label="Draft editor" onSubmit={submit}>
            <label htmlFor="title-field">Draft title</label>
            <input id="title-field" value={title} required onChange={(event) => {
                setTitle(event.target.value);
                setRevision((current) => current + 1);
            }} />
            <button key={revision} data-testid="save-draft" type="submit">Save draft</button>
            <p role="status">{saved ? "Draft saved" : ""}</p>
        </form>
    );
}

export function mount(root) {
    createRoot(root).render(<Editor />);
}
