# CineForge — Play Store Ready

**Status: READY TO SHOW HASSAN (APK) — NOT YET POSTED TO PLAY STORE.**
Built 2026-12-07. Nothing has been uploaded anywhere. No accounts were created.

## App identity

- **Name:** CineForge — Play Store listing: **"CineForge – AI Video Studio"**
- **One-liner:** "Realistic 15–30 second videos, free, no login."
- **Package name:** `com.dakuxlive.cineforge` (Hassan to confirm before first upload — a package name can never change after the first Play upload)
- **Version:** 1.0.0 (versionCode 1)
- **Type:** Trusted Web Activity (TWA) wrapping the Our Studio v2 web app
- **Target SDK:** 36 (Android 16) · **minSdk:** 24 (Android 7.0+) · **Orientation:** portrait

## Deliverables (built and verified 2026-12-07)

| File | Size | MD5 | Use |
|---|---|---|---|
| `twa/dist/CineForge-1.0.0.aab` | 1,214,981 bytes (~1.16 MB) | `59fad5255e8418b539e752cb1c311c8b` | **Play Store upload** |
| `twa/dist/CineForge-1.0.0.apk` | 1,144,541 bytes (~1.09 MB) | `e7f7b4d2c18a66d670680e983015e6cc` | **Hassan's phone test (sideload)** |

Originals live in `twa/app/` (`app-release-bundle.aab`, `app-release-signed.apk` — same files, same hashes).

**Verification (done with apksigner / aapt2 / keytool):**
- APK signature verifies: v2 + v3 schemes, 1 signer.
- Signing certificate SHA-256: `80:56:2C:DB:2E:68:E2:AF:5F:90:A1:0C:2D:A9:C1:04:BA:F0:AD:94:39:F4:85:6D:D0:95:E3:C4:70:E1:FD:FE` — matches the release keystore exactly.
- Certificate DN: `CN=CineForge, OU=Our Studio, O=DAKUxLIVE, C=PK`.
- `aapt2 dump badging`: package `com.dakuxlive.cineforge`, versionCode 1, versionName 1.0.0, targetSdk 36, label "CineForge – AI Video Studio", launcher activity `com.dakuxlive.cineforge.LauncherActivity` ("CineForge").
- AAB contains `base/dex/classes.dex` + resources, signed with the same certificate.
- The APK is **release-signed with the same key as the AAB** (not debug-signed): Hassan can sideload it now, and future updates from the Play Store will install over it cleanly.

## What was verified / fixed

- **v2 app still runs as-is:** started locally, `/health` → `{"status":"ok"}`, index serves (200), `/api/engine` → `server_hf_generation_calls: 0` (server makes zero Hugging Face calls — per-visitor browser-side generation, as designed). No redesign, only small fixes below.
- **Rebranded to CineForge:** title/header/one-liner in `static/index.html`; quota note corrected to the measured range (~10 beats admitted from one network in one day, rolling refill — LESSON #9, replacing the wrong "~3 beats/day" line).
- **PWA / TWA assets:** `static/manifest.json` (name "CineForge – AI Video Studio", icons 192/512 + maskable), brand icons generated in `static/icons/` (`icon-512.png`, `icon-192.png`, `icon-maskable-512.png`, `icon-maskable-192.png`, `favicon-32.png`, `feature-graphic-1024x500.png` — gold film reel on dark + CINEFORGE wordmark, viewed and verified clean), service worker `static/sw.js` (registered, served from `/sw.js`), `static/privacy.html` (Play Store privacy-policy URL — **contact email is a placeholder, see § Hassan-only**).
- **New routes verified live (all 200):** `/manifest.json`, `/privacy`, `/sw.js`, `/.well-known/assetlinks.json`.
- **assetlinks.json:** package `com.dakuxlive.cineforge` + the keystore SHA-256 above; served by the app so Chrome can verify the TWA once the site is live.
- **TWA project:** `twa/app/twa-manifest.json` + generated Android project (`twa/app/`, AGP 8.9.1, Gradle 8.11.1, compileSdk/targetSdk 36).
- **Keystore:** `twa/cineforge-release.keystore` (RSA 2048, alias `cineforge`, valid until 2054-04-24). Password in `twa/keystore-password.txt` (chmod 600 — **Hassan must save it; losing it means the app can never be updated**).
- **Fallback plan:** documented in `FALLBACK-REPORT.md` §6 (backends registry: LTX-2-3, CogVideoX-5B, LTX-distilled). **Not implemented** — it only helps when the shared pool has allowance; it does not create unlimited. No fake unlimited claim was put in the code.

### Build fixes (for future rebuilds — all inside `twa/build.sh`)

The first build here took 11 attempts; the fixes are baked into `twa/build.sh` so a rebuild is one command:
1. **Gradle wrapper download:** the wrapper's Java downloader cannot use the VM egress proxy (no pre-emptive proxy auth). Gradle 8.11.1 was downloaded once with curl into the wrapper dist dir — cached now.
2. **Daemon socket blocked:** the sandbox intercepts Java TCP sockets that use IPv6-mapped IPv4 (`::ffff:127.0.0.1`). Fix: `-Djava.net.preferIPv4Stack=true` via `JAVA_TOOL_OPTIONS` (Gradle drops this flag from `org.gradle.jvmargs`, so it must come from the environment).
3. **Proxy auth for Gradle:** Gradle's HttpClient waits for a 407, but the egress proxy answers an unauthenticated CONNECT with plain text. Fix: local relay `twa/proxy-relay.py` (127.0.0.1:18080, no auth for local clients) adds `Proxy-Authorization` upstream. Credentials are read from `$https_proxy` at runtime only, never stored. `build.sh` starts the relay if needed and stops nothing else.
4. **Dead repo:** the Bubblewrap template still lists `jcenter()` — its TLS endpoint is dead. Replaced with `mavenCentral()` in `twa/app/build.gradle` (both `buildscript` and `allprojects` blocks).
5. **Checksum trap:** `bubblewrap build` prompts to update the project if `manifest-checksum.txt` has a trailing newline (SHA-1 compare fails). The file is written with no trailing newline; `build.sh` keeps it correct.
6. **SDK gaps:** template needs API 36 + build-tools 36.1.0 (Bubblewrap's apksigner path) — installed in `twa/android-sdk/` (platforms android-34 + android-36; build-tools 34.0.0/35.0.0/36.0.0/36.1.0). `sdk/bin` symlinked to `cmdline-tools/latest/bin` (Bubblewrap's SDK validation requires a `bin/` dir at the SDK root). `/tmp` is only 512 MB — SDK zips must be unpacked under the workspace, never `/tmp`.
7. **Memory:** VM has ~876 MB free; `app/gradle.properties` sets `-Xmx768m`, `org.gradle.daemon=false`, `org.gradle.workers.max=1`.
8. **Flaky dependency fetch:** one Maven Central fetch failed once with a TLS handshake EOF and succeeded on retry — if a build fails on a single artifact, just re-run `build.sh` (downloads are cached).

**Rebuild:** `cd ~/workspace/video-tools/our-studio-v2/twa && ./build.sh` (re-verified 2026-12-07: exit 0, ~62 s warm).

## CORRECTED BUILD — Flow-style clip maker (2026-12-07, Hassan rejected v1)

Hassan rejected the first CineForge build: *"tumne saari movies utha ke
usmein daal di hain"* — he wants a clip-MAKER, not a movie library. His
corrected spec (2026-12-07 22:44 PKT): the moment the app opens, the
home screen must show upload a PICTURE or a SHORT CLIP + a PROMPT, and
it makes a video clip from them — the way Google Flow worked for us
(reference image + prompt → realistic clip). Free for everyone, no
credits, no login. NOT a library of movies.

### What changed

- **Home screen rebuilt** (`static/index.html`, `static/app.js`): the
  maker is front and centre — a drop zone for a picture or a short clip,
  a big prompt box, a length picker (3/6/9/15 s), "Make my clip". The
  old scene form, beats editor, "Load Scene 1 preset" button and the
  Scenes gallery are GONE from the home screen. The clip plays back on
  the page with a Download button when it is done.
- **Image-to-video verified from the Space's LIVE `/config`**
  (2026-12-07, HTTP 200): the LTX-2.5 `/run` endpoint's 2nd parameter
  is an `image` component labelled "Input image (optional →
  image-to-video)", and the Space's examples are labelled "text-to-video
  and image-to-video". The browser now passes the uploaded picture as
  that 2nd argument (`static/generate.js` — previously `null`).
  `dimsForImage()` derives the video size from the picture (longest side
  512, other side to the nearest multiple of 64, min 320); a dimension
  rejection is retried once at 512x512. `extractFrame()` grabs the last
  frame of a beat (continuation) or the first frame of an uploaded
  short clip.
- **Longer clips via beats:** 6/9/15 s clips are 2/3/5 beats of 3 s.
  Beat 1 starts from the uploaded picture; beats 2+ continue from the
  LAST FRAME of the previous beat, so the motion stays coherent. Beats
  run one at a time (a beat cannot start until the previous one's last
  frame exists), then the server stitches them — same proven
  upload/stitch/download routes as v2.
- **Server:** new `POST /api/clips` (multipart: prompt, length, picture;
  validates the prompt with `splitter.build_clip_prompt` — realism
  rules, no speech verbs, quoted dialogue stripped because LTX renders
  quotes as burned-in captions — and stores the picture) and
  `GET /api/clips/{id}/ref-image`. The old `/api/scenes` routes are
  untouched (the automated test harness still uses them); they are just
  not shown on the home screen any more.
- **No credits, no login anywhere** (Hassan, 2026-12-07 22:45 PKT, on
  top of the original brief): the visitor goes straight from picture +
  prompt to clip. Generation is still per-visitor browser-side against
  the anonymous ZeroGPU pool — the app never asks the visitor to log in
  and never shows a payment/credit screen. If an image-to-video route
  ever required a login, it was not to be used; LTX-2.5 anonymous is
  the route, as before.
- **Rebuilt APK/AAB** (below) with the same `twa/build.sh`. The APK is
  byte-identical to the first build (same MD5) — correct and expected:
  a TWA is only a launcher, the app itself is the website, so the
  corrected home screen comes from the site, not from the APK. The AAB
  changed by 2 bytes (new hash below).

### Verification (corrected build, 2026-12-07)

- `py_compile` clean (server, splitter, store, stitch); `node --check`
  clean (app.js, generate.js).
- Server up: `/health` ok, index 200, `/api/engine` →
  `server_hf_generation_calls: 0`.
- `POST /api/clips` with the Sheru reference picture + a prompt →
  200, job kind `clip`, 1 beat, realism-wrapped model prompt, picture
  stored. Validation: speech verb → 400, quoted-dialogue-only → 400,
  bad length → 400.
- Headless-Chrome smoke test (`?smoke`): **SMOKE:OK, generateBeat=function, zero console errors.**
- **Live image-to-video test** (`tests/i2v-test.mjs`, Sheru reference
  picture + prompt, 3 s): the full flow worked — page loaded, maker
  present, picture preview shown, clip job created, browser submitted
  to the Space — but the Space **dropped the job in 1.6 s ("Space
  returned no video", zero GPU spent)**. That is the known
  pool-exhaustion signature (same as the 15 hourly quota-check failures
  today), NOT a rejection of the picture: a bad image argument would
  come back as an error stage, and this drop had no error stage. So:
  the API path is verified from the live `/config`, the app flow is
  verified end-to-end up to Space admission, but **a live generated
  image-to-video clip could NOT be produced tonight because the free
  pool is empty** — retry the same test when the pool refills. The
  browser path DOES reach the Space (this test submitted a job), so the
  pool is genuinely empty right now, not unreachable.
- APK/AAB re-verified with apksigner/aapt2 (below).

### Corrected deliverables (rebuilt 2026-12-07 ~22:53 PKT)

| File | Size | MD5 | Use |
|---|---|---|---|
| `twa/dist/CineForge-1.0.0.aab` | 1,214,983 bytes (~1.16 MB) | `18c73b6f4ddbab854158450682fd977f` | **Play Store upload** |
| `twa/dist/CineForge-1.0.0.apk` | 1,144,541 bytes (~1.09 MB) | `e7f7b4d2c18a66d670680e983015e6cc` (unchanged — TWA launcher only) | **Hassan's phone test (sideload)** |

APK signature verifies (v2+v3 schemes, 1 signer), same certificate
SHA-256 `80:56:2C:DB:…:FD:FE` as the release keystore; package
`com.dakuxlive.cineforge`, versionCode 1, versionName 1.0.0,
targetSdk 36, minSdk 24.

### ~~Still the same caveat~~ — SUPERSEDED 2026-12-08 (see RAILWAY REBUILD below)

The APK used to point at `https://cineforge.onrender.com`, which was
**not live**. That is fixed: the site is live on Railway and the APK was
rebuilt for the Railway URL. The note below is kept for history only.

## Website deploy — still needed (not done here)

Per `~/workspace/video-tools/our-studio/PUBLISHING-PLAN.md` (Render free tier + UptimeRobot pinger, $0, no card):
1. Create the Render account on Hassan's DAKUxLIVE Gmail (Hassan's step — no accounts were created in this task).
2. Deploy the Docker web service from `our-studio-v2/` (Dockerfile, `0.0.0.0:$PORT`, `/health`). Get the real public URL (e.g. `https://cineforge-xxxx.onrender.com`).
3. Set up the UptimeRobot free pinger on `/health` so the free Render service stays awake.
4. **DONE 2026-12-08 via the Railway rebuild (see below)** — the
   placeholder URL `https://cineforge.onrender.com` was replaced with
   the live Railway URL in exactly these places, then the APK/AAB were
   rebuilt (Gradle build + manual signing, because Bubblewrap hangs on
   interactive prompts with no TTY):
   - `static/manifest.json` — `start_url` and `scope`
   - `twa/app/twa-manifest.json` — `host`, `startUrl`, `fullScopeUrl`, `webManifestUrl`, `iconUrl`, `maskableIconUrl` (icon URLs currently point at the local test server `http://127.0.0.1:8124/...` — they are only used at build time to bundle the icons; switch them to the live domain before the final rebuild)
   - `static/assetlinks.json` is served from the live domain automatically (`/.well-known/assetlinks.json`) — no edit needed, just confirm it returns 200 on the live site.
5. After deploy, verify on the live site: `/health`, `/manifest.json`, `/privacy`, `/.well-known/assetlinks.json` all return 200.

## ⚠️ Important caveat — SUPERSEDED 2026-12-08 (see RAILWAY REBUILD below)

**The old APK pointed at `https://cineforge.onrender.com`, which was not
live.** The rebuilt APK points at the live Railway URL and opens the
real site. Full-screen TWA mode (no Chrome URL bar) still needs the
live site to serve the updated `manifest.json` + verified
`assetlinks.json` — the updated manifest is local-only until it is
uploaded to GitHub and Railway redeploys (see RAILWAY REBUILD).

## Things only Hassan can provide

1. **APK test approval** — install `twa/dist/CineForge-1.0.0.apk` on his phone, check how the app looks. Nothing goes to Play Store before he says so.
2. **Package-name confirmation** — `com.dakuxlive.cineforge`. Confirm it is what he wants; it can never change after the first Play upload.
3. **Play Console access at upload time** — his developer account (already bought, $25 paid). Muse must not log into it alone; Hassan opens Play Console and Muse guides/uploads with him.
4. **Privacy-policy contact email** — `static/privacy.html` has a clearly-marked placeholder `[OWNER EMAIL — Hassan to fill in]`. Do not ship the listing with a placeholder.
5. **Keystore password safekeeping** — password is in `twa/keystore-password.txt` (chmod 600). Hassan must save it somewhere safe; losing it means the app can never be updated on Play Store.
6. **Screenshots (optional)** — the feature graphic is done; Play Store screenshots can be taken from the phone test, or Hassan can provide his own.
7. **Render account** — created on his DAKUxLIVE Gmail at deploy time (his step; access shared with Muse so Muse can keep updating it).
8. **App name — DONE.** Hassan left the name to Muse: **CineForge**. (Was the one missing item in the original brief.)

## Honest tension — flagged, not resolved

Hassan insists the site must promise **"UNLIMITED videos per day"** with no counting and no 24-hour wait. The measured reality (see `FALLBACK-REPORT.md`) is that free Hugging Face ZeroGPU quota is one shared per-network pool — about 10 beats/day/network, rolling refill — and no free no-login route gives true per-person unlimited. The site copy carries Hassan's "unlimited" promise as he instructed; the code comments and docs stay honest about the free quota. Muse did not resolve this tension alone; it is Hassan's call how the public promise is worded.

## Other open items (not blockers for the APK/AAB)

- **Scene 1 clean video (beats 2–3)** is still pending on Hugging Face quota (job `697912340541`, beats 1/4/5 done). The hourly quota-check cron is still running; this does not block the app.
- **No Hugging Face token was created** (token wiring into v2 is a separate later step, needs Hassan's go-ahead).
- **No accounts created, nothing uploaded, no logins touched** in this task.
- Test server (v2 on 127.0.0.1:8124) and the proxy relay were stopped after the build. Rebuild with `./build.sh` restarts the relay as needed.

## File inventory

- Report: `~/workspace/video-tools/our-studio-v2/PLAY-STORE-READY.md` (this file)
- AAB: `~/workspace/video-tools/our-studio-v2/twa/dist/CineForge-1.0.0.aab`
- APK: `~/workspace/video-tools/our-studio-v2/twa/dist/CineForge-1.0.0.apk`
- Build originals: `~/workspace/video-tools/our-studio-v2/twa/app/app-release-bundle.aab`, `app-release-signed.apk`
- TWA manifest: `~/workspace/video-tools/our-studio-v2/twa/app/twa-manifest.json`
- Keystore: `~/workspace/video-tools/our-studio-v2/twa/cineforge-release.keystore` (+ `keystore-password.txt`, chmod 600)
- Rebuild script: `~/workspace/video-tools/our-studio-v2/twa/build.sh` · Proxy relay: `~/workspace/video-tools/our-studio-v2/twa/proxy-relay.py`
- Android SDK: `~/workspace/video-tools/our-studio-v2/twa/android-sdk/` · Bubblewrap CLI: `~/workspace/video-tools/our-studio-v2/twa/node_modules/@bubblewrap/cli`
- Build logs: `~/workspace/video-tools/our-studio-v2/twa/build-attempt7.log` … `build-attempt11.log` (attempt 11 = success), `build-script-test.log`

## RAILWAY REBUILD — APK for the live Railway URL (2026-12-08, Hassan waiting)

Render blocked the deploy (2026-12-08 12:36 PKT: "Add a card to create web
services" — no card added, no service created). The site went live on
Railway instead: https://cineforge-production-24e57e1a.up.railway.app/
(`/health` → `{"status":"ok"}`, verified). The old APK pointed at
`https://cineforge.onrender.com` (not live), so the APK/AAB were rebuilt
for the Railway URL. Same package `com.dakuxlive.cineforge`, same version
name 1.0.0, same release keystore/certificate.

| File | Size | MD5 | Use |
|---|---|---|---|
| `twa/dist/CineForge-1.0.0.aab` | 1,215,118 bytes | `021f1490daa1fba3f6ea6437415d9a66` | **Play Store upload** |
| `twa/dist/CineForge-1.0.0.apk` | 1,144,541 bytes | `47066773eec24ccf160518bb5524a191` | **Hassan's phone test (sideload)** |

Verification (2026-12-08): apksigner verify — Verifies, v2+v3 schemes,
1 signer, cert SHA-256 `80:56:2C:DB:…:FD:FE` (matches the release
keystore). `aapt2 dump badging`: package `com.dakuxlive.cineforge`,
versionCode **2**, versionName 1.0.0, targetSdk 36, minSdk 24, label
"CineForge – AI Video Studio". Signed APK's `resources.arsc` contains
only the Railway host/launch URL/web-manifest URL/asset-links site —
zero `onrender.com` strings. AAB signed with jarsigner (same cert
`CN=CineForge, OU=Our Studio, O=DAKUxLIVE, C=PK`).

Files changed for the Railway URL (upload these to GitHub so the live
site + future builds match the APK):
- `static/manifest.json` — `scope` + `start_url` →
  `https://cineforge-production-24e57e1a.up.railway.app/`
- `twa/app/twa-manifest.json` — `host`, `fullScopeUrl`, `webManifestUrl`,
  `iconUrl`, `maskableIconUrl` → Railway domain; `appVersionCode` 1 → 2
- `twa/app/app/src/main/res/values/strings.xml` — asset-links `site` →
  Railway URL (Digital Asset Links, needed for full-screen TWA mode)
- `twa/app/app/build.gradle` — generated `hostName`/`webManifestUrl`/
  `fullScopeUrl` → Railway; `versionCode` 1 → 2 (applied by Bubblewrap
  update; see below)
- `twa/app/manifest-checksum.txt` — re-synced to the current manifest
  SHA-1 (no trailing newline)
- `twa/build.sh` — `JAVA_HOME` now `$HOME/workspace/jdk17` (see below)

**versionCode 2, not 1:** Bubblewrap's update step bumped it when the
manifest changed. That is the correct behaviour for an update — an APK
with versionCode 1 would not install over the Dec 7 APK (versionCode 1)
on Hassan's phone; versionCode 2 installs cleanly over it. Version name
is still 1.0.0. First Play upload has not happened yet, so 2 as the
first Play versionCode is fine.

**Build problems hit during this rebuild (all fixed, for next time):**
1. The system JDK was gone (`/usr/lib/jvm/` did not exist — VM restart
   wiped it). Installed Temurin 17.0.21.1 into `~/workspace/jdk17`
   (193 MB tarball kept at `~/workspace/jdk17.tar.gz`) and pointed
   `build.sh` at it, so the build survives restarts.
2. `bubblewrap build` and `bubblewrap update` are INTERACTIVE: build
   asks "There are changes in twa-manifest.json. Would you like to apply
   them to the project before building? (Y/n)" and update asks for a new
   versionName. With no TTY both hang forever (a parent build hung
   ~25 min, an update hung ~5 min — both killed). The checksum file
   alone does NOT stop the prompt: the update step had rewritten
   `twa-manifest.json` (iconUrl back to `http://127.0.0.1:8124/...`),
   so the checksum no longer matched. Fix used here: sync the manifest
   + checksum by hand, let Gradle build the unsigned APK/AAB, then sign
   manually (below) instead of through Bubblewrap.
3. Gradle daemon holds the build's stdio pipes open after the build
   finishes, so Bubblewrap never sees its child exit. The Gradle build
   itself succeeded (unsigned APK + AAB at 08:40 UTC) while Bubblewrap
   sat idle. Killing the idle daemon did not unstick it.
4. `apksigner`/`zipalign` need `java` on PATH — set
   `PATH="$HOME/workspace/jdk17/bin:$PATH"` before calling them.
5. Manual signing (what actually produced the files above):
   `zipalign -f -p 4` → `apksigner sign` (keystore, alias `cineforge`)
   for the APK; `jarsigner -sigalg SHA256withRSA -digestalg SHA-256`
   for the AAB. Password read from `keystore-password.txt` at runtime
   only, never printed or stored elsewhere.

**Still open after this rebuild (NOT done here):**
- The LIVE site still serves the OLD `manifest.json`
  (`scope`/`start_url` = `https://cineforge.onrender.com/`) because the
  updated `static/manifest.json` is only local — it was never pushed to
  GitHub (SSH blocked) and Railway has not redeployed. Upload
  `static/manifest.json` to the repo and redeploy Railway, otherwise
  the site's web manifest disagrees with the APK's scope and full-screen
  TWA verification may not activate. Same for `twa-manifest.json` (not
  in the GitHub repo — `twa/` was never uploaded).
- `static/privacy.html` contact email is STILL a placeholder — do not
  ship the Play listing with it.
- Railway auto-deploy showed "Could not load branches" — a redeploy
  may need to be triggered manually from the Railway dashboard.
