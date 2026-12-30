# FF9 AI Voice

**A full AI voice-over for FINAL FANTASY IX (PC / Steam), played through [Memoria](https://github.com/Albeoris/Memoria).**

Every character and every story line is voiced: 478 characters and 15,223 recordings (17,736 voice files,
because some lines are spoken in several places). Each character has one designed voice that stays the same
for the whole game, and each line is delivered with its own emotion (happy, angry, sad, afraid, surprised...).
The voices are synthetic and designed from written descriptions. No real person's voice was cloned.

> Unofficial fan project, not affiliated with Square Enix or with the Memoria team. It contains no game files;
> you need your own copy of FINAL FANTASY IX.

## Real voice actors: play ECHO-S 9

**Nothing can replace genuine voice actors.** A human performance brings timing, character and feeling that
synthetic voices can only approximate, and this mod is no substitute for that craft.

If you want FINAL FANTASY IX voiced by real people, play **[ECHO-S 9](https://www.tsunamods.com/echo-s-9/)**
by [Tsunamods](https://www.tsunamods.com/), the fan-made voice acting mod performed by human voice actors.
It also runs on Memoria, and its demo is out now. Please support it and the actors who give these characters
their voices.

FF9 AI Voice is a separate, unaffiliated experiment with fully AI-generated voices. Both mods fill the same
voice slots in Memoria, so use one or the other, not both together.

## Download

Get `FF9AIVoice.zip` from the [Releases](../../releases/latest) page (about 480 MB).

## Requirements

* FINAL FANTASY IX for PC (the Steam release).
* **[Memoria](https://github.com/Albeoris/Memoria)**, the open-source community engine for FF9 that adds voice
  acting, mod folders and many other improvements. Get it from
  [Memoria's latest release](https://github.com/Albeoris/Memoria/releases/latest).
  This mod relies on Memoria's built-in voice acting support
  (`VoicePlayer` / `[VoiceActing]` in `Memoria.ini`); it does not change the game or Memoria itself.

## Install

1. Install Memoria: run `Memoria.Patcher.exe` from its latest release and point it at the game folder
   (or use the Memoria launcher). See the [Memoria wiki](https://github.com/Albeoris/Memoria/wiki) for help.
2. Unzip `FF9AIVoice.zip` into the game folder so you get
   `FINAL FANTASY IX\FF9AIVoice\StreamingAssets\...` next to `FF9_Launcher.exe`.
3. In `Memoria.ini` (game folder) set:

   ```ini
   [Mod]
   FolderNames = "FF9AIVoice"

   [VoiceActing]
   Enabled = 1
   ```

   If `FolderNames` already lists mods, add it to the list: `FolderNames = "FF9AIVoice", "OtherMod"`.
   Optional in `[VoiceActing]`: `Volume`, `StopVoiceWhenDialogDismissed = 1`,
   `AutoDismissDialogAfterCompletion = 1`.

**With the Memoria launcher:** drop `FF9AIVoice.zip` onto the launcher window, activate "FF9 AI Voice", and say yes
when it offers to turn voice acting on. No editing needed.

To uninstall, remove `FF9AIVoice` from `FolderNames` or delete the folder.

## What is and isn't voiced

* **Voiced:** all field dialogue, thoughts, choices, narration boxes spoken by a character, Mognet letters,
  and story dialogue during battles.
* **Battle shouts:** 299 new lines, written for this mod, for the eight party members and four guests: fight
  start, attacks, being hurt or healed, knock-outs, Trance, victory. Memoria plays them at random from
  `BattleVoiceEffects.txt` in the mod folder; lower its numbers to hear fewer, or delete it to turn them off.
* **Signs and tutorials:** notices, inscriptions, letters and books are read by a narrator, tutorials by the
  moogle giving the lesson.
* **Not voiced:** messages you see over and over ("You got an item!", "You have a letter", button prompts,
  yes/no questions, scores), scene titles, lines that are only dots or a name you can change ("......",
  "Dagger..."), and text the game never shows.
* **Reworded lines:** lines that show a renameable name, a number or an item at run time are reworded
  generically so the recording fits any playthrough.
* **Sound effects:** written sounds (burps, coughs, snoring, heartbeats, punches, and Regent
  Cid's "gwok" and "ribbit" as an oglop and a frog) use real CC0 recordings instead of a
  voice reading the word.

## How it was made

Everything except the voice server lives in [`VoiceMod/`](VoiceMod):

| Step | What | Where |
|---|---|---|
| 1. Script | Dump every `.mes` text file, rebuild each dialogue box with the voice path Memoria looks up (`Voices/us/<zone>/va_<msg>[_P<page>]`, battles `voices/us/battle/<id>/va_<msg>`) | `tools/dump_text.py`, `tools/build_script.py` |
| 2. Speakers | Printed name headers, plus decoding of the field event scripts and battle scripts to find who opens each nameless box | `tools/eb_speakers.py`, `tools/battle_speakers.py`, `tools/merge_speakers.py` |
| 3. Direction | Generic rewording of variable lines, speaker fixes and a per-line emotion tag, reviewed in story order | `tools/reword_todo.py`, `tools/emotion_todo.py` |
| 4. Casting | A written voice description per character (the casting bible); main cast chosen by hand, the rest designed and picked automatically | `casting/bible.tsv`, `tools/auto_cast.py` |
| 5. Generation | Each line synthesized with the character's voice and emotion, checked by Whisper (word error rate and pace), retried with new seeds when off | `tools/generate_lines.py` |
| 6. Review | Web studio to browse characters and scenes, listen, edit what a line says and its emotion, approve or reject and regenerate lines, follow jobs live, and download the current build | `studio/` |
| 7. Pack | Trim, loudness-normalise and encode to Ogg Vorbis at Memoria's paths | `studio/app/release.py`, `tools/export_mod.py` |

Research notes (text formats, how Memoria plays voices, speaker identification, totals):
[`VoiceMod/RESEARCH.md`](VoiceMod/RESEARCH.md).

Voice engine: a local GPU server with **Qwen3-TTS VoiceDesign** (creating voices from descriptions) and
**IndexTTS2** (speaking lines with emotion control), behind a small HTTP API. The extracted game script and the
generated audio are not stored in this repository.

## Rebuilding it yourself

You need the game files (for the text), a checkout of [Memoria's source](https://github.com/Albeoris/Memoria) and of
[Hades Workshop](https://github.com/Tirlititi/hades-workshop) (read by the speaker tools), a TTS server with the same API,
Python 3.12, `ffmpeg`, and Docker for the studio. The tool docstrings give exact usage; in short:

```sh
python3 -I VoiceMod/tools/dump_text.py "<game>/x64/FF9_Data" analysis/text_raw
python3 -I VoiceMod/tools/build_script.py analysis/text_raw analysis/script
python3 -I VoiceMod/tools/merge_speakers.py analysis/script            # after eb_/battle_speakers.py
docker compose up -d studio                                            # review UI on port 8080
python VoiceMod/tools/generate_lines.py http://localhost:8080 analysis/script/voice_lines.csv logs z2 z33 ...
python3 -I VoiceMod/tools/export_mod.py studio-data dist/FF9AIVoice
```

## Credits

* **FINAL FANTASY IX** (c) SQUARE ENIX. All characters and dialogue belong to Square Enix.
* **[Memoria](https://github.com/Albeoris/Memoria)** by Albeoris and contributors (MIT licence): the engine that
  makes voice acting possible. Its source was studied to match exactly how voices are looked up and played.
* **[ECHO-S 9](https://www.tsunamods.com/echo-s-9/)** by Tsunamods: the human-performed FF9 voice acting
  project. Go play it; real voice actors are irreplaceable.
* **[Hades Workshop](https://github.com/Tirlititi/hades-workshop)** by Tirlititi: the event-script opcode tables
  used to decode who speaks each line.
* **Voices:** Qwen3-TTS (Alibaba Qwen team) and IndexTTS2 (bilibili), run locally.
* **Sound effects:** [BigSoundBank](https://bigsoundbank.com) by Joseph Sardin, and a
  [Pacific tree frog](https://www.inaturalist.org/observations/71726313) recorded by bradenjudson, all CC0. See
  [`VoiceMod/sfx/CREDITS.md`](VoiceMod/sfx/CREDITS.md).

## Licence

The tools and studio in `VoiceMod/` are MIT licensed ([`LICENSE`](LICENSE)). The game's text and
the generated voice files are not covered by that licence.
