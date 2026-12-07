() => {
    const actionRoles = new Set([
        "button", "link", "checkbox", "radio", "switch", "tab", "menuitem",
        "menuitemcheckbox", "menuitemradio", "option", "textbox", "searchbox",
        "combobox", "listbox", "slider", "spinbutton", "treeitem",
    ]);
    const textTypes = new Set(["text", "email", "password", "search", "tel", "url", "number"]);
    const textRoles = new Set(["textbox", "searchbox", "spinbutton"]);
    const tokens = new WeakMap();
    const nodes = new Map();
    const observers = new Map();
    let nextToken = 0;
    let dirty = true;
    let scannedViewport = null;
    const invalidate = () => { dirty = true; };
    const normalize = (value) => (value || "").replace(/\s+/g, " ").trim().slice(0, 240);
    const attr = (el, name) => el.getAttribute(name) || "";
    const parent = (el) => el.parentElement || el.getRootNode().host || null;

    function watch(root) {
        if (observers.has(root)) return;
        const observer = new MutationObserver(invalidate);
        observer.observe(root, { subtree: true, childList: true, attributes: true, characterData: true });
        observers.set(root, observer);
        root.addEventListener("scroll", invalidate, true);
        root.addEventListener("input", invalidate, true);
        root.addEventListener("change", invalidate, true);
        root.addEventListener("slotchange", invalidate, true);
        root.addEventListener("load", invalidate, true);
    }

    function unwatch(root, observer) {
        observer.disconnect();
        root.removeEventListener("scroll", invalidate, true);
        root.removeEventListener("input", invalidate, true);
        root.removeEventListener("change", invalidate, true);
        root.removeEventListener("slotchange", invalidate, true);
        root.removeEventListener("load", invalidate, true);
        observers.delete(root);
    }

    function roleOf(el) {
        const explicit = attr(el, "role").split(/\s+/)[0];
        if (explicit) return explicit;
        switch (el.localName) {
            case "button":
            case "summary": return "button";
            case "a": return el.hasAttribute("href") ? "link" : "";
            case "textarea": return "textbox";
            case "select": return el.multiple || el.size > 1 ? "listbox" : "combobox";
            case "input":
                if (["button", "submit", "reset", "image"].includes(el.type)) return "button";
                if (["checkbox", "radio"].includes(el.type)) return el.type;
                if (el.type === "range") return "slider";
                if (el.type === "number") return "spinbutton";
                if (el.type === "search") return el.hasAttribute("list") ? "combobox" : "searchbox";
                if (textTypes.has(el.type)) return el.hasAttribute("list") ? "combobox" : "textbox";
                return el.type === "hidden" ? "" : "input";
            default: return el.isContentEditable && (el.contentEditable !== "inherit") ? "textbox" : "";
        }
    }

    function hiddenForName(element) {
        const style = getComputedStyle(element);
        return attr(element, "aria-hidden") === "true" || style.display === "none" ||
            style.visibility === "hidden" || style.visibility === "collapse" ||
            style.contentVisibility === "hidden";
    }

    function labelText(element, includeHidden = false) {
        const excluded = "input, select, textarea, script, style, [contenteditable]:not([contenteditable='false'])";
        if (!element || element.closest(excluded) || (!includeHidden && hiddenForName(element))) return "";
        const walk = document.createTreeWalker(element, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
            acceptNode(node) {
                if (node.nodeType === Node.TEXT_NODE) return NodeFilter.FILTER_ACCEPT;
                if (node.matches(excluded) || (!includeHidden && hiddenForName(node))) {
                    return NodeFilter.FILTER_REJECT;
                }
                return NodeFilter.FILTER_SKIP;
            },
        });
        const parts = [];
        for (let node = walk.nextNode(); node; node = walk.nextNode()) parts.push(node.textContent);
        return parts.join("");
    }

    function referencedText(element) {
        for (let node = element; node; node = parent(node)) {
            if (hiddenForName(node)) return labelText(element, true);
        }
        return labelText(element);
    }

    function nameOf(el, role) {
        const root = el.getRootNode();
        const references = attr(el, "aria-labelledby").split(/\s+/).filter(Boolean);
        const labelled = references.map((id) => referencedText(root.getElementById(id))).join(" ");
        const labels = Array.from(el.labels || [], (label) => referencedText(label)).join(" ");
        const title = normalize(attr(el, "title"));
        const explicit = normalize(labelled) || normalize(attr(el, "aria-label")) ||
            normalize(labels) || normalize(attr(el, "alt"));
        if (explicit) return explicit;
        if (el.isContentEditable || textRoles.has(role) || (el.localName === "input" && role !== "button")) {
            return normalize(title || attr(el, "placeholder"));
        }
        if (el.localName === "input" && role === "button") {
            const defaults = { submit: "Submit", reset: "Reset" };
            return normalize(attr(el, "value") || title || defaults[el.type]);
        }
        return normalize(labelText(el)) || title;
    }

    function scopeOf(el) {
        let cursor = parent(el);
        while (cursor) {
            const explicit = attr(cursor, "data-uia-scope");
            if (explicit) return normalize(explicit);
            if (cursor.localName === "tr" || attr(cursor, "role") === "row") {
                const header = cursor.querySelector('th[scope="row"], [role="rowheader"]');
                const key = attr(cursor, "data-key") || attr(cursor, "aria-label") || cursor.id ||
                    labelText(header);
                if (key) return normalize(key);
            }
            if (["section", "form", "nav", "aside", "dialog"].includes(cursor.localName)) {
                const label = attr(cursor, "aria-label");
                if (label) return normalize(label);
            }
            cursor = parent(cursor);
        }
        return null;
    }

    function isAvailable(el) {
        if (!el.isConnected || el.matches(":disabled")) return false;
        for (let cursor = el; cursor; cursor = parent(cursor)) {
            if (cursor.hidden || cursor.inert || attr(cursor, "aria-hidden") === "true" ||
                attr(cursor, "aria-disabled") === "true") return false;
        }
        return el.checkVisibility({ checkVisibilityCSS: true });
    }

    function capabilitiesOf(el, role) {
        const native = ["button", "textarea", "select", "summary"].includes(el.localName) ||
            (el.localName === "a" && role === "link") ||
            (el.localName === "input" && el.type !== "hidden");
        const interactive = native || actionRoles.has(role) || el.tabIndex >= 0 ||
            el.hasAttribute("onclick") || typeof el.onclick === "function";
        if (!interactive) return [];
        const capabilities = ["click", "press"];
        const editable = el.localName === "textarea" ||
            (el.localName === "input" && textTypes.has(el.type)) ||
            (el.isContentEditable && el.contentEditable !== "inherit");
        if (editable && !el.readOnly && attr(el, "aria-readonly") !== "true") capabilities.push("fill");
        if (el.localName === "select") capabilities.push("select");
        if (el.localName === "input" && el.type === "file" && !el.webkitdirectory) capabilities.push("upload");
        if (el.localName === "input" && ["checkbox", "radio"].includes(el.type)) capabilities.push("check");
        return capabilities;
    }

    function identityOf(el) {
        const role = roleOf(el) || "generic";
        const capabilities = capabilitiesOf(el, role);
        if (!capabilities.length || !isAvailable(el)) return null;
        const visuallyRendered = el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });
        const state = stateOf(el);
        // Some styled selects place a transparent native field over visible artwork.
        if (!visuallyRendered && (el.localName !== "select" || !state.hit_testable)) return null;
        const name = nameOf(el, role);
        const scope = scopeOf(el);
        const stable = [
            ["testid", attr(el, "data-testid")],
            ["id", el.id],
        ].filter((entry) => entry[1]).map(([kind, value]) => JSON.stringify([kind, value, scope]));
        const fingerprint = JSON.stringify([
            el.localName, el.type || "", role, name, scope, attr(el, "name"),
            attr(el, "href"), capabilities,
        ]);
        return { role, name, scope, capabilities, stable, fingerprint, visually_rendered: visuallyRendered, ...state };
    }

    function stateOf(el) {
        const rect = el.getBoundingClientRect();
        const inViewport = rect.right > 0 && rect.bottom > 0 &&
            rect.left < innerWidth && rect.top < innerHeight;
        let hit = null;
        if (inViewport && rect.width > 0 && rect.height > 0) {
            const x = (Math.max(rect.left, 0) + Math.min(rect.right, innerWidth)) / 2;
            const y = (Math.max(rect.top, 0) + Math.min(rect.bottom, innerHeight)) / 2;
            let top = document.elementFromPoint(x, y);
            while (top?.shadowRoot) {
                const inner = top.shadowRoot.elementFromPoint(x, y);
                if (!inner || inner === top) break;
                top = inner;
            }
            hit = false;
            while (top) {
                if (top === el) {
                    hit = true;
                    break;
                }
                top = parent(top);
            }
        }
        return {
            bounds: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
            in_viewport: inViewport,
            hit_testable: hit,
        };
    }

    function scan(force) {
        const viewport = [innerWidth, innerHeight, scrollX, scrollY].join(":");
        if (!force && !dirty && scannedViewport === viewport) return null;
        dirty = false;
        const rows = [];
        const roots = [document];
        const activeTokens = new Set();
        for (const root of roots) {
            watch(root);
            const walk = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
            for (let el = walk.nextNode(); el; el = walk.nextNode()) {
                if (el.shadowRoot) roots.push(el.shadowRoot);
                const identity = identityOf(el);
                if (!identity) continue;
                let token = tokens.get(el);
                if (token === undefined) {
                    token = ++nextToken;
                    tokens.set(el, token);
                }
                nodes.set(token, new WeakRef(el));
                activeTokens.add(token);
                rows.push({ token, ...identity });
            }
        }
        const activeRoots = new Set(roots);
        for (const [root, observer] of observers) {
            if (!activeRoots.has(root)) unwatch(root, observer);
        }
        for (const token of nodes.keys()) {
            if (!activeTokens.has(token)) nodes.delete(token);
        }
        scannedViewport = viewport;
        return rows;
    }

    window.addEventListener("resize", invalidate);
    watch(document);
    return {
        scan,
        target({ token, fingerprint }) {
            const element = nodes.get(token)?.deref();
            if (!element || identityOf(element)?.fingerprint !== fingerprint) return null;
            return element;
        },
        stop() {
            window.removeEventListener("resize", invalidate);
            for (const [root, observer] of observers) unwatch(root, observer);
            nodes.clear();
            scannedViewport = null;
        },
    };
}
