import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import { stampServiceWorker } from "./stamp-sw.mjs";

const worker = 'const CACHE = "touareg-shell-__BUILD_ID__";\n';

async function fixture() {
  const dir = await mkdtemp(path.join(os.tmpdir(), "touareg-sw-"));
  await writeFile(path.join(dir, "sw.js"), worker);
  await writeFile(path.join(dir, "index.html"), "<title>first</title>");
  return dir;
}

test("uses a stable content hash and replaces the placeholder", async () => {
  const dir = await fixture();
  try {
    const first = await stampServiceWorker(dir);
    const stamped = await readFile(path.join(dir, "sw.js"), "utf8");
    assert.equal(stamped, `const CACHE = "touareg-shell-${first}";\n`);

    await writeFile(path.join(dir, "sw.js"), worker);
    assert.equal(await stampServiceWorker(dir), first);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test("changes the build id when a deployed file changes", async () => {
  const dir = await fixture();
  try {
    const first = await stampServiceWorker(dir);
    await writeFile(path.join(dir, "sw.js"), worker);
    await writeFile(path.join(dir, "index.html"), "<title>second</title>");
    assert.notEqual(await stampServiceWorker(dir), first);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});
