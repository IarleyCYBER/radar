// Build do frontend: esbuild (TS/TSX -> JS) + Tailwind CSS 4 (API de compilação).
// Uso: node build.mjs [--out ../build/frontend] [--api https://api.seudominio.com]
import fs from "fs";
import path from "path";
import { createRequire } from "module";
import { fileURLToPath, pathToFileURL } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > -1 ? process.argv[i + 1] : d; };
const out = path.resolve(__dirname, arg("--out", "../build/frontend"));
const apiUrl = arg("--api", process.env.ADRADAR_API_URL || "");
const extra = process.env.NODE_PATH ? process.env.NODE_PATH.split(path.delimiter) : [];
const require = createRequire(path.join(__dirname, "package.json"));
const resolveFrom = (m) => { for (const p of [path.join(__dirname, "node_modules"), ...extra]) { const f = path.join(p, m); if (fs.existsSync(f)) return f; } return require.resolve(m + "/package.json").replace(/package\.json$/, ""); };

// No Windows, import() exige URL file:// (caminho "D:\\..." falha).
const importPath = (p) => import(pathToFileURL(p).href);
const esbuild = await importPath(path.join(resolveFrom("esbuild"), "lib", "main.js")).then((m) => m.default || m);
const twBase = resolveFrom("tailwindcss");
const { compile } = await importPath(path.join(twBase, "dist", "lib.mjs"));

fs.rmSync(out, { recursive: true, force: true });
fs.mkdirSync(out, { recursive: true });

await esbuild.build({
  entryPoints: [path.join(__dirname, "src/main.tsx")], bundle: true, minify: true, sourcemap: false, format: "esm", target: ["es2020"],
  outfile: path.join(out, "app.js"), jsx: "automatic", nodePaths: extra, define: { __API_URL__: JSON.stringify(apiUrl), "process.env.NODE_ENV": '"production"' },
  plugins: [{ name: "ignore-css", setup(b) { b.onResolve({ filter: /\.css$/ }, (a) => ({ path: a.path, namespace: "css-stub" })); b.onLoad({ filter: /.*/, namespace: "css-stub" }, () => ({ contents: "" })); } }],
  logLevel: "warning",
});

// Pacote PRIVADO do proprietário: fora da pasta pública; o backend o entrega só ao proprietário autenticado.
const privOut = path.resolve(out, "..", "private");
fs.mkdirSync(privOut, { recursive: true });
await esbuild.build({
  entryPoints: [path.join(__dirname, "src/console/main.tsx")], bundle: true, minify: true, format: "esm", target: ["es2020"],
  outfile: path.join(privOut, "console.js"), jsx: "automatic", nodePaths: extra, define: { "process.env.NODE_ENV": '"production"' }, logLevel: "warning",
});

// Tailwind: candidatos extraídos das fontes
const files = [];
const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).forEach((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : /\.(tsx?|html)$/.test(e.name) && files.push(path.join(d, e.name))));
walk(path.join(__dirname, "src"));
files.push(path.join(__dirname, "index.html"));
const cands = new Set();
for (const f of files) for (const m of fs.readFileSync(f, "utf8").matchAll(/[A-Za-z0-9_\-:\/\.\[\]#%!()',=&>*~+]+/g)) cands.add(m[0].replace(/^['"`]+|['"`,]+$/g, ""));
const css = await compile(fs.readFileSync(path.join(__dirname, "src/styles.css"), "utf8"), {
  base: path.join(__dirname, "src"),
  loadStylesheet: async (id, base) => { const p = id === "tailwindcss" ? path.join(twBase, "index.css") : path.resolve(base, id); return { content: fs.readFileSync(p, "utf8"), base: path.dirname(p), path: p }; },
});
fs.writeFileSync(path.join(out, "app.css"), css.build([...cands]));
fs.copyFileSync(path.join(__dirname, "index.html"), path.join(out, "index.html"));
for (const f of fs.readdirSync(path.join(__dirname, "public"))) fs.copyFileSync(path.join(__dirname, "public", f), path.join(out, f));
const size = (f) => (fs.statSync(path.join(out, f)).size / 1024).toFixed(0) + " KB";
console.log(`Frontend compilado em ${out} — app.js ${size("app.js")}, app.css ${size("app.css")}${apiUrl ? `, API ${apiUrl}` : ""}`);
