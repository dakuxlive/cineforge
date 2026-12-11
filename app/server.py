"""ReelForge — FastAPI server.

Brand: ReelForge (Hassan renamed it 2026-12-11; NOT CineForge in any
user-facing text). The code directory / repo / Railway URL stay
cineforge — only the public name is ReelForge.

Routes:
  GET  /health                          {"status": "ok"} (no auth)
  POST /api/auth/register|login|logout  GET /api/auth/me
  GET  /api/credits  /api/credits/cost  POST /api/credits/buy
  GET  /api/credits/purchases
  GET  /api/admin/users  POST /api/admin/credits/grant
  GET  /api/admin/purchases  POST /api/admin/purchases/{id}/approve|reject
  CRUD /api/projects (+ detail with clips/ingredients/scenes)
  POST /api/projects/{id}/ingredients  GET ...  DELETE /api/ingredients/{id}
  POST /api/projects/{id}/uploads
  POST /api/projects/{id}/generate  GET /api/projects/{id}/jobs/{job_id}
  GET  /api/clips/{id}  POST /api/clips/{id}/reuse|favorite
  DELETE /api/clips/{id}
  POST /api/scenes  GET /api/scenes/{id}  GET /api/projects/{id}/scenes
  GET  /media/{kind}/{file}  (owning user only)

All /api/* routes except /api/auth/* and /health require login.
Engine display name: "Forge Standard". No Google branding or model
names anywhere. User-facing errors are Roman Urdu.
"""

import json
import os
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import (Cookie, Depends, FastAPI, File, Form, HTTPException,
                     Request, UploadFile)
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, credits, db, jobs

PKT = ZoneInfo("Asia/Karachi")
BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
ENGINE_NAME = "Forge Standard"
MAX_UPLOAD_MB = 10

app = FastAPI(title="ReelForge", version="3.0.0")


@app.middleware("http")
async def no_cache_frontend(request, call_next):
    """Force browsers to revalidate the SPA shell + static assets.

    Without this, browsers heuristically cache /static/app.js across
    deploys: after the v2->v3 rebuild, Hassan's phone (and our cloud
    browser) kept running the OLD CineForge JS against the new page
    and saw a blank/broken site even though the server was correct.
    no-cache still allows ETag 304s, so this is cheap."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


# ------------------------------------------------------------------ helpers
def err(code: str, message: str, status: int = 400):
    return JSONResponse(status_code=status,
                        content={"error": message, "code": code})


def _now():
    return credits.now_iso()


def _default_project_title() -> str:
    return datetime.now(PKT).strftime("%b %d - %H:%M")


def get_current_user(reelforge_session: str = Cookie(default=None)):
    user_id = auth.verify_session_cookie(reelforge_session)
    if not user_id:
        raise HTTPException(status_code=401,
                            detail="Login zaroori hai — pehle sign in karein")
    user = auth.get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=401,
                            detail="Session khatam ho gaya hai — dobara "
                                   "sign in karein")
    return user


def require_admin(user: dict = Depends(get_current_user)):
    if user["role"] != "admin":
        raise HTTPException(status_code=403,
                            detail="Ye kaam sirf admin kar sakta hai")
    return user


def _get_project(project_id: str, user_id: int):
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM projects WHERE id = ? AND user_id = ?",
            (project_id, user_id)).fetchone()
        return db.row_to_dict(row)
    finally:
        conn.close()


def _require_project(project_id: str, user: dict):
    proj = _get_project(project_id, user["id"])
    if not proj:
        raise HTTPException(status_code=404,
                            detail="Project nahi mila")
    return proj


def _image_dims(path: str):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
        capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        return None, None
    parts = out.stdout.strip().split(",")
    if len(parts) != 2:
        return None, None
    return int(parts[0]), int(parts[1])


def _validate_image_bytes(data: bytes):
    """Returns extension ('jpg'|'png'|'webp') or None if not an image."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


async def _save_upload(upload: UploadFile, dest_dir: Path, stem: str):
    """Validates + atomically saves an uploaded image. Returns
    (file_path, width, height, error_str)."""
    data = await upload.read()
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        return None, None, None, "File 10 MB se bara hai"
    ext = _validate_image_bytes(data)
    if not ext:
        return None, None, None, \
            "Sirf JPEG, PNG ya WebP tasveer upload karein"
    tmp = dest_dir / f".{stem}.tmp"
    final = dest_dir / f"{stem}.{ext}"
    tmp.write_bytes(data)
    os.replace(tmp, final)
    w, h = _image_dims(str(final))
    return str(final), w, h, None


# ------------------------------------------------------------------ startup
@app.on_event("startup")
def _startup():
    db.init_db()
    if auth.secret_is_default():
        print("[reelforge] WARNING: SECRET_KEY set nahi hai — default dev "
              "key istemal ho rahi hai. Railway par SECRET_KEY variable "
              "zaroor set karein.", flush=True)
    auth.seed_admins()
    jobs.reset_stuck_jobs()
    print("[reelforge] ReelForge server tayyar hai.", flush=True)


@app.get("/health")
def health():
    return {"status": "ok"}


# ------------------------------------------------------------------ auth
class AuthBody(BaseModel):
    username: str
    password: str


@app.post("/api/auth/register")
def register(body: AuthBody):
    user, error = auth.create_user(body.username, body.password)
    if error:
        return err("register_failed", error, 400)
    resp = JSONResponse(content={"username": user["username"],
                                 "role": user["role"]})
    resp.set_cookie(auth.COOKIE_NAME,
                    auth.make_session_cookie(user["id"]),
                    httponly=True, samesite="lax", max_age=auth.SESSION_TTL_S,
                    path="/")
    return resp


@app.post("/api/auth/login")
def login(body: AuthBody):
    user = auth.verify_password(body.username, body.password)
    if not user:
        return err("login_failed",
                   "Username ya password ghalat hai", 401)
    resp = JSONResponse(content={"username": user["username"],
                                 "role": user["role"]})
    resp.set_cookie(auth.COOKIE_NAME,
                    auth.make_session_cookie(user["id"]),
                    httponly=True, samesite="lax", max_age=auth.SESSION_TTL_S,
                    path="/")
    return resp


@app.post("/api/auth/logout")
def logout():
    resp = JSONResponse(content={"ok": True})
    resp.delete_cookie(auth.COOKIE_NAME, path="/")
    return resp


@app.get("/api/auth/me")
def me(user: dict = Depends(get_current_user)):
    summary = credits.get_credits_summary(user["id"], user["role"])
    return {
        "username": user["username"],
        "role": user["role"],
        "credits": summary["balance"],
        "daily_allowance": credits.DAILY_ALLOWANCE,
        "unlimited": summary["unlimited"],
    }


# ------------------------------------------------------------------ credits
@app.get("/api/credits")
def get_credits(user: dict = Depends(get_current_user)):
    return credits.get_credits_summary(user["id"], user["role"])


@app.get("/api/credits/cost")
def cost_preview(mode: str = "text", seconds: int = 8, outputs: int = 1,
                 user: dict = Depends(get_current_user)):
    if mode not in ("text", "frames", "ingredients"):
        return err("bad_request", "Mode text, frames ya ingredients ho", 400)
    if seconds not in (4, 8):
        return err("bad_request", "Seconds 4 ya 8 ho sakte hain", 400)
    if not 1 <= outputs <= 4:
        return err("bad_request", "Outputs 1 se 4 tak ho sakte hain", 400)
    return {"cost": credits.cost_for(seconds, outputs),
            "seconds": seconds, "outputs": outputs,
            "engine": ENGINE_NAME}


class BuyBody(BaseModel):
    amount: int
    contact: str = ""


@app.post("/api/credits/buy")
def buy_credits(body: BuyBody, user: dict = Depends(get_current_user)):
    if body.amount <= 0 or body.amount > 100000:
        return err("bad_request",
                   "Amount 1 se 100000 credits tak ho sakta hai", 400)
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                cur = conn.execute(
                    "INSERT INTO purchase_requests (user_id, amount,"
                    " contact, status, created_at) VALUES (?, ?, ?,"
                    " 'pending', ?)",
                    (user["id"], body.amount, body.contact[:200], _now()))
                req_id = cur.lastrowid
    finally:
        conn.close()
    return {"id": req_id, "amount": body.amount, "status": "pending",
            "message": "Request mil gayi hai — admin approve karega to "
                       "credits mil jayenge"}


@app.get("/api/credits/purchases")
def my_purchases(user: dict = Depends(get_current_user)):
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, amount, contact, status, created_at"
            " FROM purchase_requests WHERE user_id = ?"
            " ORDER BY id DESC",
            (user["id"],)).fetchall()
        return {"purchases": [db.row_to_dict(r) for r in rows]}
    finally:
        conn.close()


# ------------------------------------------------------------------ admin
@app.get("/api/admin/users")
def admin_users(admin: dict = Depends(require_admin)):
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT username, role, credits_balance, created_at"
            " FROM users ORDER BY created_at").fetchall()
        return {"users": [
            {"username": r["username"], "role": r["role"],
             "credits": r["credits_balance"],
             "created_at": r["created_at"]} for r in rows]}
    finally:
        conn.close()


class GrantBody(BaseModel):
    username: str
    amount: int


@app.post("/api/admin/credits/grant")
def admin_grant(body: GrantBody, admin: dict = Depends(require_admin)):
    if body.amount <= 0 or body.amount > 1000000:
        return err("bad_request", "Amount 1 se 1000000 tak ho sakta hai",
                   400)
    target = auth.get_user_by_username(body.username)
    if not target:
        return err("not_found", "Ye user nahi mila", 404)
    new_balance = credits.apply_delta(
        target["id"], body.amount, credits.REASON_ADMIN_GRANT,
        note=f"admin grant by {admin['username']}")
    return {"username": target["username"], "granted": body.amount,
            "balance": new_balance}


@app.get("/api/admin/purchases")
def admin_purchases(admin: dict = Depends(require_admin)):
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT pr.id, pr.user_id, u.username, pr.amount, pr.contact,"
            " pr.status, pr.created_at FROM purchase_requests pr"
            " JOIN users u ON u.id = pr.user_id"
            " ORDER BY pr.id DESC").fetchall()
        return {"purchases": [db.row_to_dict(r) for r in rows]}
    finally:
        conn.close()


def _set_purchase_status(req_id: int, status: str, grant: bool,
                         admin_username: str):
    """Approve (grant credits + mark approved) or reject, in ONE
    transaction so the ledger and the request can never disagree."""
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                row = conn.execute(
                    "SELECT * FROM purchase_requests WHERE id = ?",
                    (req_id,)).fetchone()
                if not row:
                    return None, "Request nahi mili"
                if row["status"] != "pending":
                    return None, "Ye request pehle se decide ho chuki hai"
                new_balance = None
                if grant:
                    bal = conn.execute(
                        "SELECT credits_balance FROM users WHERE id = ?",
                        (row["user_id"],)).fetchone()["credits_balance"]
                    new_balance = bal + row["amount"]
                    conn.execute(
                        "INSERT INTO ledger (user_id, delta, balance_after,"
                        " reason, ref_id, note, created_at)"
                        " VALUES (?, ?, ?, 'purchase', ?, ?, ?)",
                        (row["user_id"], row["amount"], new_balance,
                         f"purchase-{req_id}",
                         f"approved by {admin_username}", _now()))
                    conn.execute(
                        "UPDATE users SET credits_balance = ? WHERE id = ?",
                        (new_balance, row["user_id"]))
                conn.execute(
                    "UPDATE purchase_requests SET status = ? WHERE id = ?",
                    (status, req_id))
                return {"id": req_id, "status": status,
                        "amount": row["amount"],
                        "username": None,
                        "balance": new_balance}, None
    finally:
        conn.close()


@app.post("/api/admin/purchases/{req_id}/approve")
def admin_approve(req_id: int, admin: dict = Depends(require_admin)):
    result, error = _set_purchase_status(req_id, "approved", True,
                                         admin["username"])
    if error:
        return err("bad_request", error, 400)
    return result


@app.post("/api/admin/purchases/{req_id}/reject")
def admin_reject(req_id: int, admin: dict = Depends(require_admin)):
    result, error = _set_purchase_status(req_id, "rejected", False,
                                         admin["username"])
    if error:
        return err("bad_request", error, 400)
    return result


# ------------------------------------------------------------------ projects
class ProjectBody(BaseModel):
    title: str = ""


@app.get("/api/projects")
def list_projects(user: dict = Depends(get_current_user)):
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, title, created_at, updated_at FROM projects"
            " WHERE user_id = ? ORDER BY updated_at DESC",
            (user["id"],)).fetchall()
        return {"projects": [db.row_to_dict(r) for r in rows]}
    finally:
        conn.close()


@app.post("/api/projects")
def create_project(body: ProjectBody = None,
                   user: dict = Depends(get_current_user)):
    title = (body.title.strip() if body and body.title else
             _default_project_title())
    pid = uuid.uuid4().hex
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                conn.execute(
                    "INSERT INTO projects (id, user_id, title, created_at,"
                    " updated_at) VALUES (?, ?, ?, ?, ?)",
                    (pid, user["id"], title, _now(), _now()))
    finally:
        conn.close()
    return {"id": pid, "title": title}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str, user: dict = Depends(get_current_user)):
    proj = _require_project(project_id, user)
    conn = db.connect()
    try:
        clips = conn.execute(
            "SELECT id, title, prompt, mode, aspect, seconds, cost,"
            " favorite, file_path, thumb_path, created_at FROM clips"
            " WHERE project_id = ? AND deleted = 0 ORDER BY created_at",
            (project_id,)).fetchall()
        ings = conn.execute(
            "SELECT id, name, kind, description, image_path, created_at"
            " FROM ingredients WHERE project_id = ? ORDER BY created_at",
            (project_id,)).fetchall()
        uploads = conn.execute(
            "SELECT id, kind, file_path, width, height, created_at"
            " FROM assets WHERE project_id = ? ORDER BY created_at",
            (project_id,)).fetchall()
        scenes = conn.execute(
            "SELECT id, title, status, duration, created_at FROM scenes"
            " WHERE project_id = ? ORDER BY created_at",
            (project_id,)).fetchall()
        clip_list = []
        for r in clips:
            d = db.row_to_dict(r)
            d["url"] = f"/media/clips/{Path(d['file_path']).name}"
            d["thumb_url"] = (f"/media/thumbs/{Path(d['thumb_path']).name}"
                              if d.get("thumb_path") else None)
            del d["file_path"], d["thumb_path"]
            clip_list.append(d)
        ing_list = []
        for r in ings:
            d = db.row_to_dict(r)
            d["url"] = (f"/media/uploads/{Path(d['image_path']).name}"
                        if d.get("image_path") else None)
            del d["image_path"]
            ing_list.append(d)
        upload_list = []
        for r in uploads:
            d = db.row_to_dict(r)
            d["url"] = f"/media/uploads/{Path(d['file_path']).name}"
            del d["file_path"]
            upload_list.append(d)
        return {
            "project": db.row_to_dict(
                conn.execute("SELECT * FROM projects WHERE id = ?",
                             (project_id,)).fetchone()),
            "clips": clip_list,
            "ingredients": ing_list,
            "uploads": upload_list,
            "scenes": [db.row_to_dict(r) for r in scenes],
        }
    finally:
        conn.close()


@app.patch("/api/projects/{project_id}")
def rename_project(project_id: str, body: ProjectBody,
                   user: dict = Depends(get_current_user)):
    _require_project(project_id, user)
    title = (body.title or "").strip()
    if not title:
        return err("bad_request", "Title khaali nahi ho sakta", 400)
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                conn.execute(
                    "UPDATE projects SET title = ?, updated_at = ?"
                    " WHERE id = ?", (title, _now(), project_id))
    finally:
        conn.close()
    return {"id": project_id, "title": title}


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: str, user: dict = Depends(get_current_user)):
    _require_project(project_id, user)
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                file_rows = conn.execute(
                    "SELECT file_path FROM assets WHERE project_id = ?",
                    (project_id,)).fetchall()
                clip_rows = conn.execute(
                    "SELECT file_path, thumb_path FROM clips"
                    " WHERE project_id = ?", (project_id,)).fetchall()
                scene_rows = conn.execute(
                    "SELECT file_path FROM scenes WHERE project_id = ?",
                    (project_id,)).fetchall()
                conn.execute("DELETE FROM clip_versions WHERE clip_id IN"
                             " (SELECT id FROM clips WHERE project_id = ?)",
                             (project_id,))
                conn.execute("DELETE FROM clips WHERE project_id = ?",
                             (project_id,))
                conn.execute("DELETE FROM jobs WHERE project_id = ?",
                             (project_id,))
                conn.execute("DELETE FROM scenes WHERE project_id = ?",
                             (project_id,))
                conn.execute("DELETE FROM ingredients WHERE project_id = ?",
                             (project_id,))
                conn.execute("DELETE FROM assets WHERE project_id = ?",
                             (project_id,))
                conn.execute("DELETE FROM projects WHERE id = ?",
                             (project_id,))
    finally:
        conn.close()
    for rows, keys in ((file_rows, ("file_path",)),
                       (clip_rows, ("file_path", "thumb_path")),
                       (scene_rows, ("file_path",))):
        for r in rows:
            for k in keys:
                p = r[k]
                if p:
                    try:
                        Path(p).unlink(missing_ok=True)
                    except OSError:
                        pass
    return {"ok": True}


# ------------------------------------------------------------------ ingredients
@app.post("/api/projects/{project_id}/ingredients")
async def create_ingredient(
        project_id: str,
        name: str = Form(...),
        kind: str = Form("character"),
        description: str = Form(""),
        image: UploadFile = File(None),
        user: dict = Depends(get_current_user)):
    _require_project(project_id, user)
    name = (name or "").strip()
    if not name:
        return err("bad_request", "Ingredient ka naam zaroori hai", 400)
    if kind not in ("character", "object", "scene", "style"):
        return err("bad_request",
                   "Kind character, object, scene ya style ho", 400)
    image_path = None
    if image is not None and image.filename:
        stem = uuid.uuid4().hex
        image_path, _w, _h, img_err = await _save_upload(
            image, db.UPLOADS_DIR, stem)
        if img_err:
            return err("bad_request", img_err, 400)
    ing_id = uuid.uuid4().hex
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                conn.execute(
                    "INSERT INTO ingredients (id, project_id, user_id,"
                    " name, kind, description, image_path, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (ing_id, project_id, user["id"], name, kind,
                     description, image_path, _now()))
                conn.execute(
                    "UPDATE projects SET updated_at = ? WHERE id = ?",
                    (_now(), project_id))
    finally:
        conn.close()
    return {"id": ing_id, "name": name, "kind": kind,
            "description": description,
            "url": (f"/media/uploads/{Path(image_path).name}"
                    if image_path else None)}


@app.get("/api/projects/{project_id}/ingredients")
def list_ingredients(project_id: str,
                     user: dict = Depends(get_current_user)):
    _require_project(project_id, user)
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, name, kind, description, image_path, created_at"
            " FROM ingredients WHERE project_id = ? ORDER BY created_at",
            (project_id,)).fetchall()
        out = []
        for r in rows:
            d = db.row_to_dict(r)
            d["url"] = (f"/media/uploads/{Path(d['image_path']).name}"
                        if d.get("image_path") else None)
            del d["image_path"]
            out.append(d)
        return {"ingredients": out}
    finally:
        conn.close()


@app.delete("/api/ingredients/{ing_id}")
def delete_ingredient(ing_id: str, user: dict = Depends(get_current_user)):
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                row = conn.execute(
                    "SELECT * FROM ingredients WHERE id = ? AND user_id = ?",
                    (ing_id, user["id"])).fetchone()
                if not row:
                    return err("not_found", "Ingredient nahi mila", 404)
                conn.execute("DELETE FROM ingredients WHERE id = ?",
                             (ing_id,))
                if row["image_path"]:
                    try:
                        Path(row["image_path"]).unlink(missing_ok=True)
                    except OSError:
                        pass
    finally:
        conn.close()
    return {"ok": True}


# ------------------------------------------------------------------ uploads
@app.post("/api/projects/{project_id}/uploads")
async def upload_image(project_id: str, image: UploadFile = File(...),
                       user: dict = Depends(get_current_user)):
    _require_project(project_id, user)
    asset_id = uuid.uuid4().hex
    path, w, h, img_err = await _save_upload(image, db.UPLOADS_DIR,
                                             asset_id)
    if img_err:
        return err("bad_request", img_err, 400)
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                conn.execute(
                    "INSERT INTO assets (id, project_id, user_id, kind,"
                    " file_path, width, height, created_at)"
                    " VALUES (?, ?, ?, 'upload', ?, ?, ?, ?)",
                    (asset_id, project_id, user["id"], path, w, h,
                     _now()))
    finally:
        conn.close()
    return {"asset_id": asset_id,
            "url": f"/media/uploads/{Path(path).name}",
            "width": w, "height": h}


# ------------------------------------------------------------------ generate
class GenerateBody(BaseModel):
    prompt: str
    mode: str = "text"
    aspect: str = "16:9"
    seconds: int = 8
    outputs: int = 1
    start_image_id: str = ""
    end_image_id: str = ""
    ingredient_ids: list = []


@app.post("/api/projects/{project_id}/generate")
def generate(project_id: str, body: GenerateBody,
             user: dict = Depends(get_current_user)):
    _require_project(project_id, user)
    prompt = (body.prompt or "").strip()
    if not prompt:
        return err("bad_request", "Prompt khaali nahi ho sakta", 400)
    if body.mode not in ("text", "frames", "ingredients"):
        return err("bad_request", "Mode text, frames ya ingredients ho",
                   400)
    if body.aspect not in ("16:9", "9:16"):
        return err("bad_request", "Aspect 16:9 ya 9:16 ho sakta hai", 400)
    if body.seconds not in (4, 8):
        return err("bad_request", "Seconds 4 ya 8 ho sakte hain", 400)
    if not 1 <= body.outputs <= 4:
        return err("bad_request", "Outputs 1 se 4 tak ho sakte hain", 400)

    # Sanitize FIRST, via the engine agent's prompt module. If it is
    # missing, the server must NOT crash — 503 'engine not ready'.
    sanitize, load_err = jobs._load_sanitizer()
    if sanitize is None:
        return err("engine_not_ready",
                   "Engine abhi tayyar nahi hai — thodi der baad try "
                   "karein", 503)
    try:
        cleaned = sanitize(prompt)
    except Exception as e:
        return err("bad_request", str(e)[:300] or
                   "Prompt theek nahi hai", 400)
    # Engine contract: sanitize_prompt -> (clean_prompt, error_or_None)
    if isinstance(cleaned, tuple) and len(cleaned) == 2:
        prompt, san_err = cleaned
        if san_err:
            return err("bad_request", str(san_err)[:300], 400)
    elif isinstance(cleaned, dict):
        if cleaned.get("error"):
            return err("bad_request", str(cleaned["error"])[:300], 400)
        prompt = cleaned.get("prompt") or cleaned.get("cleaned") or prompt
    elif isinstance(cleaned, str):
        prompt = cleaned

    cost = credits.cost_for(body.seconds, body.outputs)
    if not credits.has_enough(user["id"], user["role"], cost):
        balance = credits.get_balance(user["id"])
        return JSONResponse(
            status_code=402,
            content={"error": "Credit khatam ho gaye hain",
                     "code": "out_of_credits", "balance": balance,
                     "cost": cost})

    job_id = uuid.uuid4().hex
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                conn.execute(
                    "INSERT INTO jobs (id, project_id, user_id, prompt,"
                    " mode, aspect, seconds, outputs, cost, status,"
                    " start_image_id, end_image_id, ingredient_ids,"
                    " created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?,"
                    " ?, ?, ?)",
                    (job_id, project_id, user["id"], prompt, body.mode,
                     body.aspect, body.seconds, body.outputs, cost,
                     body.start_image_id or None,
                     body.end_image_id or None,
                     json.dumps(body.ingredient_ids or []), _now(),
                     _now()))
                conn.execute(
                    "UPDATE projects SET updated_at = ? WHERE id = ?",
                    (_now(), project_id))
    finally:
        conn.close()
    jobs.submit_job(job_id)
    return JSONResponse(status_code=202,
                        content={"job_id": job_id, "cost": cost,
                                 "status": "queued",
                                 "engine": ENGINE_NAME})


@app.get("/api/projects/{project_id}/jobs/{job_id}")
def get_job(project_id: str, job_id: str,
            user: dict = Depends(get_current_user)):
    _require_project(project_id, user)
    conn = db.connect()
    try:
        job = conn.execute(
            "SELECT * FROM jobs WHERE id = ? AND project_id = ?",
            (job_id, project_id)).fetchone()
        if not job:
            return err("not_found", "Job nahi mila", 404)
        d = db.row_to_dict(job)
        d["clip_ids"] = json.loads(d.get("clip_ids") or "[]")
        d["ingredient_ids"] = json.loads(d.get("ingredient_ids") or "[]")
        clips = []
        for cid in d["clip_ids"]:
            c = conn.execute(
                "SELECT id, title, aspect, seconds, cost, favorite,"
                " created_at FROM clips WHERE id = ?",
                (cid,)).fetchone()
            if c:
                clips.append(db.row_to_dict(c))
        d["clips"] = clips
        return d
    finally:
        conn.close()


# ------------------------------------------------------------------ clips
@app.get("/api/clips/{clip_id}")
def get_clip(clip_id: str, user: dict = Depends(get_current_user)):
    conn = db.connect()
    try:
        clip = conn.execute(
            "SELECT * FROM clips WHERE id = ? AND user_id = ?"
            " AND deleted = 0",
            (clip_id, user["id"])).fetchone()
        if not clip:
            return err("not_found", "Clip nahi mili", 404)
        d = db.row_to_dict(clip)
        # History: same-prompt re-runs in this project + job siblings.
        sibs = conn.execute(
            "SELECT id, title, created_at FROM clips"
            " WHERE project_id = ? AND prompt = ? AND deleted = 0"
            " ORDER BY created_at",
            (d["project_id"], d["prompt"])).fetchall()
        d["history"] = [
            {"version": i + 1, "prompt": d["prompt"],
             "created_at": s["created_at"], "clip_id": s["id"]}
            for i, s in enumerate(sibs)]
        d["url"] = f"/media/clips/{Path(d['file_path']).name}"
        d["thumb_url"] = (f"/media/thumbs/{Path(d['thumb_path']).name}"
                          if d.get("thumb_path") else None)
        del d["file_path"]
        del d["thumb_path"]
        return d
    finally:
        conn.close()


@app.post("/api/clips/{clip_id}/reuse")
def reuse_clip(clip_id: str, user: dict = Depends(get_current_user)):
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT prompt FROM clips WHERE id = ? AND user_id = ?"
            " AND deleted = 0",
            (clip_id, user["id"])).fetchone()
        if not row:
            return err("not_found", "Clip nahi mili", 404)
        return {"prompt": row["prompt"]}
    finally:
        conn.close()


class FavoriteBody(BaseModel):
    favorite: bool


@app.post("/api/clips/{clip_id}/favorite")
def favorite_clip(clip_id: str, body: FavoriteBody,
                  user: dict = Depends(get_current_user)):
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                row = conn.execute(
                    "SELECT id FROM clips WHERE id = ? AND user_id = ?"
                    " AND deleted = 0",
                    (clip_id, user["id"])).fetchone()
                if not row:
                    return err("not_found", "Clip nahi mili", 404)
                conn.execute(
                    "UPDATE clips SET favorite = ? WHERE id = ?",
                    (1 if body.favorite else 0, clip_id))
    finally:
        conn.close()
    return {"id": clip_id, "favorite": body.favorite}


class ClipTitleBody(BaseModel):
    title: str


@app.patch("/api/clips/{clip_id}")
def rename_clip(clip_id: str, body: ClipTitleBody,
                user: dict = Depends(get_current_user)):
    """Rename a clip title. Only the owning user may rename."""
    title = (body.title or "").strip()
    if not title:
        return err("bad_request", "Title khaali nahi ho sakta", 400)
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                row = conn.execute(
                    "SELECT id, title, prompt, mode, aspect, seconds,"
                    " cost, favorite, created_at, project_id FROM clips"
                    " WHERE id = ? AND user_id = ? AND deleted = 0",
                    (clip_id, user["id"])).fetchone()
                if not row:
                    return err("not_found", "Clip nahi mili", 404)
                conn.execute("UPDATE clips SET title = ? WHERE id = ?",
                             (title, clip_id))
        d = db.row_to_dict(row)
        d["title"] = title
        return d
    finally:
        conn.close()


@app.get("/api/clips/{clip_id}/gif")
def clip_gif(clip_id: str, user: dict = Depends(get_current_user)):
    """Download the clip as an animated GIF (480px wide, 10 fps).
    Generated on demand with ffmpeg and cached under data/gifs/."""
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT file_path FROM clips WHERE id = ? AND user_id = ?"
            " AND deleted = 0",
            (clip_id, user["id"])).fetchone()
        if not row:
            return err("not_found", "Clip nahi mili", 404)
        video_path = row["file_path"]
    finally:
        conn.close()
    if not Path(video_path).exists():
        return err("not_found", "Clip ki file nahi mili", 404)
    db.GIFS_DIR.mkdir(parents=True, exist_ok=True)
    gif_path = db.GIFS_DIR / f"{clip_id}.gif"
    if not gif_path.exists():
        # Temp file MUST keep a .gif suffix: ffmpeg guesses the output
        # format from the extension, and ".tmp" has no format.
        tmp = str(gif_path) + ".tmp.gif"
        try:
            out = subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", video_path,
                 "-vf", "fps=10,scale=480:-1:flags=lanczos,"
                        "split[s0][s1];[s0]palettegen[p];"
                        "[s1][p]paletteuse",
                 "-loop", "0", tmp],
                capture_output=True, text=True, timeout=300)
            if out.returncode != 0 or not Path(tmp).exists():
                return err("failed",
                           "GIF ban nahi saki — dobara try karein", 500)
            os.replace(tmp, gif_path)
        except Exception:
            if Path(tmp).exists():
                os.unlink(tmp)
            return err("failed", "GIF ban nahi saki — dobara try karein",
                       500)
    return FileResponse(gif_path, media_type="image/gif",
                        filename=f"{clip_id}.gif")


@app.delete("/api/clips/{clip_id}")
def delete_clip(clip_id: str, user: dict = Depends(get_current_user)):
    """Move to bin: deleted=1, file kept 7 days (purged by a later
    cleanup run; the row stays so history is not lost)."""
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                row = conn.execute(
                    "SELECT id FROM clips WHERE id = ? AND user_id = ?"
                    " AND deleted = 0",
                    (clip_id, user["id"])).fetchone()
                if not row:
                    return err("not_found", "Clip nahi mili", 404)
                conn.execute(
                    "UPDATE clips SET deleted = 1, deleted_at = ?"
                    " WHERE id = ?", (_now(), clip_id))
    finally:
        conn.close()
    return {"ok": True, "deleted": True}


# ------------------------------------------------------------------ scenes
class SceneBody(BaseModel):
    project_id: str
    clip_ids: list
    title: str = ""


@app.post("/api/scenes")
def create_scene(body: SceneBody, user: dict = Depends(get_current_user)):
    _require_project(body.project_id, user)
    if not body.clip_ids or len(body.clip_ids) > 10:
        return err("bad_request",
                   "Scene mein 1 se 10 clips ho sakti hain", 400)
    conn = db.connect()
    try:
        ok = conn.execute(
            "SELECT COUNT(*) FROM clips WHERE id IN (%s)"
            " AND project_id = ? AND user_id = ? AND deleted = 0" % ",".join(
                "?" * len(body.clip_ids)),
            (*body.clip_ids, body.project_id,
             user["id"])).fetchone()[0]
    finally:
        conn.close()
    if ok != len(body.clip_ids):
        return err("bad_request",
                   "Kuch clips is project ki nahi hain", 400)
    scene_id = uuid.uuid4().hex
    title = (body.title or "").strip() or \
        f"Scene {datetime.now(PKT).strftime('%b %d - %H:%M')}"
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                conn.execute(
                    "INSERT INTO scenes (id, project_id, user_id, title,"
                    " clip_ids, status, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, 'queued', ?, ?)",
                    (scene_id, body.project_id, user["id"], title,
                     json.dumps(body.clip_ids), _now(), _now()))
    finally:
        conn.close()
    jobs.submit_scene(scene_id)
    return JSONResponse(status_code=202,
                        content={"scene_id": scene_id,
                                 "status": "queued"})


@app.get("/api/scenes/{scene_id}")
def get_scene(scene_id: str, user: dict = Depends(get_current_user)):
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM scenes WHERE id = ? AND user_id = ?",
            (scene_id, user["id"])).fetchone()
        if not row:
            return err("not_found", "Scene nahi mili", 404)
        d = db.row_to_dict(row)
        d["clip_ids"] = json.loads(d.get("clip_ids") or "[]")
        d["url"] = (f"/media/scenes/{Path(d['file_path']).name}"
                    if d.get("file_path") else None)
        del d["file_path"]
        return d
    finally:
        conn.close()


@app.get("/api/projects/{project_id}/scenes")
def list_scenes(project_id: str, user: dict = Depends(get_current_user)):
    _require_project(project_id, user)
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, title, status, duration, created_at FROM scenes"
            " WHERE project_id = ? ORDER BY created_at",
            (project_id,)).fetchall()
        return {"scenes": [db.row_to_dict(r) for r in rows]}
    finally:
        conn.close()


# ------------------------------------------------------------------ media
_MEDIA_DIRS = {"uploads": db.UPLOADS_DIR, "clips": db.CLIPS_DIR,
               "thumbs": db.THUMBS_DIR, "scenes": db.SCENES_DIR}


@app.get("/media/{kind}/{filename}")
def serve_media(kind: str, filename: str, request: Request):
    if kind not in _MEDIA_DIRS:
        raise HTTPException(status_code=404, detail="Not found")
    user_id = auth.verify_session_cookie(
        request.cookies.get(auth.COOKIE_NAME))
    if not user_id:
        raise HTTPException(status_code=401,
                            detail="Login zaroori hai")
    stem = Path(filename).stem
    conn = db.connect()
    try:
        if kind == "uploads":
            row = conn.execute(
                "SELECT user_id FROM assets WHERE id = ?",
                (stem,)).fetchone()
            if not row:
                # Ingredient reference images live in the uploads dir too.
                row = conn.execute(
                    "SELECT user_id FROM ingredients"
                    " WHERE image_path LIKE ?",
                    ("%/" + filename,)).fetchone()
        elif kind in ("clips", "thumbs"):
            row = conn.execute(
                "SELECT user_id FROM clips WHERE id = ?",
                (stem,)).fetchone()
        else:  # scenes
            row = conn.execute(
                "SELECT user_id FROM scenes WHERE id = ?",
                (stem,)).fetchone()
    finally:
        conn.close()
    if not row or row["user_id"] != user_id:
        raise HTTPException(status_code=403,
                            detail="Ye file aapki nahi hai")
    path = _MEDIA_DIRS[kind] / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="File nahi mili")
    media_type = ("video/mp4" if path.suffix == ".mp4"
                  else "image/jpeg" if path.suffix in (".jpg", ".jpeg")
                  else "image/png" if path.suffix == ".png"
                  else "image/webp")
    return FileResponse(path, media_type=media_type)


# ------------------------------------------------------------------ static / SPA
_FALLBACK_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>ReelForge</title>
<style>body{font-family:system-ui,sans-serif;background:#0b0b10;color:#f2f2f5;
display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0}
main{text-align:center;max-width:520px;padding:24px}
h1{font-size:40px;margin:0 0 8px}.tag{color:#9a9aad}</style></head>
<body><main><h1>ReelForge</h1>
<p class="tag">AI video studio — backend chal raha hai.</p>
<p>Front-end abhi ban raha hai. API: <code>/health</code> ·
<code>/api/auth/login</code> · <code>/api/credits</code></p>
</main></body></html>"""

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)),
              name="static")


@app.get("/", response_class=HTMLResponse)
def index():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return HTMLResponse(_FALLBACK_HTML)


@app.get("/{path:path}", response_class=HTMLResponse)
def spa_fallback(path: str):
    # API / media / health are matched above; anything else is the SPA.
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return HTMLResponse(_FALLBACK_HTML)
