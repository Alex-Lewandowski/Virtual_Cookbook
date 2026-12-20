"""Settings and logging shared by the rest of the package."""

import os

# The book's config file, at the project root.
MYST_FILE = 'myst.yml'

# Where the import list lives inside myst.yml: project.options.notebook_imports.
# `project.options` is a free-form mapping in MyST, so this block doesn't cause
# "extra key ignored" warnings.
OPTIONS_KEY = 'notebook_imports'

# Folder (relative to the project root) that imported notebooks are copied into,
# unless myst.yml sets `dest:`.
DEFAULT_DEST = 'external'

# Records which files each import brought in, so removed imports are cleaned up.
LOCK_NAME = '.notebook-import.lock.json'

PREFIX = 'notebook-import:'

_IN_ACTIONS = os.environ.get('GITHUB_ACTIONS') == 'true'


def _emit(line):
    print(line, flush=True)


def log(msg):
    _emit(f'📓 {PREFIX} {msg}')


def warn(msg):
    # In GitHub Actions this also shows up as a warning annotation on the run.
    _emit(f'::warning::{PREFIX} {msg}' if _IN_ACTIONS else f'⚠️  {PREFIX} {msg}')


def error(msg):
    _emit(f'::error::{PREFIX} {msg}' if _IN_ACTIONS else f'⛔️ {PREFIX} {msg}')


class ConfigError(Exception):
    """The notebook_imports block in myst.yml is invalid."""
