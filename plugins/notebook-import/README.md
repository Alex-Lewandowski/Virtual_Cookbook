# notebook-import: a MyST / Jupyter Book 2 plugin

Imports Jupyter notebooks from other GitHub repositories into a MyST or Jupyter
Book 2 project **every time the book is built**. You list the notebooks in
`myst.yml`, and each build fetches their latest versions and the files they need
before MyST reads the pages. Build nightly and the book follows upstream, with no
sync workflow, bot branch or pull request.

## Quick start

1. Copy this folder (`plugins/notebook-import/`) into your book's repository.
2. In `myst.yml`, load the plugin, list the notebooks, and add them to the table of contents:

   ```yaml
   version: 1
   project:
     plugins:
       - plugins/notebook-import/notebook-import.mjs
     options:
       notebook_imports:
         sources:
           - url: https://github.com/ASFOpenSARlab/NISAR_Cookbook/blob/main/notebooks/search_stream_NISAR_asf_search.ipynb
     toc:
       - file: README.md
       - title: Community Notebooks
         children:
           - file: external/ASFOpenSARlab/NISAR_Cookbook/notebooks/search_stream_NISAR_asf_search.ipynb
   ```

3. Add `external/` to `.gitignore`. Imported files are rebuilt on every build, so they don't belong in git.
4. Build as usual: `myst build --html`, `myst start`, `jupyter book build --html` or `jupyter book start`.

You need Python 3.9+ with [PyYAML](https://pypi.org/project/PyYAML/), and `git`,
on the `PATH` of the shell that runs the build. The plugin runs `python3` (or
`python`); set `NOTEBOOK_IMPORT_PYTHON` to use another interpreter.

## What a build does

For each notebook under `sources`, the plugin:

- copies the latest upstream version to `external/<owner>/<repo>/<path in its repo>`. It mirrors the upstream layout so relative paths inside the notebook keep working;
- copies the images its Markdown cells use (Markdown images, `<img>` tags, MyST `{figure}`/`{image}`);
- copies the local Python modules it imports or `%run`s, and the modules those import;
- copies files from its repository that its code names by a literal path, for example `pd.read_csv("data/sample.csv")`, up to 10 MB each;
- copies anything under `include:` and skips anything under `exclude:`;
- points links to upstream files that weren't copied at GitHub, so they don't break;
- adds a **Source** note under the notebook's title. It credits the original notebook, its repository, its license and the commit it was copied from.

Files that a removed import brought in are deleted. If nothing changed upstream,
nothing changes on disk.

## Table of contents

MyST loads plugins while it reads `myst.yml`, so the plugin can put files on disk
before MyST looks for them, but it can't add entries to the table of contents.
List imported notebooks yourself, by path or with a pattern:

```yaml
toc:
  - title: NISAR
    children:
      - file: external/ASFOpenSARlab/NISAR_Cookbook/notebooks/search_stream_NISAR_asf_search.ipynb
        title: Search and stream NISAR data   # optional: overrides the notebook's own title
      - pattern: external/ASFOpenSARlab/opensarlab_MintPy_Recipe_Book/**/*.ipynb
```

After importing, the plugin checks the table of contents against the import list.
It warns when an imported notebook isn't listed, and reports an error when the TOC
lists a file under `external/` that no import provides, such as a typo or an
import you removed.

## Options

All options live under `project.options.notebook_imports` in `myst.yml`.
`project.options` is MyST's free-form settings block, so MyST accepts them without
warnings.

```yaml
project:
  options:
    notebook_imports:
      dest: external          # folder to copy into (default: external)
      on_error: warn          # warn (default) or fail; see "When an import fails"
      sources:
        # The simplest entry is just the notebook's GitHub URL:
        - https://github.com/<owner>/<repo>/blob/main/notebooks/a.ipynb

        # An entry using every option:
        - url: https://github.com/<owner>/<repo>/blob/main/notebooks/example.ipynb
          ref: v1.2.0         # branch, tag or commit to follow (default: the one in the URL)
          include:            # extra files the import can't detect on its own
            - data/aoi/                         # a file or folder in the notebook's repo
            - url: https://github.com/<other-owner>/<other-repo>/blob/main/lookup.csv
              to: data/lookup.csv               # a file (or /tree/ folder) in any GitHub repo
            - url: https://example.org/data.csv # any web address, downloaded on every build
          exclude:            # automatically found files you don't want
            - data/large_stack.h5
            - assets/*.gif

        # Or name the repository and path instead of a URL:
        - repo: <owner>/<repo>
          path: notebooks/b.ipynb
          ref: main
```

- **include**: for files the import can't find by itself, such as paths built at run time, files over 10 MB, or files from elsewhere. Paths are relative to the notebook's repository root. Without `to:`, repository files keep their path and web downloads go next to the notebook. Included files are copied whatever their size, even if they match `exclude:`.
- **exclude**: paths relative to the notebook's repository root. A folder excludes everything in it, and `*` wildcards work. Excluded images are shown from GitHub instead, so the page still renders.

## When an import fails

If a notebook can't be fetched (GitHub is down, the file moved, a typo in the URL):

- if an earlier copy is on disk, it is kept, with everything that came with it;
- otherwise, a placeholder page is written in its place. It says the notebook couldn't be imported and links to the original, so the table of contents entry still works.

With `on_error: warn` (the default), the build carries on and the error is
printed in the build log. In GitHub Actions it also appears as an annotation on
the run. With `on_error: fail`, the build stops instead.

An invalid `notebook_imports` block always stops the build, so a typo in
`myst.yml` can't quietly drop notebooks.

Because `external/` isn't committed, a fresh checkout (such as a CI run) has no
earlier copies. If you want the last good copies to survive an upstream outage in
CI, cache `external/` between runs, or commit it by removing it from `.gitignore`.

## Environment variables

| Variable | Effect |
| --- | --- |
| `NOTEBOOK_IMPORT=skip` | Don't fetch anything; build with the copies already on disk (offline work, quick previews). |
| `NOTEBOOK_IMPORT=force` | Import even for MyST commands other than `build` and `start`. |
| `NOTEBOOK_IMPORT_PYTHON` | Python interpreter to run (default: `python3`, then `python`). |

The import runs once per `myst build` or `myst start`. Commands such as
`myst clean` and `myst init` skip it. While `myst start` is running, restart it to
pick up upstream changes.

## Running it without building

From the folder that holds `myst.yml`:

```bash
PYTHONPATH=plugins/notebook-import python -m notebook_import           # import only
PYTHONPATH=plugins/notebook-import python -m notebook_import --strict  # exit 1 on any failure
```

## How it works

`notebook-import.mjs` is a MyST JavaScript plugin. MyST imports plugins while it
loads `myst.yml`, which is before it reads the table of contents or any page. When
the module loads, it runs the Python package next to it (`notebook_import/`),
which reads `myst.yml`, fetches each repository as a partial git clone (history up
front, file contents only when read), and writes the notebooks into `external/`.
The plugin adds no directives, roles or transforms.

| Module | Job |
| --- | --- |
| `config.py` | reads and validates `project.options.notebook_imports` |
| `upstream.py` | fetches files from GitHub repositories (following Git LFS) and the web |
| `detect.py` | finds the images, modules and data files a notebook needs |
| `notebook.py` | edits notebook content: links, images, the Source note, placeholders |
| `toc.py` | checks `project.toc` against the imports |
| `sync.py` | runs it all and records what each import wrote in `external/.notebook-import.lock.json` |

## Tests

```bash
pip install pyyaml pytest
python -m pytest plugins/notebook-import/tests
```

The tests use stand-in repositories and need no network. The plugin-entry tests
also need Node.js.
