import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";

export default defineConfig({
    plugins: [svelte()],
    resolve: { alias: { vue: "vue/dist/vue.esm-bundler.js" } },
    server: {
        fs: { deny: [".env", ".env.*", "*.{crt,pem}", "**/.git/**"] },
    },
});
