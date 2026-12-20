"""The MyST plugin entry (notebook-import.mjs), run under Node the way MyST loads it."""

import os
import shutil
import subprocess
import sys

import pytest
import yaml
from conftest import PLUGIN_DIR, myst_config

NODE = shutil.which('node')
pytestmark = pytest.mark.skipif(NODE is None, reason='Node.js is not installed')

DRIVER = """\
const mod = await import(process.env.PLUGIN_URL);
console.log('PLUGIN:' + mod.default.name);
"""


def load_plugin(root, *command, **env):
    """Import the plugin as MyST does, with `myst <command>` on the command line."""
    driver = root / 'driver.mjs'
    driver.write_text(DRIVER)
    full_env = {k: v for k, v in os.environ.items() if k != 'NOTEBOOK_IMPORT'}
    full_env.update({
        'PLUGIN_URL': (PLUGIN_DIR / 'notebook-import.mjs').as_uri(),
        'NOTEBOOK_IMPORT_PYTHON': sys.executable,
        **env,
    })
    return subprocess.run(
        [NODE, str(driver), *command], cwd=root, env=full_env, capture_output=True, text=True, timeout=120
    )


def set_imports(root, imports):
    (root / 'myst.yml').write_text(yaml.safe_dump(myst_config(imports)))


def test_runs_on_build_and_loads(cookbook):
    res = load_plugin(cookbook, 'build', '--html')
    assert res.returncode == 0, res.stderr
    assert 'nothing to import' in res.stdout
    assert 'PLUGIN:Notebook import' in res.stdout


def test_bare_myst_means_start(cookbook):
    assert 'nothing to import' in load_plugin(cookbook).stdout


@pytest.mark.parametrize('command', ['clean', 'init', 'templates'])
def test_other_commands_skip_the_import(cookbook, command):
    res = load_plugin(cookbook, command)
    assert res.returncode == 0 and 'notebook-import' not in res.stdout


def test_force_overrides_the_command_check(cookbook):
    assert 'nothing to import' in load_plugin(cookbook, 'clean', NOTEBOOK_IMPORT='force').stdout


def test_skip(cookbook):
    set_imports(cookbook, {'sources': ['https://github.com/Missing/Repo/blob/main/x.ipynb']})
    res = load_plugin(cookbook, 'build', NOTEBOOK_IMPORT='skip')
    assert res.returncode == 0 and 'using notebooks already on disk' in res.stdout
    assert not (cookbook / 'external').exists()


def test_invalid_config_stops_the_build(cookbook):
    set_imports(cookbook, {'sources': ['https://example.org/x.ipynb']})
    res = load_plugin(cookbook, 'build')
    assert res.returncode == 1
    assert 'not a GitHub file URL' in res.stdout and 'stopping the build' in res.stderr
    assert 'PLUGIN:' not in res.stdout


def test_missing_python_is_reported_not_fatal(cookbook):
    res = load_plugin(cookbook, 'build', NOTEBOOK_IMPORT_PYTHON='/no/such/python')
    assert res.returncode == 0 and 'no Python found' in res.stderr
    assert 'PLUGIN:Notebook import' in res.stdout
