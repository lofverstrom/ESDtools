# Contributing to ESD tools

Thank you for helping. Reports of what doesn't work, ideas, and changes to
the code are all welcome.

## Reporting a problem or an idea

Open an issue on GitHub. For a problem, please say:

- what you did, what you expected, and what happened instead
  (a screenshot helps);
- your system, and the output of `python scripts/check_install.py`;
- if it is about a data file: its `ncdump -h` (the header, not the data).

Please don't attach data you are not free to share. For anything that could
be a security problem, see [SECURITY.md](SECURITY.md) instead of opening an
issue.

## Changing the code

1. Install for development (see [INSTALL.md](INSTALL.md)): the conda
   environment has pytest and ruff.
2. Make a branch, and keep each change to one thing.
3. Run the checks before you push:

   ```bash
   bash scripts/run_tests.sh          # lint, the pages, the calculations
   bash scripts/run_tests.sh --all    # and the real Qt and libraries (slower)
   bash scripts/run_tests.sh --help   # every mode (--lint, --pages, --calc ...)
   ```

   Or the steps one by one:

   ```bash
   python tests/headless/run_all.py            # the pages (stand-in Qt)
   python -m pytest tests --ignore=tests/real  # the calculations
   ruff check src tests
   ```

   GitHub runs these, and the real stack (`tests/real`), on Linux, macOS
   and Windows for every pull request (`.github/workflows/tests.yml`).
4. Open a pull request saying what changed and why.

### How the code is written

- Where things live, and the rules that keep the layers apart:
  [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). The calculations
  (`core/`, `render/`, `tools/analysis/compute/`) never import Qt, so they
  can be tested and used in scripts.
- Use what numpy, xarray, scipy, pandas and matplotlib already do rather
  than writing it again.
- Code taken or adapted from another project says so where it is used, in
  a comment starting `Borrowed:` with the source; code under another license
  also goes in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), with the
  license in `licenses/`.
- Words on screen are short and plain: the tools are used in teaching.
- A new feature comes with a test: `tests/test_*.py` for a calculation,
  `tests/headless/*_test.py` for a page.
- Line length 100 (`ruff`).

### Security

The tools are used by many people, some on shared servers. Changes must not:

- ask for, store or pass on passwords, keys, tokens or passphrases;
- open network ports, run commands built from file contents, or load code
  from data files (`pickle`, `eval` …);
- send anything about the user, their files or their computer anywhere.

## License

By contributing you agree that your contribution is licensed under the
project's [Apache License 2.0](LICENSE).
