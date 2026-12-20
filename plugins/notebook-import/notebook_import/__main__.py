"""Command line entry: `python -m notebook_import [--root DIR] [--strict]`.

The MyST plugin (../notebook-import.mjs) runs this while a book build starts.
You can also run it yourself, from the folder that holds myst.yml, to import
notebooks without building the book:

    PYTHONPATH=plugins/notebook-import python -m notebook_import

Exit status: 0 to carry on; 1 if the build should stop (an invalid
notebook_imports block in myst.yml, or a failed import with on_error: fail, or
with --strict any failed import or broken TOC entry); 2 if PyYAML or git is
missing.
"""

import argparse
import shutil
import sys
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(prog='notebook_import', description=__doc__.splitlines()[0])
    parser.add_argument('--root', default='.', help='folder that holds myst.yml (default: current folder)')
    parser.add_argument('--strict', action='store_true', help='exit 1 if any import fails or the TOC lists a missing import')
    args = parser.parse_args(argv)

    try:
        import yaml  # noqa: F401
    except ImportError:
        print(
            f'⛔️ notebook-import: PyYAML is not installed for {sys.executable}. '
            'Install it (pixi add pyyaml / conda install pyyaml / pip install pyyaml) '
            'or set NOTEBOOK_IMPORT_PYTHON to a Python that has it.',
            flush=True,
        )
        return 2
    if shutil.which('git') is None:
        print('⛔️ notebook-import: git is not installed or not on PATH; it is needed to fetch notebooks.', flush=True)
        return 2

    from .common import ConfigError, error
    from .sync import run

    try:
        result = run(Path(args.root).resolve())
    except ConfigError as exc:
        error(str(exc))
        return 1
    if result.stop_build or (args.strict and not result.ok):
        error('stopping because some notebooks could not be imported (see above)')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
