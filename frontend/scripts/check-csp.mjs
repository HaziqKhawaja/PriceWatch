// Verifies that the CSP script hash in nginx.conf, vercel.json (whose CSP must equal
// nginx's) and csp-theme-hash.txt matches
// the inline theme script in index.html. Editing that script without updating the
// hash would make browsers block it in production (theme flash / wrong theme).
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

const root = new URL("..", import.meta.url);
const read = (file) => readFileSync(new URL(file, root), "utf8");

const html = read("index.html");
const inline = [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)];
if (inline.length !== 1) {
  console.error(
    `Expected exactly 1 inline <script> in index.html, found ${inline.length}.`,
  );
  process.exit(1);
}
const hash = `'sha256-${createHash("sha256").update(inline[0][1]).digest("base64")}'`;

const problems = [];
if (read("csp-theme-hash.txt").trim() !== hash) problems.push("csp-theme-hash.txt");
const nginx = read("nginx.conf");
const scriptSrc = nginx.match(/script-src ([^;"]*)/)?.[1] ?? "";
if (!scriptSrc.split(/\s+/).includes(hash)) problems.push("nginx.conf script-src");

const nginxCsp = nginx.match(/set \$csp "([^"]*)";/)?.[1];
let vercelCsp;
try {
  const vercel = JSON.parse(read("vercel.json"));
  vercelCsp = vercel.headers
    ?.find((h) => h.source === "/(.*)")
    ?.headers?.find((h) => h.key === "Content-Security-Policy")?.value;
} catch {
  vercelCsp = undefined;
}
const vercelScriptSrc = vercelCsp?.match(/script-src ([^;]*)/)?.[1] ?? "";
if (
  vercelCsp === undefined ||
  vercelCsp !== nginxCsp ||
  !vercelScriptSrc.split(/\s+/).includes(hash)
) {
  problems.push("vercel.json Content-Security-Policy");
}

if (problems.length > 0) {
  console.error(`CSP hash mismatch in: ${problems.join(", ")}`);
  console.error(`Inline theme script hash is ${hash}`);
  process.exit(1);
}
console.log(`CSP hash OK: ${hash}`);
