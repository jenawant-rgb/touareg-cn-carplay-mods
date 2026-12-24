// Give every build a deterministic service worker cache version without
// storing a generated value in source control.
import { createHash } from "node:crypto";
import { readdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const BUILD_ID = "__BUILD_ID__";
const root = fileURLToPath(new URL("..", import.meta.url));
const defaultDist = path.join(root, "dist");

async function listFiles(dir, prefix = "") {
  const result = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const relative = prefix ? `${prefix}/${entry.name}` : entry.name;
    if (entry.isDirectory()) {
      result.push(...(await listFiles(path.join(dir, entry.name), relative)));
    } else if (entry.isFile()) {
      result.push(relative);
    }
  }
  return result;
}

export async function stampServiceWorker(dist = defaultDist) {
  const files = (await listFiles(dist)).sort();
  const hash = createHash("sha256");
  for (const name of files) {
    hash.update(name, "utf8");
    hash.update("\0");
    hash.update(await readFile(path.join(dist, name)));
    hash.update("\0");
  }
  const buildId = hash.digest("hex").slice(0, 16);
  const swPath = path.join(dist, "sw.js");
  const sw = await readFile(swPath, "utf8");
  if (!sw.includes(BUILD_ID)) {
    throw new Error("dist/sw.js is missing __BUILD_ID__");
  }
  await writeFile(swPath, sw.replaceAll(BUILD_ID, buildId));
  return buildId;
}

if (
  process.argv[1] &&
  path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)
) {
  console.log(`service worker build: ${await stampServiceWorker()}`);
}
