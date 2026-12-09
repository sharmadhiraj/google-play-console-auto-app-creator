# Play Console: store listing (learned live, 2026-09-30)

Pages (per app): `.../app/<appId>/store-settings` and `.../app/<appId>/main-store-listing`.

## Store settings
- Section order matters: Edit buttons are index 0 = App category, index 1 = Store listing contact details (Manage tags is a separate button).
- Dialogs are `.pane.modal` panes (several exist in the DOM, only one has class `visible`). Select the pane with `filter(has_text=<dialog title>)`.
- Category: click the current value (`Not selected`) inside the modal, then pick the option (32 app categories, identical to the validator list). Page value element: `[debug-id=category-value]`.
- Contact: fields are `[role=group][aria-label=<label>] input` (Email address, Phone number, Website). `get_by_label` matches the wrapper div, not the input.
- After saving a dialog, wait for `.pane.modal.visible` to disappear. The previous dialog can still overlay the page and block the next Edit click. If it stays open, press Escape.
- There is also an External marketing toggle (Advertise my app outside of Google Play). The tool does not touch it.

## Main store listing
- Inputs by accessible name: `Name of the app` (prefilled from app creation), `Short description of the app`, `Full description of the app` (textarea).
- Buttons: Discard, Save as draft, Save. All are disabled until something changes.
- Without the graphic assets Console shows "Some languages have errors" and "To save, fix errors", and Save does nothing. Save as draft works.
- Asset slots (Add assets buttons, in order): 0 app icon (PNG or JPEG, up to 1 MB, 512x512), 1 feature graphic (up to 15 MB, 1024x500), 2 phone screenshots (2 to 8), 3 seven-inch tablet (up to 8), 4 ten-inch tablet (up to 8, sides 1080 to 7680 px), 5 and 6 other device types (4 to 8, not used). Also two YouTube URL fields.
## Uploading assets (works, verified)
1. Click a slot's Add assets. A side panel opens ("upload from your device") with Upload and Add from Drive buttons at the bottom. Use a tall viewport (1280x1300), otherwise the page's fixed bottom bar covers Upload.
2. Click Upload, which opens the native file chooser. Icon and feature graphic slots take one file, phone and tablet slots several.
3. Uploaded files land in the app's asset library and are auto-selected. Rows are `asset-list-row` elements whose text is "Selected asset ..." or "Deselected asset ...", preceded by an icon-font word. Wait until the selected count equals the number of files.
4. Click Add at the bottom of the panel. The thumbnails appear in the slot. Nothing is saved until Save.
5. Save (or Save as draft while assets are missing). After a reload the slot shows N images whose `alt` is the section label.
- The library keeps every upload, so re-uploading the same file adds duplicates. The tool avoids re-uploads via state and by checking how many images a slot already holds.
- Slot labels seen: App icon, Feature graphic, Phone screenshots, 7-inch tablet screenshots, 10-inch tablet screenshots, Desktop screenshots, Android XR screenshots.
- The 16-bit RGBA icon and the feature graphic with an alpha channel were accepted as they are.

## Main store listing wizard (since 2026-10-08)

- Page: `.../store-listings/default/edit`. Step 1 Assets, step 2 Review. Labels: App name, Short description, Full
  description. Buttons: Discard, Save as draft, Next. The Review step has the AI asset declaration (always "Don't label
  assets") and the only real Save. A draft leaves the release preview failing with "Add a full description to save".
- Tablet assets (7-inch and 10-inch) are collapsed: click "Show content: Tablet assets".
- Saved draft: wait until the page says "Your changes have been saved" or Save as draft is disabled and no longer
  "Submitting...". A fresh page keeps Save as draft enabled, so do not wait for it to disable.
- The short description is flagged when it reads like a price or promotion ("No ads", "Free").

## Tags (2026-10-19)

- "Manage tags" opens a `.pane.modal` titled "Manage tags": pick the pane by `has_text`, it does not always carry the
  `visible` class. Max 5 tags from a fixed list. Apply saves at once, no bottom-bar Save. Wait about 2 s before leaving.
- Verify by the "Selected tags:" footer (table rows only show the current search filter). Tag names can contain commas
  ("Clock, alarm & timer"): match known names first, do not split on commas. Game listings use a different tag list.

## Asset slots and library (redesigned 2026-12-03)

- Slot button is "Open asset library" (was "Add assets"), sits above the thumbnails, and the header reads "N of M
  assets". Slot labels match case-insensitively: a "Foldable Screenshots" block sits under Phone assets.
- Library rows no longer say "Selected asset": a selected row is `.list-row-container.highlighted`. Attach with the icon
  button "Attach to listing". Size text has no "px".
- Uploads are deduplicated by the library: a repeated file is not auto selected. Click the row tile (debug-id
  `tile-container`) or the trailing arrow, then Add. Phone and tablet files can share names at different sizes: match by
  name and pixel size. Rows too large for a slot show a block icon.
- Thumbnail `alt` is the file name until the listing is saved. Order in the DOM equals visual order. Console may scramble
  the order of library picks: read it back after upload and drag thumbnails (mouse down, small move, move, up) to fix it.
- The "Please help us improve Play Console" survey iframe covers the bottom right: hide it before clicking there.
- Contact dialog: after Save the dialog may stay open. Escape, then the dialog's Close button.
