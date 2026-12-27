import { existsSync, realpathSync, rmSync } from 'node:fs';
import { dirname, isAbsolute, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

// Next copies public/ wholesale. Remove only generated copies of private
// fixtures. Originals and user outputs are never modified by this step.
export function prunePrivateFixtures(webRoot) {
  const root = realpathSync(webRoot);
  const output = resolve(root, 'out');
  if (!existsSync(output)) return [];
  if (realpathSync(output) !== output) throw Error('Static output must be an ordinary directory');
  const removed = [];
  for (const name of ['nova', 'nova-source.png']) {
    const target = resolve(output, name);
    const child = relative(output, target);
    if (isAbsolute(child) || child.startsWith('..' + sep) || child === '..' || !child) {
      throw Error('Refusing to remove a path outside the generated static output');
    }
    if (!existsSync(target)) continue;
    const actual = realpathSync(target);
    if (actual !== target) throw Error('Private fixture copy must not be a link');
    rmSync(target, { recursive: true, force: false });
    removed.push(name);
  }
  return removed;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const webRoot = dirname(dirname(fileURLToPath(import.meta.url)));
  console.log('Private fixture copies excluded', prunePrivateFixtures(webRoot));
}
