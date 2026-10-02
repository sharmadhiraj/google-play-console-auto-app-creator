---
name: play-metadata
description: Generate Google Play store metadata (title, short description, full description, category) for the Flutter project in the current directory from its collected facts, validate it with the app-publishing checker, and get it approved. Use as step 4 of new Play app setup, after `app-publishing play facts`.
---

# Play Metadata

Goal: write `runs/<applicationId>/metadata.json` inside the `app-publishing` project for the Flutter app in the
current directory, then get it validated and approved. All checking is done by scripts. You only write the text.

`CLI=app-publishing` (on PATH after `bin/setup`; always pass `--project "<absolute app path>"`)

## Process

1. Run `$CLI play facts` from the Flutter project root. It prints the path of `facts.json`.
2. Read that `facts.json` and **nothing else about the app**. Do not explore the project's code. The facts file is
   the only source of truth, so every claim in the text must be traceable to it.
3. If the facts are too thin to write honest copy (no description, no screens, no captions), ask the user for one
   line about what the app does. Do not invent features.
4. Write `metadata.json` next to `facts.json` with exactly these keys:

   ```json
   {
     "language": "en-US",
     "type": "app",
     "category": "Auto & Vehicles",
     "title": "...",
     "short_description": "...",
     "full_description": "..."
   }
   ```

   `type` is `app` or `game`. `category` must be a valid Play category for that type (the checker lists them).
5. Run `$CLI play metadata check`. Fix every ERROR and reconsider each warning, then re-run until it passes.
6. Present the draft to the user in the chat: title, short description, full description, category and the
   check result, each clearly labelled with its character count.
7. Then ask with AskUserQuestion, with exactly two options: **Accept** and **Give feedback** (the user types
   feedback in Other). The question dialog can hide the chat text above it, so the full draft (title, short
   description, category, full description, character counts) must ALSO be inside the question: put it in the
   `preview` field of both options, and the title and short description in the question text.
   Because accepting also authorizes everything the pipeline then does on its own, the preview must end with an
   "On accept, the tool will automatically:" block: the exact package name from Gradle `applicationId` (permanent),
   app name, Free (can never become paid), automatic protection on, the two declarations (Developer Program
   Policies, US export laws) ticked on the user's behalf, the policy answers printed by `$CLI play console forms`,
   the content rating (All Other App Types, all No), all available countries, a Production release with the built
   AAB (its first upload permanently registers the upload key), and sending it to Google for review. Never treat
   silence, a later unrelated message or your own judgement as acceptance.
   - Feedback: apply it to `metadata.json`, re-run the check, present the full updated draft again, and ask again.
     Repeat as many rounds as needed. Say briefly what changed each round.
   - Accept: run `$CLI play metadata approve`. The flow moves forward only after this succeeds.

## Writing rules

- **Title** (max 30 chars): the app name from the facts, then at most a short descriptor that says what it does,
  for example `Pocket Chef: Easy Recipes`. No emoji, no ALL CAPS words, no prices or promo words.
- **Short description** (max 80 chars): one plain sentence of what the user gets. Lead with the main verb. No
  exclamation marks, no "free", "best", "new", "#1", "official", "update".
- **Full description** (max 4000 chars, aim for 1200 to 2000): plain text only, no HTML or Markdown.
  1. Opening paragraph: what the app is and who it is for (2 to 3 sentences).
  2. A short feature list with `- ` lines, one per real capability, derived from `screens` and
     `screenshot_captions`. Merge near-duplicates, skip internal screens (Settings, Info, Home) unless they carry a
     real feature.
  3. Closing paragraph: use cases in natural language. Add a one-line informational disclaimer when the app shows
     data people might act on (finance, health, medical, legal, safety, prices, specs).
- **ASO**: put the terms people would search for in the first 2 to 3 lines, in natural sentences. Never repeat a
  keyword unnaturally or list keywords.
- **Policy safe**: no claims about ratings, rankings, awards, user counts, accuracy or speed unless they are in the
  facts. No mention of Google Play, Android or other stores. Do not use third-party brand or trademark names in the
  title. Mention them in the body only when they are factual content of the app and needed to describe it.
- **Honest scope**: do not describe features that are not evidenced in the facts, and do not promise offline use,
  sync, accounts, notifications or data sources unless the facts show them (see `signals`, `permissions`).
- Match the app's own tone. Write in the reader's voice ("you"), keep sentences short, avoid filler words.

## Notes

- Approval is tied to the text and to the facts that matter for copy (app info, signals, screens, captions,
  README excerpt). If the text is edited after approval, or those facts change, the state becomes `edited` or
  `stale` and later steps refuse to use it, so re-run this skill.
- Language is `en-US` only for now.
