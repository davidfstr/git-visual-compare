# Claude Code + gvc Sandbox

The `./sandbox` script creates a sandbox to restrict the actions of Claude Code
and gvc inside of it. It's intended to allow safe usage of Claude Code to
develop gvc without being slowed down by interactive permission prompts.
Any actions not deemed to be safe are automatically denied by the sandbox.

## Installation

### AGENTS.md: Notify agents that sandbox is active

Recommend that you add the following to your `CLAUDE.md` or `AGENTS.md`:
```
**Sandboxed**: All your tool calls in this session (Bash, Read, Write, etc)
are being run inside a sandbox located at: ./sandbox.
Permission denied errors may be caused by the sandbox rather than the underlying command - 
if it matters to distinguish, ask the user to rerun the command themselves.
For simple cases, consult ./sandbox-README.md or ./sandbox directly to see what actions are allowed.
You cannot disable the sandbox.
```

## Usage

Normally this sandbox is intended to wrap Claude Code itself:

```
./sandbox claude --dangerously-skip-permissions
```

However it is also possible to wrap any gvc-related command:

```
./sandbox <command> [args...]  # any gvc-related command
```

For example:

```
./sandbox poetry run pytest
```

## Security Model

### Overview

Resources **protected** now:
- All users' data, including the current user, EXCLUDING the current project,
  EXCLUDING cached files, temporary files, log files, and configuration files
  for {Claude Code, Python, pipx, poetry, gvc}
    - Block reads (exfiltration)
    - Block writes (corruption, destruction)
- System data, EXCLUDING cached files and temporary files
    - Block writes (corruption, destruction)

Resources NOT protected now but will be in the future:
- Network communication outbound
    - FUTURE: Limit outbound protocols to allowlist (e.g. http, https)
    - FUTURE: Limit outbound domains that can be contacted
    - FUTURE: Limit outbound URL path prefixes that can be read or written

Resources NOT protected now and **out of scope** to be protected in the future:
- Disk usage and throughput
- Memory usage
- CPU usage
- System identity
    - System can be fingerprinted through hardware configuration information

### Details

The sandbox itself and any process running inside it has access to some of the
following (valuable) resources:

- Disk contents (i.e. persisted local data)
    - Current project data (✏️ READ-WRITE, with a few exceptions below)
        - Sandbox script at ./sandbox* (🔍 read-only)
    - Current user data (❌ no access, with several exceptions below)
        - Claude Code configuration at ~/.claude (✏️ READ-WRITE)
            - 🔑 Claude Code subscription/API key at ~/.claude.json (✏️ READ-WRITE)
        - Python caches at ~/Library/Caches/{org.python.python, com.apple.python} (✏️ READ-WRITE)
        - Python and gvc.app WebKit storage at ~/Library/WebKit (✏️ READ-WRITE)
        - Claude Code cache and logs at ~/Library/Caches/claude-cli-nodejs (✏️ READ-WRITE)
        - gvc logs at ~/Library/Logs/gvc (✏️ READ-WRITE)
        - Git configuration at ~/.gitconfig (🔍 read-only)
            - 🔑❌ Does NOT contain GitHub credentials for modern versions of the `gh` CLI tool
                - Modern `gh` stores credentials in the keychain (❌ no access)
        - Local binaries at ~/.local/bin (🔍 read-only)
        - pipx-installed binaries at ~/.local/pipx/venvs (🔍 read-only)
        - poetry configuration at ~/Library/Application Support/pypoetry (🔍 read-only)
        - pip and poetry cache (🔍 read-only)
    - All users' data (❌ no access, with a few exceptions below)
        - Filesystem change notifications via FSEvents (🔍 read-only)
    - System data (🔍 read-only, with a few exceptions below)
        - General cache files at /private/var/folders/*/*/C (✏️ READ-WRITE)
        - General temporary files at /private/var/folders/*/*/T (✏️ READ-WRITE)
        - Claude Code temporary files at /private/tmp (✏️ READ-WRITE)
        - gvc temporary files at /private/tmp (✏️ READ-WRITE)
- Disk usage (i.e. bytes stored) (∞ UNRESTRICTED)
- Disk throughput (∞ UNRESTRICTED)
    - IOPS, bytes read/written per second, % of time performing I/O
- Memory usage (i.e. bytes stored) (∞ UNRESTRICTED)
- CPU usage (i.e. % of time performing calculations) (∞ UNRESTRICTED)
- Network communication outbound (∞ UNRESTRICTED)
    - identity/authority, data/command inputs, data/command outputs
    - persisted remote data
    - packets/second, bytes read/written per second, % of link bandwidth used

Attackers are assumed to have full (but non-root) shell access inside the sandbox
but to not have any kind of local access outside the sandbox.

The precise set of granted permissions can be inspected by reading the *.sb
Seatbelt profile output by `./sandbox --stdout`.

## Known Issues

- No outbound network isolation
    - Therefore it is possible for sensitive data inside the sandbox to be
      exfiltrated to an attacker-controlled remote server. Regular gvc
      development does not involve any sensitive data.

- No authenticated GitHub access (By Design)
    - SSH keys for connecting to GitHub.com are NOT readable from inside the sandbox.
      Therefore you must `git push` from outside the sandbox. Claude cannot push itself.
