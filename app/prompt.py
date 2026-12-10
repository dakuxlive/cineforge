"""Prompt sanitizer for ReelForge (v3 video engine).

Enforces the rules learned the hard way in our-studio/LESSONS-LEARNED.md:

* Quoted dialogue in a prompt comes back as BURNED-IN on-screen captions
  (often misspelled). Dialogue lives in the UI / job record only, never
  in the generation prompt.
* Speech verbs ("shouts", "says", ...) ALSO trigger burned-in captions
  even with no dialogue in the prompt.
* A prompt opening with "Close-up" plus flicker/pulse verbs on an object
  made the Space return empty outputs 6 times in a row.
* "looks into the lens / toward the camera" makes the model burn gibberish
  captions across the whole clip.
* Every clean prompt gets the realism suffix: face visible, eye-level
  human camera, warm light, no on-screen text.

Public contract (the backend codes against this):
    sanitize_prompt(prompt) -> (clean_prompt, error_or_None)
On success error is None and clean_prompt carries the realism suffix.
On failure clean_prompt is "" and error is a Roman Urdu + English string
the backend can show the user directly.
"""

from __future__ import annotations

import re

# Appended to every clean prompt (unless already present). Never contains
# dialogue, and never asks for on-screen text.
REALISM_SUFFIX = (
    "Photorealistic, real camera footage. Main character's face clearly "
    "visible to the camera, facing camera. Eye-level camera on the action "
    "side, smooth motivated pan and tracking following the action. Warm "
    "natural light. No text, no subtitles, no captions, no watermark, "
    "no logo."
)

# Speech verbs / phrases. Multi-word phrases are checked first. Matched
# case-insensitively on word boundaries. Any hit refuses the prompt.
_SPEECH_VERBS = [
    # multi-word first
    "shouts in fear",
    "cries out",
    "calls out",
    "call out",
    "cry out",
    # single words
    "shouts",
    "shout",
    "shouting",
    "says",
    "say",
    "saying",
    "screams",
    "scream",
    "screaming",
    "yells",
    "yell",
    "yelling",
    "whispers",
    "whisper",
    "whispering",
    "speaks",
    "speak",
    "speaking",
    "talks",
    "talk",
    "talking",
    "mutters",
    "mutter",
    "muttering",
    "exclaims",
    "exclaim",
    "exclaiming",
    "asks",
    "ask",
    "asking",
    "replies",
    "reply",
    "replying",
    "answers",
    "answer",
    "answering",
    "laughs",
    "laugh",
    "laughing",
    "sobs",
    "sob",
    "sobbing",
    "groans",
    "groan",
    "groaning",
    "moans",
    "moan",
    "moaning",
]

# Flicker / pulse / strobe words. These made the Space return empty
# outputs when applied to an object (e.g. a flickering crown).
_FLICKER_WORDS = [
    "flicker",
    "flickers",
    "flickering",
    "pulse",
    "pulses",
    "pulsing",
    "strobe",
    "strobes",
    "strobing",
]

# Lens / camera-look phrases. These trigger burned-in gibberish captions.
_LENS_PHRASES = [
    "looks into the lens",
    "looks toward the camera",
    "looks towards the camera",
    "looks at the camera",
    "looks into the camera",
    "into the lens",
    "into the camera",
    "toward the camera",
    "towards the camera",
    "at the camera",
]

# Double-quoted spans, and single-quoted spans whose opening quote is not
# part of a word (so "don't" / "it's" survive, but 'spoken words' do not).
_DOUBLE_QUOTED_RE = re.compile(r'"[^"\n]{1,500}"')
_SINGLE_QUOTED_RE = re.compile(r"(?<![\w])'[^'\n]{1,500}'(?![\w])")


def _strip_quoted_dialogue(prompt: str) -> str:
    """Remove every quoted span from the prompt."""
    text = _DOUBLE_QUOTED_RE.sub(" ", prompt)
    text = _SINGLE_QUOTED_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def _find_word(text: str, word: str) -> bool:
    """Case-insensitive word-boundary match for a word or phrase."""
    return re.search(r"\b" + re.escape(word) + r"\b", text, re.IGNORECASE) is not None


def _find_phrase(text: str, phrase: str) -> bool:
    """Case-insensitive substring match for a phrase (word-boundary aware)."""
    return re.search(r"\b" + re.escape(phrase) + r"\b", text, re.IGNORECASE) is not None


def sanitize_prompt(prompt: str) -> tuple[str, str | None]:
    """Clean a user prompt for the video model.

    Returns (clean_prompt, None) on success, ("", error_message) on
    failure. The error message is Roman Urdu + English, safe to show
    the user directly.
    """
    if prompt is None:
        prompt = ""
    text = _strip_quoted_dialogue(str(prompt))

    if not text:
        return "", (
            "Prompt mein sirf dialogue tha — action likhein, dialogue nahi. "
            "(Dialogue-only prompt: please describe the action, not dialogue.)"
        )

    for verb in _SPEECH_VERBS:
        if _find_word(text, verb):
            return "", (
                f"Prompt mein bolne wala lafz '{verb}' nahi chalega — sirf nazar "
                f"aane wali harkat likhein, bolna nahi. "
                f"(Speech verb '{verb}' is not allowed: describe only visible "
                f"physical action, never speaking.)"
            )

    lowered = text.lower().lstrip()
    if lowered.startswith("close-up") or lowered.startswith("close up"):
        return "", (
            "Prompt 'Close-up' se shuru nahi ho sakta — pehle scene likhein, phir action. "
            "(Prompts must not open with 'Close-up': start with the scene, then the action.)"
        )

    for word in _FLICKER_WORDS:
        if _find_word(text, word):
            return "", (
                f"Prompt mein '{word}' nahi chalega — roshni ko 'slowly brightening "
                f"and fading' jaisay likhein. "
                f"(Flicker/pulse word '{word}' is not allowed: describe light as "
                f"slowly brightening and fading instead.)"
            )

    for phrase in _LENS_PHRASES:
        if _find_phrase(text, phrase):
            return "", (
                f"Prompt mein '{phrase}' nahi chalega — is se video par ghalat captions "
                f"ban jatay hain. "
                f"(Phrase '{phrase}' is not allowed: it causes burned-in gibberish captions.)"
            )

    # Append the realism suffix unless it is already there.
    if "no text, no subtitles" not in text.lower():
        text = text.rstrip()
        if not text.endswith((".", "!", "?")):
            text += "."
        text = f"{text} {REALISM_SUFFIX}"

    return text, None
