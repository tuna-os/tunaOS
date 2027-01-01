import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const read = (name) => JSON.parse(readFileSync(new URL(`../${name}`, import.meta.url), 'utf8'));

// An override keyed to one miniflare version stops applying, without an error,
// when that version changes or when wrangler brings its own copy (tunaOS#6689).
test('the miniflare overrides reach every installed miniflare', () => {
  const { overrides } = read('package.json');
  const { packages } = read('package-lock.json');
  const wanted = overrides.miniflare;
  assert.ok(wanted, 'key the overrides to miniflare with no version');

  // Node's lookup: the nearest node_modules, walking up from the dependent.
  const resolve = (from, name) => {
    for (let dir = from; ; dir = dir.slice(0, Math.max(dir.lastIndexOf('/node_modules/'), 0))) {
      const entry = packages[`${dir ? `${dir}/` : ''}node_modules/${name}`];
      if (entry || !dir) return entry?.version;
    }
  };

  const installed = Object.keys(packages).filter((path) => path.endsWith('node_modules/miniflare'));
  assert.ok(installed.length > 0);
  for (const path of installed) {
    for (const [name, version] of Object.entries(wanted)) {
      assert.equal(resolve(path, name), version, `${path} resolves ${name}`);
    }
  }
});
