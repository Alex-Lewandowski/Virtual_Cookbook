// MyST / Jupyter Book 2 plugin: import notebooks from other GitHub repositories
// every time the book is built.
//
// Add it to myst.yml:
//
//   project:
//     plugins:
//       - plugins/notebook-import/notebook-import.mjs
//     options:
//       notebook_imports:
//         sources:
//           - url: https://github.com/<owner>/<repo>/blob/main/<path>.ipynb
//     toc:
//       - file: external/<owner>/<repo>/<path>.ipynb
//
// MyST loads plugins while it reads myst.yml, before it looks for the pages in
// the table of contents. This file uses that moment to run the Python package
// next to it (notebook_import), which copies the listed notebooks into
// external/, so the pages are in place by the time MyST reads them.
// See README.md in this folder for every option.
//
// Environment variables:
//   NOTEBOOK_IMPORT=skip     don't fetch anything; build with what's on disk
//   NOTEBOOK_IMPORT=force    import even for commands other than build/start
//   NOTEBOOK_IMPORT_PYTHON   Python to run (default: python3, then python)

import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { delimiter, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const TAG = 'notebook-import:';

// MyST commands that read the book's pages; `myst` with no command is `myst start`.
const PAGE_COMMANDS = new Set(['build', 'start']);

function wanted() {
  const mode = (process.env.NOTEBOOK_IMPORT || '').trim().toLowerCase();
  if (['skip', 'off', '0', 'false', 'no'].includes(mode)) {
    console.log(`📓 ${TAG} NOTEBOOK_IMPORT=${mode}; using notebooks already on disk`);
    return false;
  }
  if (['force', 'on', '1', 'true', 'yes'].includes(mode)) return true;
  // Skip `myst clean`, `myst init`, `myst templates ...` and so on.
  const command = process.argv.slice(2).find((arg) => !arg.startsWith('-'));
  return command === undefined || PAGE_COMMANDS.has(command);
}

function pythons() {
  if (process.env.NOTEBOOK_IMPORT_PYTHON) return [process.env.NOTEBOOK_IMPORT_PYTHON];
  return process.platform === 'win32' ? ['python', 'py', 'python3'] : ['python3', 'python'];
}

function runImport() {
  const env = {
    ...process.env,
    PYTHONPATH: [HERE, process.env.PYTHONPATH].filter(Boolean).join(delimiter),
    PYTHONUNBUFFERED: '1',
    PYTHONIOENCODING: 'utf-8',
  };
  const args = ['-m', 'notebook_import', '--root', process.cwd()];
  for (const python of pythons()) {
    const res = spawnSync(python, args, { stdio: 'inherit', env, cwd: process.cwd() });
    if (res.error?.code === 'ENOENT') continue; // try the next interpreter name
    if (res.error) {
      console.error(`⛔️ ${TAG} could not run ${python}: ${res.error.message}`);
      return;
    }
    if (res.status === 1) {
      // Invalid notebook_imports config, or a failed import with on_error: fail.
      console.error(`⛔️ ${TAG} stopping the build`);
      process.exit(1);
    }
    return;
  }
  console.error(
    `⛔️ ${TAG} no Python found (tried ${pythons().join(', ')}); notebooks were not imported. ` +
      'Set NOTEBOOK_IMPORT_PYTHON to a Python with PyYAML installed.',
  );
}

if (wanted()) {
  if (!existsSync(join(HERE, 'notebook_import', '__main__.py'))) {
    console.error(`⛔️ ${TAG} the notebook_import package is missing next to ${fileURLToPath(import.meta.url)}`);
  } else {
    runImport();
  }
}

// No directives, roles or transforms: the plugin's work happens above, once, when
// MyST loads it.
const plugin = { name: 'Notebook import', directives: [], roles: [], transforms: [] };
export default plugin;
