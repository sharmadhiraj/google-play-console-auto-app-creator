# Play Console: create app (learned live, 2026-09-30)

Page: `https://play.google.com/console/u/0/developers/<developerId>/create-new-app`

Fields, in order:
1. App name (max 30 characters).
2. Package name, then the **Check availability** button (disabled while the name is invalid, for example a hyphen).
   - Available: `Package name available`.
   - Taken: `This package name is already in use. Use a different package name.`
   - The **Create app** button stays enabled either way, so the tool gates on the availability text itself.
3. Default language (button, default `English (United States) - en-US`).
4. App or game (radios), Free or paid (radios). A free app can never become paid.
5. After choosing Free, Console shows "You'll get automatic protection" (an installer check added to the app's code, with a **Turn off** link). On by default, the tool leaves it as is.
6. Declarations (two checkboxes, legal attestations): Developer Program Policies, US export laws. The tool ticks them only when run with `--confirm-package`.
7. **Create app**, then the URL becomes `.../developers/<id>/app/<appId>/...`.

Recovery: if the post-create wait is lost, a re-run sees the package as "already in use". The recipe then opens `.../app-list`, types the package into the search box, and adopts the single matching row's `/app/<appId>` link. The list is paginated (10 per page), so search rather than scan.



## Package ownership and upload keys (2026-10-08)

- A package id can be taken by another account and is then not visible in your app list. Changing the Android id means
  a new run folder, a new keystore and a new metadata approval.
- If an old package's listing is live, its upload key is the one to keep. Never upload a new key to it.
