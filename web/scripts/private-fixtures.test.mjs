import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, existsSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { prunePrivateFixtures } from './prune-private-fixtures.mjs';

test('release pruning preserves originals and unrelated generated assets', () => {
  const root = mkdtempSync(join(tmpdir(), 'private-fixtures-'));
  try {
    for (const dir of ['public/nova', 'out/nova', 'out/_next']) mkdirSync(join(root, dir), { recursive: true });
    for (const file of ['public/nova/character.png', 'public/nova-source.png', 'out/nova/character.png', 'out/nova-source.png', 'out/_next/page.js']) writeFileSync(join(root, file), 'fixture');
    assert.deepEqual(prunePrivateFixtures(root), ['nova', 'nova-source.png']);
    for (const file of ['public/nova/character.png', 'public/nova-source.png', 'out/_next/page.js']) assert.ok(existsSync(join(root, file)));
    assert.deepEqual(prunePrivateFixtures(root), []);
  } finally { rmSync(root, { recursive: true, force: true }); }
});
