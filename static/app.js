// app.js — CineForge (Flow-style clip maker).
//
// THE MAKER (corrected spec, Hassan 2026-12-07 22:44 PKT): the home screen
// is ONE thing - upload a picture (or a short clip, whose first frame is
// used as the picture), write ONE prompt, press "Make my clip". The picture
// is the FIRST FRAME of the clip, exactly like Google Flow's reference
// image + prompt flow. No movie library, no pre-loaded films, no scenes
// list on the home screen.
//
// Flow: picture + prompt -> POST /api/clips (server validates the prompt
// with splitter.py and stores the picture; it NEVER calls Hugging Face)
// -> THE VISITOR'S BROWSER generates each 3s beat (generate.js,
// @gradio/client, straight to the LTX-2.5 Space, image-to-video) ->
// the browser uploads each finished beat to the server -> the server
// stitches the beats with FFmpeg into one clip. Longer clips (6/9/15s)
// are 2/3/5 beats: beat 1 starts from the uploaded picture, beats 2+
// continue from the LAST FRAME of the previous beat, so the motion stays
// coherent. The server never generates and spends no quota.

import {
  generateBeat,
  isQuotaError,
  dimsForImage,
  extractFrame,
} from "./generate.js";

let generatingJobId = null;

// Reference picture state (the visitor's upload, kept in the browser).
let refImageFile = null; // Blob/File: the picture itself, or the first frame of an uploaded clip
let refImageDims = { width: 512, height: 512 };
let refImageName = "";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ---------------------------------------------------------------- reference picture
async function imageDimsOf(blob) {
  const url = URL.createObjectURL(blob);
  try {
    const img = new Image();
    await new Promise((res, rej) => {
      img.onload = res;
      img.onerror = () => rej(new Error("could not read picture"));
      img.src = url;
    });
    return { w: img.naturalWidth, h: img.naturalHeight };
  } finally {
    URL.revokeObjectURL(url);
  }
}

function showPreview(url, isVideo, note) {
  $("preview").innerHTML =
    (isVideo
      ? `<video src="${url}" controls muted playsinline></video>`
      : `<img src="${url}" alt="reference picture">`) +
    (note ? `<div class="small" style="margin-top:6px">${esc(note)}</div>` : "");
}

async function handleRefFile(file) {
  const err = $("formErr");
  err.textContent = "";
  if (!file) return;
  try {
    if (file.type.startsWith("image/")) {
      refImageFile = file;
      refImageName = file.name;
      const { w, h } = await imageDimsOf(file);
      refImageDims = dimsForImage(w, h);
      showPreview(URL.createObjectURL(file), false, `Picture: ${file.name} (${w}x${h})`);
    } else if (file.type.startsWith("video/")) {
      // A short clip: its FIRST FRAME is the picture (Flow-style).
      const frame = await extractFrame(file, 0.1);
      refImageFile = new File([frame], "first-frame.jpg", { type: "image/jpeg" });
      refImageName = file.name + " (first frame)";
      const { w, h } = await imageDimsOf(refImageFile);
      refImageDims = dimsForImage(w, h);
      showPreview(URL.createObjectURL(refImageFile), false,
        `First frame of your clip: ${file.name} (the clip itself is not sent to the model - only its first frame)`);
    } else {
      err.textContent = "That file is not a picture or a video clip.";
      return;
    }
  } catch (e) {
    err.textContent = "Could not read that file: " + String((e && e.message) || e);
    refImageFile = null;
  }
}

// ---------------------------------------------------------------- generation (shared with scene jobs)
function setBeatLine(jobId, index, text) {
  const el = document.querySelector(`[data-beat-line="${jobId}-${index}"]`);
  if (el) el.textContent = text;
}

async function postBeatStatus(jobId, index, status, error = "") {
  await fetch(`/api/scenes/${jobId}/beats/${index}/status`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status, error }),
  });
}

async function uploadBeat(jobId, beat, gen) {
  // Preferred path: upload the blob the browser downloaded itself.
  if (gen.blob) {
    const fd = new FormData();
    fd.append("file", gen.blob, gen.filename);
    const r = await fetch(`/api/scenes/${jobId}/beats/${beat.index}/upload`, {
      method: "POST",
      body: fd,
    });
    if (r.ok) return await r.json();
    throw new Error("upload failed: HTTP " + r.status);
  }
  // Fallback: the browser could not fetch the finished file (e.g. CORS).
  // The server downloads the finished file - a plain download, zero GPU.
  const r = await fetch(`/api/scenes/${jobId}/beats/${beat.index}/upload-url`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url: gen.url }),
  });
  if (!r.ok) throw new Error("server download failed: HTTP " + r.status);
  return await r.json();
}

async function fetchBeatBlob(jobId, index) {
  const r = await fetch(`/api/beat/${jobId}/${index}`);
  if (!r.ok) throw new Error("could not fetch finished beat");
  return await r.blob();
}

/** Generate ONE beat with a reference picture. Returns { ok, quota, blob }.
 *  blob is the finished beat video (for the next beat's last frame, and for
 *  the result). Timings recorded like the scene flow. */
async function generateOneBeat(jobId, beat, image, dims, timings, onLine) {
  const t = { index: beat.index, start: Date.now(), events: [] };
  timings.push(t);
  const line = (txt) => onLine?.(beat.index, txt);
  line(`Beat ${beat.index}: generating in your browser…`);
  await postBeatStatus(jobId, beat.index, "generating");
  let gen;
  try {
    gen = await generateBeat(beat.prompt, {
      image,
      width: dims.width,
      height: dims.height,
      onStatus: (s) => {
        t.events.push({
          at: Math.round((Date.now() - t.start) / 100) / 10,
          stage: s.stage,
          position: s.position ?? null,
          eta: s.eta != null ? Math.round(s.eta) : null,
        });
        if (s.stage === "pending" && t.queueStart == null) t.queueStart = Date.now();
        if (s.stage === "generating" && t.genStart == null) t.genStart = Date.now();
        let txt = `Beat ${beat.index}: ${s.stage}`;
        if (s.stage === "pending" && s.position != null) txt += ` (queue #${s.position})`;
        if (s.eta != null) txt += ` — about ${Math.round(s.eta)}s left`;
        line(txt);
      },
    });
  } catch (e) {
    const msg = String((e && e.message) || e);
    t.end = Date.now();
    t.error = msg;
    await postBeatStatus(jobId, beat.index, "failed", msg);
    line(`Beat ${beat.index}: failed — ${msg}`);
    return { ok: false, quota: isQuotaError(e), blob: null };
  }
  t.genEnd = Date.now();
  line(`Beat ${beat.index}: uploading…`);
  await postBeatStatus(jobId, beat.index, "uploading");
  try {
    await uploadBeat(jobId, beat, gen);
    t.end = Date.now();
    line(`Beat ${beat.index}: done ✓`);
    // The blob for the next beat's last frame: the downloaded one, or
    // re-fetched from the server when the browser could not fetch it.
    let blob = gen.blob;
    if (!blob) blob = await fetchBeatBlob(jobId, beat.index);
    return { ok: true, quota: false, blob };
  } catch (e) {
    const msg = String((e && e.message) || e);
    t.end = Date.now();
    t.error = msg;
    await postBeatStatus(jobId, beat.index, "failed", msg);
    line(`Beat ${beat.index}: failed — ${msg}`);
    return { ok: false, quota: false, blob: gen.blob || null };
  }
}

// ---------------------------------------------------------------- clip flow
function clipLog(html) {
  const el = $("clipLog");
  const d = document.createElement("div");
  d.innerHTML = html;
  el.appendChild(d);
}

function clipResult(obj) {
  const el = $("clip-test-result");
  if (el) el.textContent = JSON.stringify(obj);
  if (obj.status === "DONE") document.title = `CLIP:DONE ${obj.job_id} ${obj.duration_s}s`;
  else if (obj.status === "PARTIAL")
    document.title = `CLIP:PARTIAL ${obj.job_id} ${obj.beats_done}/${obj.beats_total} beats`;
  else document.title = `CLIP:FAILED ${obj.error || "unknown"}`;
}

async function getRefImage(jobId) {
  if (refImageFile) return refImageFile;
  const r = await fetch(`/api/clips/${jobId}/ref-image`);
  if (!r.ok) throw new Error("reference picture is gone - upload it again");
  return await r.blob();
}

function beatTimings(timings) {
  return timings.map((t) => {
    const pendings = (t.events || []).filter((e) => e.stage === "pending");
    const lastPendingAt =
      pendings.length ? t.start + pendings[pendings.length - 1].at * 1000 : null;
    const genStartAt = t.genStart ?? lastPendingAt;
    return {
      index: t.index,
      queue_s:
        genStartAt != null ? Math.round((genStartAt - t.start) / 100) / 10 : null,
      gen_s:
        genStartAt != null && t.genEnd != null
          ? Math.round((t.genEnd - genStartAt) / 100) / 10
          : null,
      total_s: t.end != null ? Math.round((t.end - t.start) / 100) / 10 : null,
      error: t.error || null,
    };
  });
}

/** Generate every unfinished beat of a clip job, in order: beat 1 starts
 *  from the uploaded picture, each later beat continues from the LAST
 *  FRAME of the previous beat (so the motion stays coherent). Beats run
 *  one at a time - a beat cannot start until the previous one's last
 *  frame exists. When a beat fails for quota, no new beats are launched
 *  (the finished ones are kept; the visitor retries later). */
async function generateClip(jobId) {
  if (generatingJobId) return null;
  generatingJobId = jobId;
  const t0 = Date.now();
  const timings = [];
  let stoppedOnQuota = false;
  let result = null;
  try {
    const job = await (await fetch(`/api/scenes/${jobId}`)).json();
    const todo = job.beats.filter((b) => b.status !== "done");
    const total = job.beats.length;
    const setBar = () => {
      const done = job.beats.filter((b) => b.status === "done").length;
      $("clipBar").style.width = Math.round((100 * done) / total) + "%";
    };
    setBar();
    const onLine = (index, txt) => clipLog(esc(txt));
    let prevBlob = null;
    for (const beat of todo) {
      if (stoppedOnQuota) break;
      // Reference picture for this beat: the uploaded picture for beat 1,
      // the last frame of the previous beat after that.
      let image;
      if (beat.index === 1) {
        image = await getRefImage(jobId);
      } else {
        if (!prevBlob) prevBlob = await fetchBeatBlob(jobId, beat.index - 1);
        clipLog(`Beat ${beat.index}: taking the last frame of beat ${beat.index - 1} as the next picture…`);
        image = await extractFrame(prevBlob, 2.9);
      }
      const res = await generateOneBeat(jobId, beat, image, refImageDims, timings, onLine);
      setBar();
      if (res.ok) {
        prevBlob = res.blob;
      } else {
        if (res.quota) stoppedOnQuota = true;
        // A non-quota failure on one beat stops the clip (later beats
        // would continue from a missing frame); the finished beats stay.
        break;
      }
    }
    const after = await (await fetch(`/api/scenes/${jobId}`)).json();
    const done = after.beats.filter((b) => b.status === "done").length;
    if (done > 0) {
      clipLog("Joining the beats into your clip…");
      const r = await fetch(`/api/scenes/${jobId}/stitch`, { method: "POST" });
      if (!r.ok) {
        clipLog(`<span class="warn">Joining failed: ${esc(await r.text())}</span>`);
      }
    }
    const final = await (await fetch(`/api/scenes/${jobId}`)).json();
    window.__lastTimings = {
      wall_s: Math.round((Date.now() - t0) / 100) / 10,
      beats: beatTimings(timings),
      quotaStopped: stoppedOnQuota,
    };
    if (final.status === "done" && final.output) {
      result = {
        status: "DONE",
        job_id: jobId,
        duration_s: final.output.duration,
        width: final.output.width,
        height: final.output.height,
        audio: final.output.audio,
        beats: final.output.beats,
        file: final.output.file,
        timings: window.__lastTimings,
      };
    } else if (final.output) {
      result = {
        status: "PARTIAL",
        job_id: jobId,
        job_status: final.status,
        duration_s: final.output.duration,
        beats_done: done,
        beats_total: final.beats.length,
        file: final.output.file,
        timings: window.__lastTimings,
        error: stoppedOnQuota
          ? "Your free share ran out - the finished beats are kept, retry later and the clip resumes."
          : final.error || "some beats failed",
        beats: final.beats.map((b) => ({ index: b.index, status: b.status, error: b.error })),
      };
    } else {
      result = {
        status: "FAILED",
        job_id: jobId,
        job_status: final.status,
        error: stoppedOnQuota
          ? "Your free share ran out before the first beat finished - retry later, nothing is lost."
          : final.error || "no video was made",
        timings: window.__lastTimings,
        beats: final.beats.map((b) => ({ index: b.index, status: b.status, error: b.error })),
      };
    }
    return result;
  } finally {
    generatingJobId = null;
  }
}

function showClipResult(jobId, job) {
  const out = job.output;
  $("clipResult").style.display = "block";
  const v = $("resultVideo");
  v.src = `/api/download/${jobId}`;
  const dl = $("downloadLink");
  dl.href = `/api/download/${jobId}`;
  $("resultMeta").textContent =
    `${out.duration.toFixed(1)}s · ${out.width}x${out.height} · audio: ${out.audio ? "yes" : "no"} · ${out.beats} beat${out.beats > 1 ? "s" : ""}`;
  v.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

async function makeClip() {
  const err = $("formErr");
  err.textContent = "";
  if (!refImageFile) {
    err.textContent = "First upload a picture (or a short clip) above.";
    return;
  }
  const prompt = $("prompt").value.trim();
  if (!prompt) {
    err.textContent = "Write a prompt - say what happens in the clip.";
    return;
  }
  const length = parseInt($("length").value, 10);
  const btn = $("makeClipBtn");
  btn.disabled = true;
  $("progressCard").style.display = "block";
  $("clipLog").innerHTML = "";
  $("clipResult").style.display = "none";
  $("clipBar").style.width = "0%";
  clipLog(`Making a ${length}-second clip from your picture…`);
  try {
    const fd = new FormData();
    fd.append("prompt", prompt);
    fd.append("length", String(length));
    fd.append("image", refImageFile, refImageName || "picture.jpg");
    const r = await fetch("/api/clips", { method: "POST", body: fd });
    if (!r.ok) {
      let msg = "Could not make clip: ";
      try { msg += (await r.json()).detail; } catch { msg += await r.text(); }
      err.textContent = msg;
      btn.disabled = false;
      return;
    }
    const job = await r.json();
    clipLog(`Clip started (${job.beats.length} beat${job.beats.length > 1 ? "s" : ""}). Generating in your browser — no login, no credits, your own free share.`);
    const result = await generateClip(job.id);
    clipResult(result);
    if (result && (result.status === "DONE" || result.status === "PARTIAL")) {
      const final = await (await fetch(`/api/scenes/${job.id}`)).json();
      if (final.output) showClipResult(job.id, final);
      if (result.status === "PARTIAL") {
        clipLog(`<span class="warn">${esc(result.error || "Some beats are missing.")}</span>`);
        clipLog(`<button id="retryBtn">Retry the missing beats</button>`);
        $("retryBtn").addEventListener("click", async () => {
          $("retryBtn").disabled = true;
          const r2 = await generateClip(job.id);
          clipResult(r2);
          const f2 = await (await fetch(`/api/scenes/${job.id}`)).json();
          if (f2.output) showClipResult(job.id, f2);
        });
      } else {
        clipLog("Your clip is ready — watch it above, or download it.");
      }
    } else {
      clipLog(`<span class="warn">${esc((result && result.error) || "Clip failed.")}</span>`);
    }
  } catch (e) {
    err.textContent = "Could not make clip: " + String((e && e.message) || e);
    clipResult({ status: "FAILED", error: String((e && e.message) || e) });
  } finally {
    btn.disabled = false;
  }
}

// ---------------------------------------------------------------- scene jobs (kept for the test harness: ?job= / ?autotest)
// The home screen no longer shows scenes, but the engine still supports
// them so the automated tests keep working.
async function generateJob(jobId) {
  if (generatingJobId) return;
  generatingJobId = jobId;
  const t0 = Date.now();
  const timings = [];
  let stoppedOnQuota = false;
  try {
    const job = await (await fetch(`/api/scenes/${jobId}`)).json();
    const todo = job.beats.filter((b) => b.status !== "done");
    for (const beat of todo) {
      if (stoppedOnQuota) break;
      const res = await generateOneBeat(jobId, beat, null, { width: 512, height: 512 }, timings, () => {});
      if (res.quota) stoppedOnQuota = true;
      if (!res.ok) break;
    }
    const after = await (await fetch(`/api/scenes/${jobId}`)).json();
    const done = after.beats.filter((b) => b.status === "done").length;
    if (done > 0) {
      const r = await fetch(`/api/scenes/${jobId}/stitch`, { method: "POST" });
      if (!r.ok) console.warn("stitch failed:", await r.text());
    }
    window.__lastTimings = {
      wall_s: Math.round((Date.now() - t0) / 100) / 10,
      beats: beatTimings(timings),
      quotaStopped: stoppedOnQuota,
    };
  } finally {
    generatingJobId = null;
  }
}

window.__gen = (id) => generateJob(id);

// ---------------------------------------------------------------- engine status
async function loadEngine() {
  const r = await fetch("/api/engine");
  const q = await r.json();
  $("quota").innerHTML =
    `<b>Engine:</b> ${esc(q.engine)} &mdash; ${esc(q.space)}<br>` +
    `<b>Your free share:</b> ${esc(q.your_daily_share)}<br>` +
    `<span class="small">${esc(q.note)} Server generation calls so far: <b>${q.server_hf_generation_calls}</b> (it is always 0 - the server cannot generate).</span>`;
}

// ---------------------------------------------------------------- test modes
const AUTOTEST_SCENE = {
  title: "V2 Proof - Storm Castle",
  setting: "A massive stone castle beneath violent storm clouds at night, in the kingdom of Varendor.",
  beats: [
    { action: "Lightning splits the sky above the castle, soldiers run along the walls as red light spreads through cracks in the earth", dialogue: "" },
    { action: "A soldier on the wall turns, his face clearly visible to the camera in the rain, he raises his arm and steps back in fear as he looks at the mountains", dialogue: "The mountain is breaking!" },
    { action: "A second soldier runs along the wall toward the first, torchlight flickering, both men looking at the red cracks", dialogue: "The Crown is failing!" },
    { action: "The red cracks in the earth widen and glow brighter, soldiers stumble back from the wall edge", dialogue: "" },
    { action: "A tremendous bell swings and rings across the kingdom, soldiers keep running along the walls below the storm", dialogue: "" },
  ],
};

function autotestResult(obj) {
  const el = $("autotest-result");
  if (el) el.textContent = JSON.stringify(obj);
  if (obj.status === "DONE") document.title = `AUTOTEST:DONE ${obj.duration_s}s`;
  else if (obj.status === "PARTIAL")
    document.title = `AUTOTEST:PARTIAL ${obj.duration_s}s ${obj.beats_done}/${obj.beats_total} beats`;
  else document.title = `AUTOTEST:FAILED ${obj.error || "unknown"}`;
}

async function runAutotest() {
  try {
    const jobs = await (await fetch("/api/scenes")).json();
    let job = jobs.find((j) => j.title === AUTOTEST_SCENE.title && j.status !== "done");
    if (!job) {
      const r = await fetch("/api/scenes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(AUTOTEST_SCENE),
      });
      if (!r.ok) throw new Error("could not create test scene: " + (await r.text()));
      job = await r.json();
    }
    await generateJob(job.id);
    const after = await (await fetch(`/api/scenes/${job.id}`)).json();
    const doneBeats = after.beats.filter((b) => b.status === "done").length;
    const timings = window.__lastTimings || null;
    if (after.status === "done" && after.output) {
      autotestResult({ status: "DONE", job_id: job.id, duration_s: after.output.duration, width: after.output.width, height: after.output.height, audio: after.output.audio, beats: after.output.beats, file: after.output.file, timings });
    } else if (after.output) {
      autotestResult({ status: "PARTIAL", job_id: job.id, job_status: after.status, duration_s: after.output.duration, width: after.output.width, height: after.output.height, audio: after.output.audio, beats_done: doneBeats, beats_total: after.beats.length, file: after.output.file, timings, beats: after.beats.map((b) => ({ index: b.index, status: b.status, error: b.error })) });
    } else {
      autotestResult({ status: "FAILED", job_id: job.id, job_status: after.status, error: after.error || "no stitched output", timings, beats: after.beats.map((b) => ({ index: b.index, status: b.status, error: b.error })) });
    }
  } catch (e) {
    autotestResult({ status: "FAILED", error: String((e && e.message) || e) });
  }
}

async function runJobMode(jobId) {
  const report = (obj) => {
    const el = $("autotest-result");
    if (el) el.textContent = JSON.stringify(obj);
    document.title = `JOB:${obj.status} ${jobId}`;
  };
  try {
    await generateJob(jobId);
    const after = await (await fetch(`/api/scenes/${jobId}`)).json();
    const doneBeats = after.beats.filter((b) => b.status === "done").length;
    report({ status: after.status === "done" && after.output ? "DONE" : after.output ? "PARTIAL" : "FAILED", job_id: jobId, job_status: after.status, duration_s: after.output ? after.output.duration : null, beats_done: doneBeats, beats_total: after.beats.length, file: after.output ? after.output.file : null, timings: window.__lastTimings || null, beats: after.beats.map((b) => ({ index: b.index, status: b.status, error: b.error })) });
  } catch (e) {
    report({ status: "FAILED", job_id: jobId, error: String((e && e.message) || e) });
  }
}

// ---------------------------------------------------------------- boot
$("dropZone").addEventListener("click", () => $("refFile").click());
$("refFile").addEventListener("change", (e) => handleRefFile(e.target.files[0]));
$("dropZone").addEventListener("dragover", (e) => { e.preventDefault(); $("dropZone").classList.add("over"); });
$("dropZone").addEventListener("dragleave", () => $("dropZone").classList.remove("over"));
$("dropZone").addEventListener("drop", (e) => {
  e.preventDefault();
  $("dropZone").classList.remove("over");
  if (e.dataTransfer.files[0]) handleRefFile(e.dataTransfer.files[0]);
});
$("makeClipBtn").addEventListener("click", makeClip);
$("clearBtn").addEventListener("click", () => {
  refImageFile = null;
  $("refFile").value = "";
  $("prompt").value = "";
  $("preview").innerHTML = "";
  $("formErr").textContent = "";
  $("progressCard").style.display = "none";
});

loadEngine();

const params = new URLSearchParams(location.search);
if (params.has("smoke")) {
  // Import check only: proves the page's JS loads with no generation
  // and no quota spent.
  document.title = "SMOKE:OK generateBeat=" + typeof generateBeat;
  const el = $("clip-test-result");
  if (el) el.textContent = JSON.stringify({ status: "SMOKE_OK", generateBeat: typeof generateBeat });
} else if (params.has("job")) {
  runJobMode(params.get("job"));
} else if (params.has("autotest")) {
  runAutotest();
}
