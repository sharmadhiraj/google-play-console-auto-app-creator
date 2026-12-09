# Play Console: release (learned live, 2026-09-30)

Track pages: `.../app/<appId>/tracks/production` (also `internal-testing`). Wait on DOM readiness, not network idle.

- The track page has tabs Release dashboard / Releases / Countries / regions. Tabs are Material: `get_by_role("tab", name="Releases").first.click(force=True)`.
- "Create new release" is disabled while a draft exists (track summary shows "Draft release"). The draft appears under Releases as "Untitled release" with an "Edit release" link.
- Merely opening `.../tracks/<trackId>/releases/1/prepare` creates an empty draft. Do not explore it casually.
- The release form has App bundles (Upload / Add from library, hidden `input[type=file][accept='.aab']`, multiple), Release name (auto-filled from the bundle, for example "4 (2.0.0)"), Release notes textarea (`<en-US>...</en-US>`), and buttons Discard changes / Save as draft / Next. Step 2 is Preview and confirm.
- Playwright `set_files` fails for files over 50 MB on a CDP connection. Use a DevTools session and `DOM.setFileInputFiles` with the local path.
- Verified result after Save as draft: the bundle row shows version 4 (2.0.0), API levels 24+, target SDK 36, "Enhanced".
- Production also needs countries / regions before it can be rolled out (track summary showed 0 countries). Not handled yet: check this at the Preview and confirm step before "Send changes for review".

## After the upload (learned live)
- Dashboard "Create and publish a release" has 5 tasks: select countries and regions, create a release, preview and confirm, send for review, publish. Send stays disabled until the earlier ones are done.
- Countries / regions tab: "Add countries / regions" opens an inline editor with a "Select all rows" checkbox and Save. Verify with the track summary text "N countries / regions" (178 in one run).
- Preview and confirm shows "Ready to release", the bundle row and the release notes, with a single Save ("changes will be saved in Publishing overview").
- Publishing overview lists every pending change (11 in one run). The send button is labelled "Submit N changes for review". After it, the heading becomes "Changes in review" with a "Remove changes" link and a banner "Running quick checks for commonly found issues... changes will be sent for review as soon as checks complete".
- Managed publishing is off, so approval publishes the app automatically. A transient red toast "An unexpected error has occurred" appeared once and did not block anything.

## Replacing the build in a confirmed but unsent release (2026-11-19)

- Uploading a newer AAB to the draft ("Edit release") drops the old bundle and renames the release `<code> (<name>)`.
  Publishing overview keeps the old confirmed row until the draft goes through Next, "Preview and confirm", Save again.
- An app with ads off still ships the `com.google.android.gms.permission.AD_ID` permission from the Mobile Ads SDK.
  Declaring "No advertising ID" then blocks sending ("Incomplete advertising ID declaration") until the manifest removes
  it with `<uses-permission android:name="com.google.android.gms.permission.AD_ID" tools:node="remove"/>`.
- Hardcoded `versionCode` or `versionName` in `build.gradle` makes the upload disagree with the pubspec. Use
  `flutter.versionCode` and `flutter.versionName`, and never re-upload a version code Play already has.
