# Learnings log

Append-only. One row per obstacle that cost time or needed a repair, newest last. `/play-publish` reads the tail
before a run and appends a row after any repair, hiccup or surprise. Keep rows short; put page details in the
matching `play-console-*.md` playbook and link them here.

| Date | Phase | Symptom | Cause | Fix (where) |
|---|---|---|---|---|
| 2026-09-30 | build | `No named parameter 'privacyPolicyUrl'` | a shared library dropped the argument (in a later commit) and builds the same URL itself | removed the leftover line in the app's `main.dart` (behavior-neutral). ISBN Scan has the same line |
| 2026-09-30 | release | "Create new release" disabled | an empty draft exists (opening the release `prepare` page creates one) | `release.open_existing_draft` opens Releases tab, Edit release |
| 2026-09-30 | release | `Cannot transfer files larger than 50Mb` | Playwright `set_files` limit on a CDP connection | `release.set_local_file` uses `DOM.setFileInputFiles` with the local path |
| 2026-09-30 | send | button not found | label is "Submit N changes for review", not "Send..." | `send.SEND_BUTTON` matches both |
| 2026-09-30 | any | `Browser context management is not supported` | Chrome had zero tabs, so it refuses debugger attachments | `chrome.ensure_a_tab` keeps one open |
| 2026-09-30 | login | `login --check` false "not logged in" | fresh Chrome lands on the account picker, which has no developer ID in its URL | `login.open_console_page` deep-links to the saved developer account |
| 2026-09-30 | all | re-runs took 20-45 s per page | `networkidle` never settles on Console (5-13 s) plus fixed sleeps | `common.wait_ready` (text stable for 0.75 s, 2-4 s) |
| 2026-09-30 | forms | re-run tried to redo financial and health | old answer-hash scheme in state, and checkbox clicks toggle | `forms.ensure_checked`, "nothing to save" counts as up to date |
| 2026-09-30 | any | `Evaluating a string as JavaScript violates Trusted Types` | Console enforces Trusted Types | pass `wait_for_function` a real function (see CLAUDE.md) |
| 2026-09-30 | content_rating | Claude Code auto mode blocked IARC and edits that automate it | auto-mode classifier treats IARC as an external write | run in accept-edits mode |
| 2026-09-30 | data_safety | Next disabled after CSV import | "accounts created outside the app" is required and not in the CSV | `forms.answer_outside_accounts` step hook, then added to the profile |
| 2026-09-30 | app | create timed out, retry said "Package ... is taken" | post-create wait used `networkidle`, so the app was created but never recorded | `create_app.submit_form` uses `wait_ready`; `find_existing_app` adopts an already-created app via the app-list search box |
| 2026-09-30 | listing | contact save wait timed out with "Change saved" showing | waited for the email in page text, which is only in an input | `listing.set_contact` waits with `wait_saved` |
| 2026-09-30 | listing | icon upload "never showed 1 thumbnail" | slot thumbnails have `alt` = filename until the listing is saved, not the section label | `assets.SLOT_SCAN_JS` counts named images between the section label and its Add assets button; failure now lists img alts |
| 2026-09-30 | countries | "still shows 0 countries" though all rows were Targeted | header reads "All countries / regions (0)", count regex never matched | `countries.count_targeted` falls back to counting Targeted rows; waits for tab content (spinner); unit test added |
| 2026-09-30 | send | submit button "disabled" | publishing overview still loading its review panel | `send.click_send` waits up to 60 s for the button to enable |
| 2026-09-30 | tool | title "NEC" forced to "Nec"; slow blind retries; unsafe key replacement | title check rejected every acronym; browser waits untested; signing could replace a live key | acronyms allowed when in the app's own name (`metadata.uppercase_words_of_app_name`); `send.wait_until_enabled`, `create_app.pick_app_link` extracted + tested; `signing.setup_keystore` refuses once `release_uploaded` |
| 2026-10-01 | app | adopt-existing fallback timed out after package "already in use" | search with zero hits shows "No results", regex only knew "No apps found" | `find_existing_app` also matches "No results" (the package itself is taken by another account or a deleted app) |
| 2026-10-01 | forms | release preview: "You must complete the health declaration" though forms said saved | Save disables at once on click, so the settle wait returned before the multi-step wizard persisted | `forms.SAVE_GRACE_MS` pause after settle; `verify_health` reloads the page and checks the box; clear the declaration from play_state.json to redo |
| 2026-10-01 | send | Submit disabled, quick check "Failed to validate your privacy policy page SSL certificate" | the privacy policy host's TLS certificate had expired | renew the cert on the web host, then re-run `play run`; `curl` the privacy URL before sending |
| 2026-10-08 | listing | `main-store-listing` redirected, labels not found, tablet slot missing | Console replaced the editor with a two step wizard | recipe rewritten for `store-listings/default/edit`, see the listing playbook |
| 2026-10-20 | listing | "Selected tags in the dialog do not match the plan" | footer split on commas broke a tag containing a comma | `listing.parse_selected_tags` matches known tag names first |
| 2026-10-23 | listing | uploads "never showed as selected", wrong rows picked | library deduplicates: repeated files are not auto selected | pick from the row tile or arrow, match rows by name and size |
| 2026-10-30 | listing | clicks blocked, screenshots in scrambled order | survey iframe over the bottom right, Console reorders library picks | hide the survey, `assets.fix_order` after upload |
| 2026-11-18 | any | "page never settled" while the user was signing in | login page treated as a transient error, Chrome was reset | wait for manual sign-in instead of retrying |
| 2026-11-19 | send | submit disabled, "Incomplete advertising ID declaration" | ads off but the Mobile Ads SDK still merges the AD_ID permission | remove it in the manifest with `tools:node="remove"`, rebuild with a higher build number |
| 2026-11-24 | release | "Version code 2 has already been used" | `build.gradle` hardcoded the version | use `flutter.versionCode` and `flutter.versionName`, rebuild |
| 2026-12-03 | listing | "Expected exactly one upload slot ... found 0" | asset slots redesigned ("Open asset library", highlighted rows, "Attach to listing") | slot scan and selection rewritten, see the listing playbook |
| 2026-12-08 | listing | re-run could not empty the slot, page still "Submitting..." | disabled Save as draft was read as saved while submitting | also wait for "Submitting..." to clear |
| 2026-12-09 | listing | `wait_for_function` timeout, text was saved | wizard keeps Save as draft enabled on a fresh page | also accept the "Your changes have been saved" banner |
