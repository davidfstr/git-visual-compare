Release Notes
-------------

### main

* Security fixes
    * Text following an unusual line separator (such as a lone carriage return,
      form feed, or U+2028) is no longer hidden from the diff.
      It could be used to hide malicious code from a reviewer.
    * Changes to files whose names contain non-ASCII or other special characters
      are no longer missing or shown under a different file
    * Characters that are invisible or misleading, such as zero-width characters
      and bidirectional controls, are now shown as labels
    * Lines that differ only in line endings, tabs, trailing spaces, or
      invalid UTF-8 no longer look identical
    * Changes to file modes, such as making a file executable, are now shown
    * Files whose content changes are omitted by git, such as a renamed file with
      only whitespace changes when using `-w`, now say "Content changes not
      shown by git" rather than "No changes"
    * Any `git diff` output that gvc does not understand, such as the diff of a
      merge conflict, is now shown as is, rather than as "No changes"
    * When the `GVC_NO_STUB_APP` environment variable is set,
      the GUI no longer imports Python modules from the repository being reviewed
    * Add a Content Security Policy to diff windows, as a second line of defense
      against malicious diffs
    * Document gvc's [security model](doc/SECURITY_MODEL.md)

* Bug fixes
    * Diffs now display correctly when using the `-R` or `--no-prefix` options,
      or when git is configured with `diff.noprefix`, `diff.mnemonicPrefix`,
      or `color.ui=always`

### v1.4.0 (December 25, 2026)

* Workflow improvements
    * Each file now shows the relative size of its change,
      in both the file outline and its section header

* Usability improvements
    * Files marked as Reviewed now appear in gray, in both the file outline
      and their section header, so that files still needing review stand out
    * Long paths are now shortened at their start,
      so that filenames remain visible

* Performance improvements
    * First launch of gvc is faster on Apple silicon Macs,
      because the GUI no longer runs under Rosetta

* Branding improvements
    * App icon is cleaner

* Bug fixes
    * Removed lines starting with "-- " and added lines starting with "++ "
      are no longer missing from the diff
    * File paths containing double quotes are displayed correctly
    * Find menu items now act on the focused window when multiple windows
      have the same title

* Minor features
    * `gvc --version` now prints the installed version of gvc

* Development improvements
    * Development sandbox is significantly more concise,
      relying on built-in rules from Agent Safehouse 0.14+ where possible

### v1.3.0 (May 19, 2026)

* Code review tools
    * File section headers now have a "[ ] Reviewed" checkbox.
      Checking it collapses the section; unchecking it expands the section.
    * Files in the file outline can now be reordered,
      so that files can be reviewed in an intentional order

* Usability improvements
    * Collapsing a file section (via its header or the Reviewed checkbox) now
      attempts to keep the section header in view.

* Development improvements
    * A strict deny-by-default sandbox is available at `./sandbox` to safely
      run Claude Code in during development.

### v1.2.0 (May 10, 2026)

* Usability improvements
    * Selecting text in a diff to copy no longer includes line numbers
    * Clicking a file in the file outline now expands its content if
      collapsed
    * "Wrap Around" overlay shown when Find wraps is now more readable,
      with a rounded rectangle background and a larger ⟳ icon
    * Empty file additions and deletions now show "Empty file" rather than
      "No changes". Renames without content changes still show "No changes".

* Development improvements
    * Tests can now be run in parallel

### v1.1.0 (April 28, 2026)

* Usability improvements
    * App has stable bundle identity that can be targeted with automation tools 
      like Keyboard Maestro
    * Menuitems with visible keyboard shortcuts exist for every supported keyboard shortcut

* Branding improvements
    * Dock icon shows app name ("gvc") when installed from PyPI/pip/pipx
    * About Panel shows full app name ("Git Visual Compare")

* Development improvements
    * `build_app.py` supports `-e`/`--editable` to build a `.app` that uses
      live `.py` files from the source tree rather than bundled copies.
    * Automated tests exist
    * Continuous integration is setup

* Bug fixes
    * "Click here to load" link for large diffs now works


### v1.0.0 (April 15, 2026)

* Initial release
    * Text file diffs, supporting all the options that `git diff` does
    * Dark mode and light mode support
    * Find / Find Again, to search diffs
    * Outline of files at top of diff window
    * Collapsible file sections
    * App icon/logo
    * 100% human-reviewed code, although drafted with assistance from
      Claude Opus 4.6 and Claude Sonnet 4.6
