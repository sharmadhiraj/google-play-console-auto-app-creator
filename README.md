# App Publishing for Google Play

Takes a finished **Flutter** app to "submitted for review" on Google Play with one Claude Code command.
Scripts do the deterministic work, Claude writes the store text, retries and repairs small failures, and asks you
only for the decisions that are yours.

## TL;DR

```
bin/setup                  # once: installs tooling, links the CLI and skills, creates config.json
# edit config.json         # your contact email and privacy policy URL
/play-publish              # in Claude Code, inside your Flutter app, in accept-edits mode
```

Sign in to Google once in the Chrome window it opens, accept the store text it writes, done. It finds your store
images (or asks where they are), builds and signs the app, fills in the Play Console and sends it for review.
Re-run it any time to continue where it stopped.

## Quick start (about 5 minutes)

1. Requirements: macOS or Linux, Python 3.9+, Flutter, JDK 17+, Google
   Chrome, [Claude Code](https://claude.com/claude-code).
2. Run `bin/setup`. It installs the browser tooling, puts `app-publishing` on your PATH (`~/.local/bin`), installs the
   skills into `~/.claude/skills` and creates `config.json`.
3. Edit `config.json`: your contact email and a privacy policy URL (see below).
4. Have your store images ready (icon, feature graphic, phone screenshots). Anywhere in the app works: it finds them or
   asks where they are (see below).
5. Open your Flutter app in Claude Code, switch to **accept edits** mode (Shift+Tab), and run `/play-publish`.
6. The first run opens a Chrome window: sign in to Google once. Read the store text it writes and accept it. That is
   the only question it asks.

Run `/play-publish` again at any time: it skips what is done and continues where it stopped.

## What it does

Signing key, release build, Play Console listing, policy forms (ads, data safety, target audience, content rating),
all countries, Production release with your app bundle, and sends it for review. Run
`app-publishing play status --project <app>` to see where an app stands.

## Config (`config.json`)

| Key                                      | Required | Meaning                                                                                                                                 |
|------------------------------------------|----------|-----------------------------------------------------------------------------------------------------------------------------------------|
| `store_contact.email`                    | yes      | Contact email shown on the listing and used for the content rating                                                                      |
| `privacy_policy_url_template`            | yes      | URL with `{app_name}` replaced by the app name                                                                                          |
| `certificate_owner`                      | no       | Signing certificate subject, default `CN=App Developer`                                                                                 |
| `store_contact.website`, `.phone`        | no       | Optional listing contact                                                                                                                |
| `admob_publisher_id`                     | no       | Warns if the app's AdMob ID belongs to another publisher                                                                                |
| `commit_signing_keys`                    | no       | Default `false`: the signing key is git-ignored so it is never committed. Set `true` only for a private repo you want the key stored in |
| `release_track`, `initial_release_notes` | no       | Default `production` and `Initial release.`                                                                                             |
| `assets`                                 | no       | Where the store images are, see below                                                                                                   |

Policy answers (ads, advertising ID, target ages, data safety) live in `defaults/`. They are legal declarations
about your app: **review `defaults/forms.json` and `defaults/data_safety_profiles.json` before publishing.**

## Store images

Required: app icon (512x512 PNG), feature graphic (1024x500 PNG), 2 to 8 phone screenshots (1080x1920 PNGs).
Optional: tablet screenshots (1600x2560 PNGs).

They can be anywhere. During `/play-publish`, if they are not in the default places below, it searches your app
for PNGs of the right sizes, suggests them and asks you to confirm or point to the files. Your answer is saved in
`<app>/.app-publishing.json` and reused. You can also set it yourself:

```
app-publishing play assets --project <app> --icon art/icon.png --feature-graphic art/banner.png --phone art/shots
```

or put `"assets": {"icon": ..., "feature_graphic": ..., "phone_screenshots": ..., "tablet_screenshots": ...}` in
`config.json` (all your apps) or `.app-publishing.json` (one app; wins over `config.json`). Paths are relative to
the app folder, or absolute.

Defaults: `android/play_store_icon.png`, `android/feature_graphic.png`,
`.maestro/screenshots/store_final/android-phone/`, `.maestro/screenshots/store_final/android-tablet/`.

## How it behaves

- **Token-light:** the orchestrator skill reads only CLI output, `facts.json` and, on failure, `last_failure.json`.
- **Self-healing:** transient Console/Chrome errors retry once automatically. Other failures get a diagnosis from
  the error screenshot and a repair of the recipe, up to three rounds, then a clear message with evidence.
- **Safe to re-run:** every phase checks the current state first. The AAB and signing key are verified before upload.
- **Learns:** repairs are logged in `playbooks/LEARNINGS.md` and read on later failures.

## Good to know

- Your Google login stays in a separate Chrome profile at `~/.app-publishing/chrome-profile`. Your everyday Chrome is
  never touched.
- Do not use auto mode: its classifier blocks the content rating and the production upload.
- The package name and the first upload key are permanent. The key is git-ignored by default: **back up**
  `android/app/key.jks` and `android/keystore.properties` yourself.
- Chrome is found automatically (macOS, Linux). Set `CHROME_PATH` if yours is elsewhere.
- Policy answers assume an ad-supported app when ads are detected and teens/adults as the audience. Change them in
  `defaults/` first if that is not true for your app.
- Console UI changes can break a recipe. The skill repairs it; if it cannot, you get the screenshot and the diagnosis.
- Scope: Flutter, Android, Google Play, English listing. Not covered: iOS, games, apps for children, other languages.

## Troubleshooting

| Message                             | Do this                                                                               |
|-------------------------------------|---------------------------------------------------------------------------------------|
| `app-publishing: command not found` | Add `~/.local/bin` to PATH, or rerun `bin/setup`                                      |
| `config.json ... missing`           | Fill the email and privacy URL in `config.json`                                       |
| `assets` needs a human              | Say where the images are (the skill asks), or run `app-publishing play assets --find` |
| Google session gone                 | `app-publishing play console login`, sign in, rerun                                   |
| Anything else                       | Run `/play-publish` again; read `runs/<package>/last_failure.json`                    |

Maintainer notes: [CLAUDE.md](CLAUDE.md). Tests: `python3 -m unittest discover -s tests -t .`

## License

MIT, see [LICENSE](LICENSE).
