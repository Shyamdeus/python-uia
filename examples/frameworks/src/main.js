const name = window.location.pathname.split("/").filter(Boolean)[0];
const root = document.getElementById("app");
const fixtures = {
    plain: () => import("./plain.js"),
    react: () => import("./react.jsx"),
    vue: () => import("./vue.js"),
    svelte: () => import("./svelte.js"),
    htmx: () => import("./htmx.js"),
    "web-components": () => import("./web-components.js"),
};

if (Object.hasOwn(fixtures, name)) {
    document.getElementById("title").textContent = name + " draft editor";
    fixtures[name]().then((fixture) => fixture.mount(root));
} else {
    const list = document.createElement("ul");
    for (const fixture of Object.keys(fixtures)) {
        const item = document.createElement("li");
        const link = document.createElement("a");
        link.href = "/" + fixture;
        link.textContent = fixture;
        item.append(link);
        list.append(item);
    }
    root.append(list);
}
