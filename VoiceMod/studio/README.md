# FF9 Voice Studio

Web UI to see every character, cast their voices and review generated lines.

* **Characters**: all 471 voice identities with progress, reference voice playback and casting status.
* **Character page**: voice description (casting bible), audition text, "Generate 3 candidate voices"
  (Qwen3-TTS VoiceDesign on the TTS server), "Use this voice", and every line with its take,
  automatic check results (WER, voice match), approve / reject with note / regenerate.
* **Scenes**: lines in game message order per field zone or battle, with "Play scene in order".
* **Review queue**: all generated lines that still need a decision.

* **Editing a line**: ✎ opens an editor for what the voice says, its emotions and its earlier takes, with
  buttons to insert recorded sound effects (`{ribbit}`, `{belch}`...). Edits are marked, survive script
  re-imports, and can be reset to the script's version. Filter by "Edited by hand" or "Needs a new take".

Keyboard on line lists: `e` edit, `j`/`k` move, `space` play, `a` approve, `r` reject, `g` new take.

## Running

`compose.yaml` at the repo root (service `studio`, port 8080, `service.json` for the pipeline).

| Mount / env | Purpose |
|---|---|
| `/data/script` (ro) | `voice_lines.csv` from `VoiceMod/tools/merge_speakers.py` (game text, not in git) |
| `/data/store` | `studio.db`, `takes/`, `candidates/`, `refs/` (local copy of every chosen reference voice) |
| `TTS_URL`, `TTS_KEY` | Game TTS API, from `/work/projects/ff9-ai-voice/secrets/tts.env` (not in git) |
| `STUDIO_PASSWORD` | Optional: enables HTTP basic auth for the whole UI and API |

Re-import after the script changes: `POST /api/import` (keeps ids, statuses, takes, notes).

## API for the generation pipeline

* `GET /api/characters`, `GET /api/lines?character=&status=&limit=&offset=`, `GET /api/lines/{id}`
* `POST /api/lines/{id}/takes` multipart `file` (WAV) + `meta` JSON (`seed, emotion, emo_alpha, asr_text, wer, similarity`)
* `POST /api/lines/{id}/direction` `{spoken_text?, emotion?, emo_alpha?}`
* `POST /api/lines/{id}/status` `{status: pending|generated|approved|rejected, note?}`
* `POST /api/lines/{id}/generate` new take with the character's saved voice
* `POST /api/characters/{slug}` `{description, sample_text, notes}`; `POST /api/characters/{slug}/design` `{n, seed?}`
* `POST /api/candidates/{id}/choose` saves the voice on the TTS server as `{slug}`
