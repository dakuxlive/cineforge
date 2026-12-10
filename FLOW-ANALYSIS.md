# Google Flow — UX / Feature Analysis for the CineForge Rebuild

Source: live exploration of flow.google.com, 2026-12-11 02:38–02:51 PKT, signed in as
DAKUxLIVE (dakuxlivedakuxlive@gmail.com). No video generated, no credits spent, no
settings changed. One empty project "Dec 11 - 02:38" (id 7ad412a7-e3ba-40f2-999e-48f0c0666d0a)
was created during exploration; it holds no assets. Viewport was narrow (~540px mobile
width), so desktop-only controls (Scenebuilder, camera position/motion, batch editing)
are documented from Google's own Flow Help pages, not observed in-app. Live generation
queue could not be observed (account had 0 credits).

## 0. What Flow is

Google's AI creative studio for video, images and custom tools. Tagline: "Make the
impossible, possible." Model families: Gemini Omni (Gemini 3 + Veo 3.1), Nano Banana
(image model), Veo 3.1. Positioned as Plan → Create → Refine. All generated content
carries an invisible SynthID watermark. Nav: Home (project list), New project, About,
Flow Music, Flow TV, Learn Flow, Help Centre, changelogs, Settings, account panel.

## 1. Home / Create screen

- Home: top bar ("Google Flow", ⋮ menu, account avatar), rotating hero carousel
  (3 banners, with dismiss), "Sort projects" (default "Last modified"), project list.
  Each project card: Open project, Edit project title, Delete project. Floating
  "+ New project" button bottom-centre.
- Project screen: title is a date-time stamp (e.g. "Dec 11 - 02:38") with rename.
  Top bar: back, title + rename, ⋮ More options, avatar. Main area: large empty
  black canvas ("Project is empty" / "Start generating"). Bottom-docked prompt bar
  ("Create" panel), in Ingredients mode:
  - Prompt text field, placeholder "Add a prompt and use @ to add Ingredients".
    Typing @ mentions ingredients by name (@name for a character, @me for avatar).
  - "Add ingredients" button → "Add assets to project" dialog: search box,
    category filter (All / Style / Images / Videos / Voices / Characters / Avatars /
    Uploads), "Upload media", "Add" (disabled until selection), "Close".
  - "Add media" button → menu: Upload (Upload image / Upload video), New collection,
    Create character (opens /project/<id>/character).
  - Settings summary pill: "Video · 720p · 8s [aspect] x1" → opens settings sheet.
  - "Generate" button (right end); when credits are 0 it is disabled with
    "Insufficient credits. You are out of Google Flow credits." and a banner above
    the prompt bar: "You're out of credits. Upgrade to get more credits and keep
    creating." (+ Upgrade link).
- NO separate camera panel in this viewport; NO explicit mode tabs. Mode is set by
  the settings panel's "Video type" (Frames vs Ingredients) and by what is attached
  (text only = Text to Video; first/last frame = Frames; ingredients = Ingredients).
- Character creation page (/project/<id>/character): "Create a character", one image
  slot ("Add image" — upload or generate a reference image), prompt box
  "Describe your character..." (e.g. "A young woman with long brown hair and a warm
  smile, wearing a denim jacket, standing in a sunlit garden"). "Generate" button,
  "Character generated with Nano Banana 3" note, "Try a sample" archetypes:
  The Eccentric, The Professional, The Wildcard, The Romantic, The Rebel,
  The Naturalist. Created characters become @-mentionable Ingredients.

## 2. Creation modes (step by step)

- A. Text to Video: new/open project → attach nothing → type natural-language prompt
  (Flow's example prompts are cinematic and include dialogue/voice direction, e.g.
  "Photorealistic cinematic video, 16:9. Emily Carter, a 30-year-old woman with
  shoulder-length chestnut hair and hazel eyes… sitting on a couch in a modern living
  room… She speaks in a direct natural American female voice, her lips moving…") →
  set aspect/model/length/outputs → Generate. Veo 3.1 - Lite: 4s/6s/8s; Omni Flash
  1.2: 3–10s; both aspect ratios.
- B. Frames to Video: settings → Video type = "Frames". Prompt bar shows two image
  slots "Start" and "End" + "Swap first and last frames". Either slot may be used
  alone ("First" / "First + Last" modes). Optional text prompt for the motion
  between frames → Generate. Clip starts on first frame, ends on last frame.
  Veo Lite: 4s/6s/8s; Omni: 3–10s. Web only.
- C. Ingredients to Video: Video type = "Ingredients" (default) → Add ingredients
  (characters, objects, scenes/styles, images, videos, voices, avatars) or Add media
  → upload / create character → reference with @ in the prompt (e.g. "@Emily Carter
  sits…"). Keeps the named character/object/scene consistent across generations.
  Veo Lite supports Ingredients only at 8s; Omni 3–10s. Mobile flow also offers
  "Animate images": select a photo → Animate → optional motion description.
- D. Video to Video (edit a clip): Omni Flash 1.2 ONLY; Veo Lite does NOT support it.
  From a clip: "Edit video" → describe the edit in text → model re-renders.
- E. Image generation (same prompt bar, Mode = Image): model Nano Banana 3, aspect
  16:9/9:16, "See every detail in 2K" (paid), "Thinking level — paid plans",
  outputs x1–x4. Panel showed "Generating will use 0 credits" for images.
- F. Post-generation / Scenebuilder (Help-documented, desktop only): open a clip →
  "Edit video" creates a new version saved in a "Stack" (clip detail has
  "Show/hide history", versions list thumbnails + ingredient + prompt + "Reuse
  prompt" / "Expand prompt"). "Scenebuilder": select video → Add to scene →
  generate next shot (up to 10 clips per scene, 8s each) → "Download scene" for one
  file. Camera controls (position/motion) and batch editing are desktop-only.
  "Extend" (Omni, subscribers only): extend a clip by 3–10s at the same resolution.

## 3. Models, costs, lengths, resolutions, aspect ratios

Settings sheet (from the "Video · 720p · 8s x1" pill): Mode (Image/Video toggle),
Video type (Frames/Ingredients), Aspect ratio (16:9 / 9:16 ONLY — no 1:1 or 4:3),
"Select model family" dropdown, Output count (x1/x2/x3/x4 — each output costs the
full per-clip price), footer "Generating will use N credits" + "Insufficient
credits" warning when balance is 0.

Model families offered to this free (no-subscription) account — only two:
- "Omni 1.2 Flash" — "Best for fast and low-cost generations. Also supports Video
  to Video." Resolution 360p/720p ("360p generates faster at lower resolution"),
  Length slider (8 sec shown), outputs x1–x4. Observed costs: 360p 8s x1 = 8 credits;
  720p 8s x1 = 24 credits. Help per-second table: 360p = 1 credit/sec (3–10s);
  720p = 3 credits/sec; subscribers to 15s (360p: 2 credits/sec for 11–15s; 720p:
  6 credits/sec for 11–15s). Exclusive Omni features: 360p at 1/3 the cost of 720p,
  custom voices, Video-to-Video editing, Extend.
- "Veo 3.1 - Lite" — panel shows NO duration/resolution rows on re-opening (fixed
  720p / 8s in the summary); observed cost 10 credits per 8s clip x1 (20 for x2).
  Help: 4s/6s/8s in 720p, both aspect ratios; Ultra subscribers pay 5 credits;
  "Lower Priority mode" (0 credits) for Ultra subscribers and family-plan managers.
  NOTE: on the very first settings opening, "Duration" (5s/8s) and "Resolution"
  (360p/720p/1080p) rows appeared, then never again. Treat 4s/6s/8s + 720p (Help)
  as authoritative.
- No "Veo 3.1 Fast" or "Veo 3.1 Quality" tier was offered; no "Quality" model in
  the picker — only Lite and Omni 1.2 Flash. "Veo 3.1 - Lite" is the model recorded
  on the Dec 10 clips' asset info.
- Image models (Help): Nano Banana 3, Nano Banana Pro (Ultra only; retiring
  22 Dec 2026), Nano Banana 2 Lite, Nano Banana 2.1.
- Resolution/aspect summary: video 360p (Omni only), 720p (both), 1080p/4K only as
  post-generation upscales for subscribers; aspect ratios 16:9 and 9:16 only.

## 4. Credits system

- Balance: account avatar → panel shows signed-in account, link "0 Google Flow
  credits" (opens Google One "Credit history" at one.google.com/ai/activity),
  "Your credits refresh daily at 11:22", "Visible watermarking" toggle (observed OFF).
  Create screen shows per-generation cost in the settings footer ("Generating will
  use 10 credits") + warning icon "Insufficient credits" at 0 + upgrade banner.
- Free allowance (Flow Help): 50 Google Flow credits/day, no paid plan. Refresh is
  triggered by the first generation (e.g. first gen 12 Aug 9:00 AM → next 50 credits
  13 Aug 9:00 AM). Unused daily credits do NOT roll over.
- Paid monthly credits (Google One, PKR for this region; USD on flow.google.com/about):
  Plus — PKR 1,400/mo (1-month free trial; ~$4.99/mo) — 400 GB storage, 200 monthly
  Flow credits; Pro — PKR 5,600/mo ($19.99/mo) — 5 TB, 1,000 monthly Flow credits,
  YouTube Premium Lite; Ultra — from PKR 27,900/mo ($99.99/mo; second tier $199.99/mo
  on About) — 20 TB, 10,000 monthly Flow credits, YouTube Premium Family. Annual
  billing saves 16%. Monthly credits arrive on the 1st; unused roll over 60 days and
  are used before next month's credits; forfeited on cancellation.
- Two credit pools: "Google Flow credits" (daily/monthly, Flow-only) and "AI credits"
  (Google One AI credits, shared across Gemini, Flow, Antigravity). If one pool is
  empty, Flow automatically uses the other. Pro/Ultra members can buy extra AI credits.
- Cost per clip (Help + observed): Veo 3.1 - Lite 10 credits (5 for Ultra); Omni
  1.2 Flash 360p 1 credit/sec, 720p 3 credits/sec; Nano Banana 3 images 0 credits.
  Extend (Omni, subscribers): 360p 1 credit/added second, 720p 3/added second.
  Upscale to 720p/1080p: 0 credits for 1–10s, 1 credit per extra second over 10s;
  Upscale to 4K (Ultra only): 50 credits flat for 1–10s, 5 credits per extra second.
- Observed history (one.google.com/ai/activity, 20 rows): every entry a debit of
  −10 or −20 (ten −10 debits on 10 Dec 2026; −20/−10 on 5 Dec; −20/−10 on 3 Oct;
  −10 on 23 Sep). No top-ups. This is the AI-credits ledger, not the Flow-credits
  ledger — it does not by itself prove a 100-credit day.
- When credits run out: Generate disabled with "Insufficient credits" + upgrade
  banner; nothing is queued. Failed generations are NOT charged (credits refunded
  if the tool fails). No in-app "buy credits" button — only "Upgrade" (Google One)
  and the credits link.
- Refresh: this account's panel said "Your credits refresh daily at 11:22"; at
  02:39 on 11 Dec the balance was still 0, consistent with a refresh anchored to the
  previous day's first-generation time.

## 5. Generation flow + library/history

- After Generate (Help + observed states): the video appears on the project's Assets
  page; generation continues even if you navigate away; open the project and tap the
  asset to see a finished video. Home offers "Continue generating videos from your
  last project." No progress bar/queue screen was observable with 0 credits.
- Clip detail / editor (observed on Dec 10 project, clip "Woman asking a question"):
  editable title, "Show asset info" (i), "More options" (⋮), "Show/hide history",
  "Finished editing" (✓). Player: Play/Pause, progress scrubber (observed clip
  showed 0:07 total — an "8s" generation produced a 7-second file), loop toggle,
  "Save frame", Mute, Fullscreen, Download. Below: "History" region — generation
  as a thumbnail card with "Ingredient" button, prompt (truncated, "Expand prompt"),
  "Reuse prompt".
- "Show asset info" popover: "Created on 10 Dec 2026", "Veo 3.1 - Lite", "16:9",
  "8s", "Resolution: 720p", full prompt (scrollable, Expand/Collapse), "Reuse prompt".
- Clip "More options" (⋮): "Favourite", "Share media", "Download media" (submenu:
  "270p Animated GIF", "720p Original size", "1080p Upscaled" — Upgrade/disabled,
  "4K Upscaled" — Upgrade/disabled), "Move to bin".
- Library/history: projects ARE the library. A project's Assets page shows clips as
  tiles (thumbnail, duration badge e.g. "0:08", title, info button); filter bar "All
  assets", sort "Recent, A–Z, Z–A, Duration". Dec 10 project held 8 generated videos
  + 2 uploaded images (chloe-carter.jpg, daniel.jpg). Home lists projects by
  last-modified with Edit-title / Delete. "Download project" disabled for empty project.
- Other destinations: "Flow Music", "Flow TV" in the global ⋮ menu. The Flow Agent
  (Help) plans and creates videos from a single prompt, asks clarifying questions,
  creates projects/videos, edits existing videos, reuses project assets; it has
  daily/monthly credit caps set in Flow settings; red stop button stops it.

## 6. Settings, pricing/upgrade, limits

- Global ⋮ menu (project screen): "Download project" (disabled when empty),
  "Product Help", "Flow Help Centre", "View all changelogs", "Flow Music", "Flow TV",
  "About Flow", "Learn Flow", "Send app feedback", "Report legal issue",
  "Privacy Notice".
- Account panel: signed-in account, credits link, daily refresh time, "Visible
  watermarking" toggle (OFF here), "Upgrade" button, "Manage subscription" link,
  "Sign out" (behind the panel's own ⋮).
- Limits/watermarks: all generated content carries invisible SynthID watermark
  (About footer). Separate "Visible watermarking" toggle (OFF). No commercial-use
  statement was shown on any page visited; commercial use must be decided from
  Google's Terms/Prohibited Use Policy, not assumed. Availability varies by country;
  some features (e.g. custom voices) are region-restricted. No explicit per-day
  generation-count limit beyond the credit balance.
- Help links used: support.google.com/flow/answer/16526234 (credits), /16353334
  (create videos), /16935718 (edit & build scenes), /16352836 (models & supported
  features), /17093911 (Flow Agent), support.google.com/googleone/answer/16287445
  (AI credits).

## 7. What our rebuild must COPY vs what is GOOGLE-ONLY

COPY (UX/feature parity — observable, no Google IP): Home project list (hero
carousel, sort by last modified, project cards with rename/delete, floating New
project); project screen layout (title = date-time, empty state "Start generating",
bottom-docked prompt bar); prompt bar composition (large prompt field with
@-mentions for ingredients, Add ingredients dialog with search + category filters
Style/Images/Videos/Voices/Characters/Avatars/Uploads, Add media with
upload/collection/create-character, settings summary pill, Generate button with
credit-cost label); settings sheet (Mode Image/Video, Video type Frames/Ingredients,
aspect ratio 16:9/9:16, model picker, output count x1–x4, "Generating will use N
credits" footer, disabled Generate + "Insufficient credits" state and upgrade
banner); Frames mode (Start/End slots + Swap button); Ingredients (reusable
character/object/scene assets, @-mentioning, character-creation form with reference
image + description + sample archetypes); clip detail/editor (editable title, player
with loop/mute/fullscreen/save-frame, asset-info popover with
model/aspect/length/resolution/creation date/full prompt, History/Stack of versions
with Reuse/Expand prompt, Favourite/Share/Download/Move-to-bin menu, download size
options incl. GIF); credit system UX (balance in account panel, daily refresh time,
per-generation cost shown before generating, credit-history ledger, paid tiers with
monthly credits and rollover rules); Scenebuilder (stitch ≤10 clips × 8s, download
one scene file) and Extend (add 3–10s) as flows.

GOOGLE-ONLY — CANNOT BE COPIED/EMBEDDED: the Veo 3.1 / Veo 3.1 - Lite video engine,
the Gemini Omni 1.2 Flash model, Nano Banana image models, Google's SynthID
watermarking, the Google One / Google AI credit billing and subscription system,
Google account sign-in, and the Flow Agent's Gemini-powered planning. Our rebuild
needs its own video-generation engine (or a licensed third-party video model) behind
the same screens, its own credit ledger/billing, its own watermarking, and its own
account system. Prompt wording, model names ("Veo", "Nano Banana", "Gemini Omni")
and Google branding must NOT be copied as if they were ours.

## 8. Open points / discrepancies (verify on desktop)

- Veo Lite duration/resolution picker appeared only on the first settings-panel
  opening; Help says 4s/6s/8s, 720p.
- An "8s" Veo Lite generation was stored as a 7-second file; actual clip lengths may
  be one second short of nominal.
- Dec 10 AI-credits ledger shows ten −10 debits in one day, exceeding the 50/day
  free Flow allowance — consistent with Flow drawing on the separate AI-credits pool,
  but the split was not visible in the UI.
- Live generation progress/queue UI, Scenebuilder and camera controls were not
  observable in this session (0 credits; narrow viewport; desktop-only per Help).
