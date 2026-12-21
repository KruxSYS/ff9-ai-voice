"""Client for the user's Game TTS API (Qwen3-TTS VoiceDesign + IndexTTS2)."""
import base64
import os

import httpx

URL = os.environ.get("TTS_URL", "").rstrip("/")
KEY = os.environ.get("TTS_KEY", "")


def configured():
    return bool(URL and KEY)


def _client(timeout=60):
    return httpx.Client(base_url=URL, headers={"Authorization": f"Bearer {KEY}"}, timeout=timeout)


def health():
    with httpx.Client(base_url=URL, timeout=5) as c:
        r = c.get("/health")
        r.raise_for_status()
        return r.json()


def voices():
    with _client() as c:
        r = c.get("/v1/voices")
        r.raise_for_status()
        return r.json().get("voices", [])


def voice_audio(name):
    with _client() as c:
        r = c.get(f"/v1/voices/{name}/audio")
        r.raise_for_status()
        return r.content


def design(description, sample_text, n=3, seed=0):
    """Return a list of (candidate dict, wav bytes)."""
    body = {"description": description, "n": n, "seed": seed}
    if sample_text:
        body["sample_text"] = sample_text
    with _client(timeout=900) as c:
        r = c.post("/v1/voices/design", json=body)
        r.raise_for_status()
        out = []
        for cand in r.json()["candidates"]:
            out.append((cand, base64.b64decode(cand["audio_b64"])))
        return out


def save_voice(name, candidate_id, overwrite=True):
    with _client() as c:
        r = c.post("/v1/voices", json={"name": name, "candidate_id": candidate_id, "overwrite": overwrite})
        r.raise_for_status()
        return r.json()


def speak(voice, text, emotion=None, emo_alpha=None, seed=0):
    body = {"voice": voice, "text": text, "seed": seed}
    if emotion:
        body["emotion"] = emotion
    if emo_alpha is not None:
        body["emo_alpha"] = emo_alpha
    with _client(timeout=900) as c:
        r = c.post("/v1/tts", json=body)
        r.raise_for_status()
        return r.content
