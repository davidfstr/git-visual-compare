# Security Model

What gvc protects, from whom, and what it trusts.
Use it to decide whether a bug is a vulnerability, and when reviewing changes.

## What gvc protects

In priority order:

1. **The user's machine and account.** Viewing a diff must not run code from
   the diff or alter files outside gvc's own.
2. **Review integrity.** What gvc shows must match what `git diff` reported.
   gvc is used to decide whether code is safe to merge or run, so a change that
   is hidden, or shown under the wrong file, is a vulnerability.
3. **Confidentiality of the diff.** It may contain proprietary code or secrets.
   Viewing a diff must not send any of it elsewhere.

## Attackers

### In scope

- **Malicious contributor** (primary). Controls the content being reviewed:
  file contents, file names, file modes, and tracked files such as
  `.gitattributes`. Does not control the user's git config or command line.
- **Another user on the same Mac.** Must not be able to read diffs or control
  gvc. We rely on macOS file permissions: gvc's socket is inside `~/Library`,
  and request files are created readable only by their owner.

### Out of scope

- **Author of a hostile `.git/config`**, such as in an unpacked archive.
  `git diff` runs programs named in git config (`diff.external`, `textconv`,
  `core.fsmonitor`), so gvc is exactly as exposed as `git diff` is. Cloning a
  repository does not copy its config.
- **A process already running as the user.** It can do anything gvc can.
- **A sandboxed process, such as a coding agent, that can reach gvc's socket.**
  gvc is intended for direct use by a human. The sandbox configuration in this
  repository is only for developing gvc. Do not give a sandboxed process access
  to the socket of a gvc running outside the sandbox: gvc reads whatever file
  path it receives there, and deletes the file if it looks like a gvc request.

## What gvc trusts

- macOS, Python, git, pywebview, and gvc's other dependencies
- The user's git config, environment variables, and command line arguments

## Rules that follow

- **Never silently skip diff output.** `diff_parser.parse()` must put any line
  it does not understand in `FileDiff.unrecognized_lines`, which is shown.
- **Split the diff only on `\n`.** `str.splitlines()` also splits on `\r`, form
  feed, U+2028 and others, which lets one line masquerade as several.
- **Different bytes must look different.** Characters that would be invisible
  or misleading are shown as labels, by `hidden_chars.py`. `_e()` and
  `_e_attr()` do so automatically. Copying text copies the original characters,
  including hidden ones.
- **Escape everything from the diff** when rendering HTML, using `_e()` or
  `_e_attr()`. JavaScript in a diff window can call into Python through
  pywebview, so HTML injection may be as serious as running code.
- **Keep the Content Security Policy strict.** It is a second line of defense,
  in case something isn't escaped. It blocks injected scripts and all network
  requests made by the page. Attach event handlers in JavaScript, because it
  also blocks `onclick="..."` attributes.
- **Don't import code from the current directory.** It is usually the
  repository being reviewed. Pass `-P -E` when launching `python -m`.
  `-P` alone is not enough, because an empty entry in `PYTHONPATH`, such as from
  a leading or trailing colon, also means the current directory.

## Known limitations

- The Content Security Policy does not prevent injected HTML from navigating to
  another page, or from restyling the page to hide changes.
- Letters that look alike, such as Latin `a` and Cyrillic `а`, are not labeled.
- Hebrew, Arabic, and other right-to-left letters can visually reorder nearby
  text, even without the bidirectional control characters that are labeled.
- When every line shown for a file ends with CRLF, that is not indicated.
- Tabs are labeled only when a line would otherwise look unchanged.
  Unlabeled tabs are copied as spaces.
- Files that git reports as binary, which a contributor can cause using
  `.gitattributes`, show only "Binary file differs".
- If the user's `PYTHONPATH` contains an empty or relative entry, running `gvc`
  can run code from the repository being reviewed. gvc protects the GUI process
  that it launches, but not the initial CLI process, because Python reads
  `PYTHONPATH` before any of gvc's code runs.
