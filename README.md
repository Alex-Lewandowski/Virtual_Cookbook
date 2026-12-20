# ASF Virtual Cookbook

<img src="assets/ASF_logo.svg" alt="ASF logo" width="300"/>

A Jupyter Book 2 cookbook built from notebooks that live in other GitHub
repositories. Every time the book is built, the
[notebook-import plugin](plugins/notebook-import/README.md) fetches the latest
version of each listed notebook, with the images, helper modules and data files it
needs, and credits its source. The nightly build keeps the book in step with
upstream.

## Adding a notebook

1. Add its GitHub URL to `project.options.notebook_imports.sources` in `myst.yml`:

   ```yaml
   options:
     notebook_imports:
       sources:
         - url: https://github.com/<owner>/<repo>/blob/main/<path>.ipynb
   ```

2. Add it to `project.toc` at `external/<owner>/<repo>/<path>.ipynb`:

   ```yaml
   toc:
     - title: Community Notebooks
       children:
         - file: external/<owner>/<repo>/<path>.ipynb
   ```

To remove a notebook, delete both entries. To fix a notebook, change it upstream:
everything under `external/` is rebuilt on every build and is not committed.

See the [plugin README](plugins/notebook-import/README.md) for every option,
including extra files, exclusions, pinning a branch or tag, and what happens when
an import fails.

## Building locally

```bash
pixi run myst start            # live preview at http://localhost:3000
pixi run myst build --html     # static site in _build/html
```

Set `NOTEBOOK_IMPORT=skip` to build offline with the notebooks already in `external/`.

## Builds on GitHub

| Workflow | When | What |
| --- | --- | --- |
| `nightly-build` | daily at 00:00 UTC, or by hand | builds (importing the latest notebooks) and deploys |
| `publish-book` | every push to `main` | builds and deploys |
| `trigger-book-build`, `trigger-preview` | pull requests | builds a preview of the change |
| `test-notebook-import` | changes to the plugin | runs the plugin's tests |
