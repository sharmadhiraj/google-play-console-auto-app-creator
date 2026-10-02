# Play Console: App content declarations (mapped read-only, 2026-09-30)

Overview: `.../app/<appId>/app-content/overview` lists 10 declarations for a new app. "Start declaration" is text, not a button role: use `get_by_text("Start declaration", exact=True).nth(i)`.

| # | Declaration | URL suffix | Controls |
|---|---|---|---|
| 0 | Privacy policy | `privacy-policy` | text input "Privacy policy URL" |
| 1 | Ads | `ads-declaration` | radios "Yes, my app contains ads" / "No, my app does not contain ads"; Discard, Save |
| 2 | Sign in details (app access) | `testing-credentials` | radios Yes / No. Yes = some functionality needs sign in, payments, codes, PINs, biometrics or another device |
| 3 | Content ratings | `content-rating-overview` | IARC questionnaire flow (multi-step) |
| 4 | Target audience and content | `target-audience-content` | multi-step |
| 5 | Data safety | `data-privacy-security` | multi-step, large. CSV import may exist |
| 6 | Advertising ID | `ad-id-declaration` | radios No / Yes, then 7 purpose checkboxes. Required before releases targeting Android 13 |
| 7 | Government apps | `government-apps` | radios Yes / No (Yes adds link fields) |
| 8 | Financial features | `finance` | checkbox list, last option "My app doesn't provide any financial features" |
| 9 | Health apps | `health` | checkbox list, last option "My app does not have any health features" |

Answers come from `facts.signals` and `defaults/forms.json`, shown to the user once for approval per app.

## AdMob data disclosure (Google, Mobile Ads SDK, version 25.5.0 page)
Collected AND shared, purposes advertising, analytics and fraud prevention: IP address, user product interactions, diagnostic information, device and account identifiers (advertising ID collection is optional). All encrypted in transit (TLS). Users can reset or delete the advertising ID in Android settings. Source: developers.google.com/admob/android/privacy/play-data-disclosure. The mapping of these to the Play form's own data categories must be confirmed on the form before automating it.

## Learned while automating
- Multi-step wizards (financial, health, target audience, data safety) use Back / Save as draft / Next. Click Next until a real Save appears.
- Target audience for 13 and over is only two steps (age groups, then summary). Children add App details, Ads and Store presence steps that are NOT automated.
- Data safety: Export to CSV gives the template (782 rows, one per possible answer, columns: question ID, response ID, response value, requirement, label). Import from CSV: choose the file, click Import, then confirm a second "Import from CSV?" dialog. The import lands on wizard step 2 and Next stays disabled until "Can users login to your app with accounts created outside of the app?" is answered (CSV form: PSL_HAS_OUTSIDE_APP_ACCOUNTS false).
- Accessible names are often missing, so match option text with `get_by_text(...)`. When a matched element wraps its radios, select them through `(ancestor-or-self::*[.//input[@type='radio']][1]//input[@type='radio'])[N]` with parentheses.
- Default answers used for an ad-supported app (`defaults/`): data safety = collects yes, encrypted yes, device or other IDs only, purpose advertising, collected only, ephemeral, required, no accounts, no deletion route. Target ages 13-15, 16-17, 18 and over. Content rating: All Other App Types, all No.

## Content rating questionnaire (read, not automated)
Step 1 Category: email address, category (Game / Social or Communication / All Other App Types), tick the IARC terms. Step 2 Questionnaire, five sections unlocking in order, nine Yes/No questions: downloaded ratings-relevant content; users interact or exchange content; content not part of the download but accessible from the app; promoting or selling age-restricted items; sharing precise location with other users; purchasing digital goods; cash rewards, gift cards or transferable digital assets; web browser or search engine; primarily news or educational. Save unlocks Next, then Summary shows the ratings.
