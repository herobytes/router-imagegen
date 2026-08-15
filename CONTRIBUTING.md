# Contributing

Thanks for taking the time to improve router-imagegen. Contributions should be
focused, tested, and safe for users who keep provider credentials in their
Codex configuration.

## Before opening a change

- Search the issue tracker and existing pull requests for related work.
- Open an issue before starting a large feature or behavior change so its scope
  and compatibility impact can be discussed.
- Report security problems privately according to [SECURITY.md](SECURITY.md),
  not in a public issue.

## Development setup

Python 3.10 or newer is required. Create an isolated environment and install
the project with its development dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
```

On Windows PowerShell, activate the environment with:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Making changes

- Keep changes narrowly scoped and follow the patterns already used in the
  repository.
- Add or update tests for behavior changes, including failure paths.
- Preserve compatibility with every supported Python version.
- Never commit API keys, bearer tokens, generated images, local configuration,
  or captured provider responses containing sensitive data.
- Keep examples provider-neutral unless a provider-specific example is needed
  to explain interoperability.

## Local checks

Run the same primary checks used by continuous integration:

```bash
python -m unittest discover -s tests -v
python -m compileall -q src scripts tests
git diff --check HEAD --
```

Also verify that `pyproject.toml` and YAML files parse successfully after
changing project or skill metadata. If your Codex installation includes the
skill-creator validator, running its `quick_validate.py` against the repository
is recommended; the repository does not require that user-local tool in CI.

Tests must not spend provider credits or make real image-generation requests.
Use local stubs or mocks for HTTP and MCP integration coverage.

## Pull requests

A pull request should:

- Explain the user-visible problem and the chosen solution.
- Call out compatibility, configuration, or security implications.
- Include tests or explain why tests are not applicable.
- Update documentation and the `Unreleased` section of `CHANGELOG.md` when
  behavior changes.
- Pass all CI checks and contain no unrelated formatting or generated files.

Maintainers may ask for a change to be split when independent concerns would be
easier to review and release separately.
