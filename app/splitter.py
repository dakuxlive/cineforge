"""Scene splitter + realism-enforcing prompt templates.

REALISM IS THE TOP PRIORITY. Every clip must look like photorealistic
live-action cinema: characters visibly MOVING (walking, turning, gesturing,
fighting) in the same shot as the dialogue, natural human movement, dialogue
that sounds like real people talking. Never a still image, never a slideshow
or Ken Burns zoom pretending to be video, never half or cropped faces, never
a character filmed from behind with no visible face - the main character's
face must always be clearly visible to the camera.

These rules are baked into the prompt builder so no beat can be generated
without them. The builder refuses beats that break the rules (too many
dialogue lines, no visible action, or a beat that is only a static shot).
"""

import re

# Wrapped around every beat prompt. The model only sees this text.
REALISM_PREFIX = (
    "Photorealistic live-action cinema, realistic natural human movement, "
    "characters visibly moving and acting in the same shot, full visible "
    "characters, the main character's face clearly visible to the camera, "
    "facing the camera or in clear three-quarter view, never filmed from "
    "behind, no back-of-head shots, no cropped or half faces, no still "
    "image, no slideshow, cinematic lighting, realistic motion, "
    "human-like cinematography: camera at eye level with the characters, "
    "on the action side of the scene, framing the characters the way a "
    "human director would, smooth motivated camera movement that follows "
    "the action (slow pan or tracking shot), no spinning, no shaky "
    "handheld, no random tilt, no top-down or confusing angles, "
)
REALISM_SUFFIX = (
    " Camera moves naturally with the action. No text, no subtitles, "
    "no captions, no watermark on screen."
)

MAX_BEATS_PER_SCENE = 6
MAX_DIALOGUE_LINES_PER_BEAT = 1
# A 3s beat can naturally speak ~8 words at most (was 12 for 4-5s beats).
MAX_DIALOGUE_WORDS = 8

# LTX renders a character's SPEECH as a burned-in on-screen caption - even
# gibberish ("Sevenodor") when NO dialogue line is in the prompt. Measured
# 2026-12-06: proof beat 2 with "shouts in fear" in the action got a
# burned-in caption in every frame, although the prompt contained no
# dialogue and said "No text, no subtitles, no captions"; beats with no
# speech verb in the action stayed clean. So an action must describe
# VISIBLE physical movement only - never that a character speaks, shouts,
# screams or yells. The spoken line lives in the dialogue field only.
SPEECH_VERBS = ("shout", "shouts", "shouted", "shouting", "say", "says",
                "said", "saying", "scream", "screams", "screamed",
                "screaming", "yell", "yells", "yelled", "yelling",
                "cry out", "cries out", "call out", "calls out")


class BeatError(ValueError):
    pass


def build_beat_prompt(setting: str, action: str, dialogue: str = "") -> str:
    """Build one beat prompt. One action + at most one SHORT dialogue line.

    Raises BeatError if the beat breaks the realism rules.
    """
    setting = (setting or "").strip()
    action = (action or "").strip()
    dialogue = (dialogue or "").strip().strip('"').strip()
    if not action:
        raise BeatError("Every beat needs a visible action (someone moving/doing).")
    if len(action) < 12:
        raise BeatError("Beat action is too vague - say who moves and how.")
    low = action.lower()
    for verb in SPEECH_VERBS:
        if re.search(r"\b" + re.escape(verb) + r"\b", low):
            raise BeatError(
                f"Action says a character '{verb}' - LTX renders speech as "
                "a burned-in on-screen caption (even gibberish). Describe "
                "the visible physical reaction instead (e.g. 'raises his "
                "arm and steps back in fear'), and keep the spoken line in "
                "the dialogue field only.")
    if dialogue:
        words = dialogue.split()
        if len(words) > MAX_DIALOGUE_WORDS:
            raise BeatError(
                f"Dialogue line too long ({len(words)} words, max "
                f"{MAX_DIALOGUE_WORDS}): a 3s beat cannot speak it naturally. "
                "Split it across beats.")
        if '"' in dialogue:
            raise BeatError("Dialogue must not contain quotes.")
    parts = [REALISM_PREFIX]
    if setting:
        parts.append(setting.rstrip(".") + ". ")
    parts.append(action.rstrip(".") + ". ")
    # NOTE (2026-12-06, measured): do NOT put the quoted dialogue line in the
    # model prompt. LTX-2.5 renders a quoted line as a BURNED-IN on-screen
    # caption (and misspells/changes it: "The moutain braking!", "The Crown
    # is falling!") - which breaks Hassan's no-on-screen-text rule. The
    # dialogue stays in the job record (shown in the UI) but is never sent
    # to the model. LTX gives ambient audio, not lip-synced speech, so the
    # quoted line buys no spoken dialogue - only the caption. The action
    # itself already says the character shouts/speaks.
    parts.append(REALISM_SUFFIX)
    return "".join(parts)


def _strip_quoted_spans(text: str) -> tuple:
    """Remove \"...\" spans from a prompt and say what was dropped.

    Measured 2026-12-06: LTX-2.5 renders any quoted line as a BURNED-IN
    on-screen caption (misspelled, e.g. "The moutain braking!") - even
    when the prompt says "no text". A clip prompt is free-form, so a
    visitor WILL write dialogue in quotes; we drop those spans from the
    model prompt (the spoken words are never lip-synced anyway - LTX
    gives ambient audio only) and tell the visitor what was dropped,
    instead of silently captioning their video.
    """
    dropped = re.findall(r'"[^"]*"', text)
    cleaned = re.sub(r'"[^"]*"', " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned, dropped


def _check_speech_verbs(action: str) -> None:
    """Same lesson as beats: an action must never say a character speaks,
    shouts, screams or yells - LTX visualises the speech as a burned-in
    caption ("Sevenodor", measured 2026-12-06) even with no dialogue in
    the prompt. Describe the visible physical reaction instead."""
    low = action.lower()
    for verb in SPEECH_VERBS:
        if re.search(r"\b" + re.escape(verb) + r"\b", low):
            raise BeatError(
                f"Prompt says a character '{verb}' - LTX renders speech as "
                "a burned-in on-screen caption (even gibberish). Describe "
                "the visible physical reaction instead (e.g. 'raises his "
                "arm and steps back in fear'), and do not write spoken "
                "words in quotes - the free engine gives ambient sound, "
                "not lip-synced dialogue.")


# Clip lengths offered in the maker (seconds -> 3s beats). A 3s beat at
# 512x512 costs 36 GPU-s (measured 2026-12-06); a 15s clip is 5 beats.
CLIP_LENGTHS = {3: 1, 6: 2, 9: 3, 15: 5}


def build_clip_prompt(prompt: str) -> tuple:
    """Build one clip prompt from the visitor's free-form prompt.

    Returns (model_prompt, dropped_quotes): the prompt the model sees,
    plus any \"...\" spans that were stripped from it (so the UI can say
    so honestly). Raises BeatError when the prompt breaks the realism
    rules (empty, or a speech verb in it).
    """
    prompt = (prompt or "").strip()
    if not prompt:
        raise BeatError("Write a prompt - say what happens in the clip.")
    if len(prompt) < 12:
        raise BeatError("Prompt is too vague - say who moves and how.")
    cleaned, dropped = _strip_quoted_spans(prompt)
    if not cleaned:
        raise BeatError("Prompt was only quoted dialogue - say what the "
                        "characters DO on screen (the free engine gives "
                        "ambient sound, not lip-synced speech).")
    _check_speech_verbs(cleaned)
    model_prompt = REALISM_PREFIX + cleaned.rstrip(".") + ". " + REALISM_SUFFIX
    return model_prompt, dropped


def clip_beats(prompt: str, length_s: int) -> list:
    """Validate a clip request and return its beats.

    One prompt drives every beat (the same words, the same world); beats
    2+ continue from the last frame of the previous beat, so the motion
    stays coherent across the whole clip. Returns beat dicts in the same
    shape as split_scene() so the existing upload/stitch/download routes
    work unchanged.
    """
    if length_s not in CLIP_LENGTHS:
        raise BeatError(f"Clip length must be one of {sorted(CLIP_LENGTHS)}s.")
    model_prompt, _dropped = build_clip_prompt(prompt)
    n = CLIP_LENGTHS[length_s]
    return [{
        "index": i,
        "action": prompt.strip(),
        "dialogue": "",
        "prompt": model_prompt,
    } for i in range(1, n + 1)]


def split_scene(scene: dict) -> list:
    """Validate a scene and return its beat prompts.

    scene = {"title": str, "setting": str,
             "beats": [{"action": str, "dialogue": str (optional)}]}
    Returns a list of {"index": n, "action":..., "dialogue":..., "prompt":...}.
    """
    title = (scene.get("title") or "").strip()
    setting = (scene.get("setting") or "").strip()
    beats = scene.get("beats") or []
    if not title:
        raise BeatError("Scene needs a title.")
    if not beats:
        raise BeatError("Scene needs at least one beat.")
    if len(beats) > MAX_BEATS_PER_SCENE:
        raise BeatError(
            f"Scene has {len(beats)} beats (max {MAX_BEATS_PER_SCENE}). "
            "A scene is 15-18s: 5-6 beats of 3s each.")
    out = []
    for i, b in enumerate(beats, start=1):
        prompt = build_beat_prompt(setting, b.get("action", ""),
                                   b.get("dialogue", ""))
        out.append({
            "index": i,
            "action": b.get("action", "").strip(),
            "dialogue": (b.get("dialogue", "") or "").strip(),
            "prompt": prompt,
        })
    return out


# Preset: Scene 1 of THE CROWN OF ASHEN STARS (from STORY.md).
# 25s in the story -> 4 beats x 5s = 20s of video.
SCENE1_PRESET = {
    "title": "Scene 1 - The Last Light",
    "setting": ("The kingdom of Varendor at night. A massive stone castle "
                "beneath violent storm clouds."),
    "beats": [
        {"action": ("Lightning illuminates the distant mountains, a deep "
                    "explosion shakes the castle, red light spreads through "
                    "cracks in the earth, soldiers run along the castle walls"),
         "dialogue": ""},
        {"action": ("A soldier on the castle wall turns, his face clearly "
                    "visible to the camera in the rain, he raises his arm "
                    "and steps back in fear as he looks at the mountains"),
         "dialogue": "The mountain is breaking!"},
        {"action": ("A second soldier runs along the wall toward the first, "
                    "torchlight flickering on their faces, both men's faces "
                    "clearly visible to the camera as they look at the red cracks"),
         "dialogue": "The Crown is failing!"},
        {"action": ("A tremendous bell swings and rings across the kingdom, "
                    "soldiers keep running along the walls below the storm"),
         "dialogue": ""},
    ],
}
