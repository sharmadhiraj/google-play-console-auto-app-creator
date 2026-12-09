# app-publishing

Automates the path from a finished Flutter app to "submitted for review" on Google Play. Human entry point: the
`/play-publish` skill. Machine entry point: `bin/app-publishing play run`. Scope today: Google Play only. Read
`README.md` for usage, this file for how things fit.

## Standing rules

- Track **Production**, countries **all available**, **send for review automatically**. The only human confirmation is
  the store metadata.
- Run in **accept-edits** permission mode (auto mode's classifier blocks IARC and production uploads).
- Never commit or push unless asked. Deterministic work is a script; AI writes only the store text. Attested answers
  live in `defaults/` and `config.json`, never invented at run time.

## Layout

```
bin/app-publishing        CLI wrapper (uses .venv python if present). bin/setup builds the .venv, links the CLI and skills
config.json               user-created (gitignored) from config.example.json: contact email, privacy URL template, optional extras
defaults/                 forms.json (policy answers), data_safety_profiles.json (editable starting answers)
playbooks/                what we learned about each Console page (read before touching a recipe). LEARNINGS.md = append-only incident log
skills/                   play-publish (orchestrator), play-metadata (store text). Symlinked into ~/.claude/skills by bin/setup
runs/<package>/           gitignored: facts.json, metadata.json, build.json, play_state.json, timings.json, last_failure.json, console/<step>/*.png
tests/                    unittest, run: python3 -m unittest discover -s tests -t .   (tests/__init__ isolates runs and home dirs)
app_publishing/
  cli.py                  argparse only, no logic
  core/                   store-agnostic: project (Flutter finder), gradle (Groovy+Kotlin signing patcher), keystore (keytool),
                          pubspec, png, paths (ROOT, CONFIG_PATH, DEFAULTS_DIR, RUNS_DIR, home_dir)
  play/                   signing, preflight, facts, metadata (validate + approve), build, pipeline (phase registry + run + status)
  play/console/           Console browser recipes. common.py = shared session, chrome/session/state/shots = infrastructure,
                          the rest = one module per recipe (create_app, listing+assets, forms+data_safety, content_rating,
                          countries, release, send, check, login)
```

## Commands (`$CLI play ...`, always with `--project "<absolute app path>"`, never `cd`)

| Command                                                                                                            | Does                                                                                                                                          |
|--------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|
| `run [--until X] [--dry-run]`                                                                                      | Run every remaining phase, skip done ones, stop at a human gate (exit 2), verify each phase, record timings                                   |
| `status`                                                                                                           | Offline phase table and the next step                                                                                                         |
| `doctor [--fix]`                                                                                                   | Check Flutter, JDK 17+, keytool, Chrome, browser tooling, config. `run` does this first and stops early; `--fix` installs the browser tooling |
| `assets [--find] [--icon F --feature-graphic F --phone D --tablet D]`                                              | Find or set store image locations, then run preflight                                                                                         |
| `keystore`, `preflight`, `facts`, `metadata check/approve`, `build`                                                | The local phases                                                                                                                              |
| `console login [--check]`                                                                                          | Open the automation Chrome, sign in once, save the developer ID                                                                               |
| `console create-app [--preview]`, `listing`, `forms [--approve]`, `content-rating`, `countries`, `release`, `send` | Console recipes, each idempotent                                                                                                              |
| `console check`                                                                                                    | Read-only: outstanding declarations and content rating state                                                                                  |

Exit codes: 0 done, 1 error, 2 needs a human (assets or metadata).

## Pipeline phases (order in `play/pipeline.py`, the single source for both `status` and `run`)

| Phase          | Done when                                                 | Notes                                                                                                                                           |
|----------------|-----------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------|
| assets         | preflight passes                                          | human: locations from `.app-publishing.json`, `config.json` or defaults (`preflight.resolve_assets`); `play assets --find/--icon/...` sets them |
| signing        | `keystore_sha1` in state equals the key in Gradle         | only counts a key this tool generated. Archives any old key. Never run after a release is uploaded                                              |
| facts          | `runs/<pkg>/facts.json` exists                            | input to the metadata step                                                                                                                      |
| metadata       | hash-bound approval is current                            | human gate. Approval breaks if text or copy-relevant facts change                                                                               |
| build          | `build.json` + AAB exist, signer equals the generated key | needs JDK 17+. Runs `flutter clean` first, then `flutter build appbundle`                                                                       |
| login          | saved developer ID                                        | deep-links to the saved account, so a fresh Chrome is detected in ~3s                                                                           |
| app            | `app_created`                                             | package name is permanent                                                                                                                       |
| listing        | text saved and `listing_assets` recorded                  | Save as draft until assets exist, then full Save                                                                                                |
| declarations   | every name in `forms.DECLARATIONS` recorded               | per-declaration answer hash in state                                                                                                            |
| content_rating | `content_rating_done`                                     | IARC, all nine questions No                                                                                                                     |
| countries      | `countries_targeted`                                      | Select all rows                                                                                                                                 |
| release        | `release_uploaded`                                        | first upload registers the upload key permanently                                                                                               |
| send           | `release_sent`                                            | Console then runs pre-review checks (~15 min) and forwards                                                                                      |

Guards: release refuses unless the AAB hash equals `build.json` and its signer equals `keystore_sha1`. Build refuses a hardcoded Gradle version, an already uploaded build number, and an AAB that carries AD_ID when the app has no ads. A newer verified build re-opens the `release` phase.

## State and files outside the repo

- `runs/<package>/play_state.json`:
  `app_created, app_id, keystore_sha1, listing_*, declarations{name: answer-hash}, forms_approved, content_rating_done, countries_targeted, release_uploaded, release_build, release_sent`.
- `~/.app-publishing/chrome-profile` (automation Chrome profile, holds the Google login) and `console.json` (developer
  ID). `APP_PUBLISHING_HOME` / `APP_PUBLISHING_RUNS_DIR` override for tests.
- The automation Chrome is a separate instance (debug port 9222). The CLI closes it after every command
  (`APP_PUBLISHING_KEEP_CHROME=1` keeps it) by SIGTERM to a process matching BOTH our port and our profile folder, so
  the user's everyday Chrome can never match.

## Recovery built into `run`

- Environment gate first (`play/doctor.py`): a missing tool fails in seconds with a fix hint.
- Console phases (login through send) retry ONCE on a transient failure (Playwright timeout, Chrome/debugger errors,
  closed page), after closing the automation Chrome so the retry starts clean. `signing` and `build` never auto-retry,
  and our own guard errors (`ConsoleError`) are never treated as transient. Markers live in
  `pipeline.TRANSIENT_MARKERS`.
- Any final failure writes `runs/<package>/last_failure.json` (phase, error, newest error screenshot) and names the
  screenshot in the message: start repairs there.
- Learning loop: `/play-publish` reads the tail of `playbooks/LEARNINGS.md` before a run and appends a row after any
  repair; recurring hiccups should be absorbed by code plus a test, not just a note.

## Console automation conventions

- Recipes use `common.console_session(package, step)`: one tab, fixed viewport, error screenshot `NN_error.png` in
  `runs/<pkg>/console/<step>/`, clean-up. `goto` retries once, `wait_ready` waits for stable page text (2 to 4 s; do not
  use `networkidle`, Console polls forever and it costs 5 to 13 s).
- Idempotent by construction: check the page state first, skip if already right, verify after (re-read, re-export,
  compare). Never toggle a checkbox without checking (`forms.ensure_checked`).
- Console enforces Trusted Types: `wait_for_function` takes a real function, never an evaluated string. Match text with
  `get_by_text`; radios by their own container with a parenthesised XPath; Material tabs by role with `force=True`.
- Files over 50 MB cannot go through Playwright `set_files` on CDP: use `DOM.setFileInputFiles` (see
  `release.set_local_file`).
- Chrome refuses debugger attachments with zero tabs: `chrome.ensure_a_tab` keeps one open.

## Working on a recipe

1. Read the matching `playbooks/play-console-*.md` first. 2. Reproduce read-only (open the page, list controls,
   screenshot); never click Save, Submit, Import, Upload or Send while exploring, and never open a release "prepare"
   page casually (it creates an empty draft). 3. Change the recipe, add a unit test for any pure logic, run the tests.
   4. Verify live with the idempotent re-runs on a fully published app: every recipe should report "already done"
   quickly. 5. Add what you learned to the playbook and, if general, to `skills/play-publish/SKILL.md`.

Timings per real run are in `runs/<pkg>/timings.json`: use them to find slow phases.

## Not built

App Store side, targeting children, game listings, non-English listings, a post-send watcher for the review result.
