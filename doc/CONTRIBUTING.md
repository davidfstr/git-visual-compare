## Getting Started

### Initial Setup

```bash
python -m venv venv
venv/bin/pip install -e ".[dev]"
```

This installs the package and development dependencies (like mypy).

To install your development copy of gvc globally:
```
pipx install -e .
```

### Running Tests

```bash
# Run all tests
poetry run pytest

# Run tests in parallel (faster)
poetry run pytest -n auto || poetry run pytest --last-failed
```

### Type Checking Python

Run mypy to check for type errors:

```bash
mypy
```

The project uses strict mypy settings (`disallow_untyped_defs`, `disallow_incomplete_defs`, etc.) to ensure comprehensive type coverage. All function signatures must have complete type annotations.

### Type Checking JavaScript

The browser-side assets in `src/gvc/assets/` are plain JavaScript, but can be
typechecked by the TypeScript compiler in `--checkJs` mode. Each `.js` file
opts in by placing `// @ts-check` at the top; see `tsconfig.json` at the repo
root for compiler options.

TypeScript is pinned as a local dev dependency in `package.json`. After
`npm install`, run tsc via the local binary:

```bash
npm run tsc
```

### Import Sorting

Run isort to sort imports:

```bash
isort src tests
```

## Running gvc

```bash
poetry run gvc [git-diff-args...]
```

### Installing a development `gvc` on `PATH`

To invoke your working copy as just `gvc` from anywhere, install an editable console script via pipx:

```bash
pipx install -e .
```

### Claude Code Sandboxing

If you are developing using Claude Code, consider running it inside
[Agent Safehouse](https://agent-safehouse.dev/), a deny-by-default macOS sandbox.
You then don't need to manually approve any permission prompts;
actions outside the sandbox's grants are denied automatically.

Review [.safehouse](../.safehouse) and [sandbox.d](../sandbox.d), which grant
the extra permissions that gvc development needs. Then trust them (once):

```
safehouse --always-trust-workdir-config -- echo OK
```

Then run Claude Code, or any other command, from the root of the checkout:

```
safehouse claude --dangerously-skip-permissions
safehouse poetry run pytest
```

Limitations:

- Outbound network access is unrestricted, so anything readable inside the
  sandbox could be exfiltrated.
- Tests that use the `open` command are skipped inside the sandbox.
- `gvc` itself can only run inside the sandbox with its files redirected to
  a directory matching `/tmp/gvc-*`, using `GVC_PLATFORMDIRS_ROOT`.
  The automated tests do this already.
