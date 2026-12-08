// generate.js — ONE beat clip, generated in the VISITOR'S BROWSER.
//
// Shared module: the web page imports it (via the import map in index.html,
// which points "@gradio/client" at the SELF-HOSTED bundle in
// static/vendor/gradio-client.min.js - @gradio/client 2.9.0, no CDN needed)
// and the Node test harness imports the same file. It is NEVER imported by
// the server. The call goes from the visitor's own network straight to the
// public LTX-2.5 Space, so Hugging Face attributes the GPU time to the
// VISITOR (their IP / their anonymous share, ~2 GPU-min/day) - not to one
// shared server share. That is the whole point of v2.
//
// Verified against @gradio/client 2.9.0 (installed in /tmp/v2test) and the
// Space's own API schema (view_api, zero GPU cost):
//   /run params, in order: prompt, image_path, height, width, duration_s,
//   seed, decoder, auto_len, randomize_seed, do_enhance
//   returns: [video file, enhanced prompt, seed, length]
// RE-VERIFIED 2026-12-07 from the Space's LIVE /config
// (https://lightricks-ltx-2-5.hf.space/config, HTTP 200): the 2nd param is
// an `image` component labelled "Input image (optional -> image-to-video)"
// (type filepath, format webp, RGB), and the dataset is labelled
// "Examples - text-to-video and image-to-video". Passing a File/Blob as
// the 2nd param makes the run image-to-video: the picture is the FIRST
// FRAME, exactly like Google Flow's reference-image flow. The Space also
// has a `set_dims_from_image` step that derives width/height from the
// uploaded picture. Duration slider on the Space is 1.0-5.0s (step 0.5).
// MEASURED 2026-12-06: a 3s 512x512 beat costs 36 GPU-s (balance 67s -> 31s)
// and is admitted. A 5s 912x512 beat requests 150 GPU-s and is NEVER
// admitted under the ~120 GPU-s/day anonymous allowance - that is why v1's
// Scene 1 job (912x512, 5s beats) is stuck. Do not raise these defaults.
// Image-to-video at 512x512/3s costs the same class of GPU as text-to-video
// (same frames, same size); the exact I2V cost was not measured separately.

import { Client } from "@gradio/client";

export const SPACE = "Lightricks/LTX-2.5";
export const SPACE_ORIGIN = "https://lightricks-ltx-2-5.hf.space";
// Connect by full Space URL, NOT by space ID: with an ID the client first
// fetches https://huggingface.co/api/spaces/{id}/host, which browsers on
// restricted networks cannot reach (verified: the browser reaches
// *.hf.space fine, but huggingface.co fails). With a full hf.space URL the
// client skips the HF API lookup and talks to the Space directly.
const API = "/run";

export const DEFAULT_WIDTH = 512;
export const DEFAULT_HEIGHT = 512;
export const DEFAULT_DURATION = 3.0;
export const DEFAULT_SEED = 42;

let clientPromise = null;

/** Connect once per page session; the client is reused for all beats. */
export function getClient() {
  if (!clientPromise) clientPromise = Client.connect(SPACE_ORIGIN);
  return clientPromise;
}

function fileUrlOf(f) {
  if (!f) return null;
  if (typeof f === "string") return f;
  const u = f.url || f.data || f.path || null;
  if (!u) return null;
  if (u.startsWith("/")) return SPACE_ORIGIN + u;
  if (u.startsWith("http")) return u;
  return SPACE_ORIGIN + "/" + u.replace(/^\//, "");
}

/**
 * Video size for a reference picture. Longest side 512 (the proven size:
 * 3s at 512x512 costs 36 GPU-s and is admitted); the other side follows
 * the picture's aspect, rounded to a multiple of 64 (the Space rejects
 * sizes not divisible by 64) and never below 320. Square pictures stay
 * 512x512. The Space's own `set_dims_from_image` step does the same
 * thing on its side - these dims just have to agree with it.
 */
export function dimsForImage(naturalW, naturalH) {
  const w = Math.max(1, naturalW | 0);
  const h = Math.max(1, naturalH | 0);
  const round64 = (n) => Math.max(320, Math.round(n / 64) * 64);
  if (w >= h) return { width: 512, height: round64((512 * h) / w) };
  return { width: round64((512 * w) / h), height: 512 };
}

/**
 * Grab one frame of a video blob as a JPEG blob (the reference picture
 * for the next beat, or the first frame of a short clip the visitor
 * uploaded). Draws the frame to a canvas - no server, no GPU.
 */
export function extractFrame(videoBlob, timeSec = 0) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(videoBlob);
    const v = document.createElement("video");
    v.muted = true;
    v.playsInline = true;
    v.preload = "auto";
    const done = (err) => {
      URL.revokeObjectURL(url);
      if (err) reject(err);
      else {
        const c = document.createElement("canvas");
        c.width = v.videoWidth;
        c.height = v.videoHeight;
        c.getContext("2d").drawImage(v, 0, 0);
        c.toBlob(
          (b) => (b ? resolve(b) : reject(new Error("could not grab frame"))),
          "image/jpeg",
          0.92
        );
      }
    };
    v.onerror = () => done(new Error("could not read uploaded clip"));
    v.onloadedmetadata = () => {
      const t = Math.min(Math.max(timeSec, 0), Math.max(v.duration - 0.05, 0));
      v.currentTime = t;
    };
    v.onseeked = () => done(null);
    v.src = url;
  });
}

/**
 * Generate one beat. Returns { blob, url, filename, size }.
 * blob is the downloaded video (null when the browser could not fetch the
 * finished file itself, e.g. CORS - the caller then falls back to the
 * server-side /upload-url route, which downloads the finished file).
 * onStatus receives { stage, position, eta, message } while queued/running.
 * Throws on quota exhaustion or any other Space error.
 *
 * opts.image (File/Blob, optional): the reference picture - the FIRST
 * FRAME of the clip, Google Flow style. Pass null for text-to-video.
 * When the Space rejects non-square dims (it requires sizes divisible
 * by 64), the call is retried ONCE at 512x512 with the same picture.
 */
export async function generateBeat(prompt, opts = {}) {
  const {
    width = DEFAULT_WIDTH,
    height = DEFAULT_HEIGHT,
    duration = DEFAULT_DURATION,
    seed = DEFAULT_SEED,
    image = null,
    onStatus,
  } = opts;

  const app = await getClient();

  // One submit + full stream consume. Split out so a dimension rejection
  // can be retried once at 512x512 (re-assigning `job` inside a
  // `for await` would NOT switch the iterator being consumed).
  async function runOnce(w, h) {
    const job = app.submit(API, [
      prompt, image, h, w, duration, seed, "conv", false, false, false,
    ]);
    let resultData = null;
    let lastStatus = null;
    for await (const msg of job) {
      if (msg.type === "status") {
        lastStatus = msg;
        onStatus?.({
          stage: msg.stage,
          position: msg.position,
          eta: msg.eta,
          message: msg.message,
        });
        if (msg.stage === "error") {
          throw new Error(msg.message || "Space reported an error");
        }
      } else if (msg.type === "data") {
        resultData = msg.data;
      }
    }
    if (!resultData || !resultData.length) {
      // The stream ended with no video and no error stage (e.g. the Space
      // dropped the job when the quota ran out). Include the last status so
      // the real reason is visible instead of a bare "no video".
      throw new Error(
        "Space returned no video" +
          (lastStatus ? ` (last status: ${JSON.stringify(lastStatus)})` : "")
      );
    }
    return resultData;
  }

  let resultData;
  try {
    resultData = await runOnce(width, height);
  } catch (e) {
    // Dimension rejection happens before any GPU is spent: retry once at
    // the proven 512x512 with the same picture.
    if (
      image &&
      (width !== 512 || height !== 512) &&
      /divisible|dimension|size|64/i.test(String((e && e.message) || e))
    ) {
      resultData = await runOnce(512, 512);
    } else {
      throw e;
    }
  }
  const url = fileUrlOf(resultData[0]);
  if (!url) throw new Error("Space returned no file URL");

  try {
    const resp = await fetch(url);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const blob = await resp.blob();
    return { blob, url, filename: "beat.mp4", size: blob.size };
  } catch (e) {
    // Browser could not fetch the finished file (usually CORS). The caller
    // falls back to POSTing the URL to the server, which downloads it.
    return { blob: null, url, filename: "beat.mp4", size: 0, fetchError: String(e) };
  }
}

/** True when the error is HF telling us the visitor's daily share is gone. */
export function isQuotaError(err) {
  const m = String((err && err.message) || err || "");
  return /ZeroGPU|quota/i.test(m);
}
