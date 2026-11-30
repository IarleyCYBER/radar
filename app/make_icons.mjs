// Gera os ícones do app (PNG + ICO multi-resolução) a partir de frontend/public/icon.svg.
import fs from "fs"; import path from "path"; import { createRequire } from "module";
const require = createRequire(import.meta.url);
const sharp = require(process.env.SHARP_MODULE || "sharp");
const svg = fs.readFileSync(path.resolve("../frontend/public/icon.svg"));
const out = path.resolve("src-tauri/icons");
const png = (s) => sharp(svg, { density: 384 }).resize(s, s).png().toBuffer();
for (const [name, s] of [["32x32.png", 32], ["128x128.png", 128], ["128x128@2x.png", 256], ["icon.png", 512]]) fs.writeFileSync(path.join(out, name), await png(s));
const sizes = [16, 24, 32, 48, 64, 128, 256];
const imgs = await Promise.all(sizes.map(png));
const header = Buffer.alloc(6); header.writeUInt16LE(0, 0); header.writeUInt16LE(1, 2); header.writeUInt16LE(sizes.length, 4);
let offset = 6 + 16 * sizes.length; const dirs = [];
sizes.forEach((s, i) => { const d = Buffer.alloc(16); d.writeUInt8(s >= 256 ? 0 : s, 0); d.writeUInt8(s >= 256 ? 0 : s, 1); d.writeUInt16LE(1, 4); d.writeUInt16LE(32, 6); d.writeUInt32LE(imgs[i].length, 8); d.writeUInt32LE(offset, 12); offset += imgs[i].length; dirs.push(d); });
fs.writeFileSync(path.join(out, "icon.ico"), Buffer.concat([header, ...dirs, ...imgs]));
console.log("ícones gerados:", fs.readdirSync(out).join(", "));
