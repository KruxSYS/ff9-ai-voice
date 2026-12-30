# FF9 AI voice-over: character and voice-line research

Source: the Steam PC release (`FINAL FANTASY IX.zip`), English (`us`) text.
The extracted script is **not** in git (it is Square Enix's text). Regenerate it with the tools below;
outputs go to `/work/projects/ff9-ai-voice/analysis/script/`.

## Totals

| | Count |
|---|---:|
| Text entries in the game (field + battle) | 23,524 |
| Entries that need a voice (`voice=yes`) | 18,436 |
| Unique (character, line) pairs to record | **14,871** |
| Words to record (unique lines) | **~115,600** (~12.8 h of audio at 150 wpm) |
| Voice identities (characters / NPC roles) | 502 |
| ...with 20+ unique lines | 103 |
| ...with 5-19 unique lines | 210 |
| ...with 1-4 unique lines (bit parts) | 189 |
| Not voiced: menus, signs, item pickups, debug, choice option lists | 4,571 |
| Silent "......" pauses | 357 |
| Mognet letter bodies (optional, read by moogles) | 160 |

Repeated lines (the same moogle menu text appears in 42 zones, friendly-monster lines in many
battles) only need to be generated once and copied to each path: 18,436 files from 14,871 recordings.

## Where the lines are and how Memoria plays them

* Field text: `resources.assets` → `EmbeddedAsset/Text/us/Field/<zone>.mes` (65 zones).
  Battle text: `.../Battle/<battle>.mes` (563 battles). Message N is the Nth `[STRT=` entry
  (Memoria `FF9TextTool.ExtractSentense`).
* Field voice file: `StreamingAssets/Sounds/Voices/us/<zone>/va_<msg>[_P<page>].ogg`
  (`VoicePlayer.PlayFieldZoneDialogAudio`; `_P<n>` only for multi-page boxes, 18 such lines).
  Optional per-speaker/object variants: `va_<msg>_<Name>` and `va_<msg>_ID<uid>`.
* Battle voice file: `Voices/us/battle/<battle>/va_<msg>.ogg`; `<battle>` is the
  `FF9BattleDB.SceneData` value, which equals the battle `.mes` number.
* `BattleVoiceEffects.txt` (Memoria `BattleVoice.cs`) can add new barks on battle start,
  victory, damage, abilities, statuses. That is new writing, not game text (optional extra).

## How speakers were identified

1. **Printed name** (12,463 lines): English boxes start with the speaker
   (`Minister Artania\n“…”`, party members via tags `[ZDNE] [DGGR] [VIVI] [STNR] [FRYA] [QUIN] [EIKO] [AMRT]`).
2. **Field event scripts** (3,891 lines): nameless bubbles ("Heeelp!", "...I love you, Freya.").
   `tools/eb_speakers.py` decodes all 818 field `.eb` scripts (format and opcode tables from
   Hades Workshop) and records which object opens each text window and that object's 3D model.
   Check against the printed names: the decoded model agrees **~98%** of the time (mismatches
   are costume variants such as "Steiner Bis", "Cid Frog"). Generic NPC models are shared
   (e.g. "YoungManA" plays Jeff, Mick, Michael), so the name printed on that same object's
   other lines in the same map is used first, then the model.
3. **Battle** (2,082 lines): `tools/battle_speakers.py` decodes the 562 battle scripts:
   `BattleDialog` texts go to the enemy entry that shows them (247), attack-name taunts to
   the enemy using the attack. The rest default to the scene's first enemy (1,752, mostly
   friendly monsters and bosses: correct in spot checks, but needs review).

4. **Voices without a body** (359 boxes, assigned by hand): dreams, flashbacks and voices from nowhere (the
   Iifa Tree, Garland in Memoria, Necron, Zidane's story in Black Mage Village) are opened by the map's
   background script or by a dummy object, so there is no talker to read. The Japanese text, where each
   character has their own way of speaking, settles who says what. `merge_speakers.py` writes every box that
   a script shows but nobody speaks to `unspoken.csv`; only prompts, scene titles, scores and debug text
   should be left there. The world map's scripts (text zone 68) are read as well.

Voice identities merge one character's names and forms: Dagger/Garnet/Hooded Girl → Garnet;
Regent Cid (human/oglop/frog) → Cid; Kuja/Trance Kuja → Kuja; Brahne/Queen Brahne → Brahne.

## Characters (top 80 by words to record)

| # | Character | Unique lines | Words | Lines in game (incl. repeats) | Where |
|---|---|---:|---:|---:|---|
| 1 | Zidane | 2875 | 21325 | 3036 | field |
| 2 | Garnet | 1083 | 7332 | 1142 | battle/field |
| 3 | Steiner | 800 | 5684 | 829 | battle/field |
| 4 | Eiko | 676 | 4629 | 691 | field |
| 5 | Vivi | 622 | 3814 | 655 | field |
| 6 | Moogle | 164 | 2677 | 1393 | field |
| 7 | Freya | 368 | 2677 | 370 | field |
| 8 | Cid | 290 | 2616 | 290 | field |
| 9 | Kuja | 256 | 2459 | 256 | battle/field |
| 10 | Mogster | 148 | 1869 | 154 | field |
| 11 | Quina | 296 | 1852 | 329 | field |
| 12 | Mene | 184 | 1818 | 186 | field |
| 13 | Tot | 197 | 1719 | 199 | field |
| 14 | Blank | 210 | 1387 | 217 | field |
| 15 | Amarant | 174 | 1286 | 174 | field |
| 16 | Marcus | 186 | 1192 | 187 | field |
| 17 | Baku | 169 | 1190 | 170 | battle/field |
| 18 | Garland | 93 | 1105 | 93 | field |
| 19 | Alexandrian Soldier | 121 | 1037 | 132 | field |
| 20 | Beatrix | 148 | 968 | 150 | battle/field |
| 21 | Soldier | 98 | 901 | 107 | field |
| 22 | Cinna | 132 | 814 | 133 | field |
| 23 | Brahne | 99 | 717 | 103 | field |
| 24 | Girl | 71 | 702 | 73 | field |
| 25 | Moogle (female) | 46 | 697 | 136 | field |
| 26 | Black Mage No. 288 | 64 | 696 | 65 | field |
| 27 | Old Man | 63 | 682 | 66 | field |
| 28 | Lani | 76 | 606 | 76 | battle/field |
| 29 | Minister Artania | 64 | 574 | 64 | field |
| 30 | Fat Chocobo | 58 | 566 | 58 | field |
| 31 | Kupo | 57 | 562 | 58 | field |
| 32 | Thorn | 94 | 537 | 97 | battle/field |
| 33 | Ramuh | 50 | 531 | 56 | field |
| 34 | Zorn | 105 | 525 | 111 | battle/field |
| 35 | Four-armed Man | 68 | 523 | 68 | field |
| 36 | Card Game Usher | 35 | 511 | 62 | field |
| 37 | Stiltzkin | 49 | 504 | 80 | field |
| 38 | Alleyway Jack | 41 | 489 | 41 | field |
| 39 | Scholar | 37 | 471 | 43 | field |
| 40 | Hilda | 47 | 469 | 47 | field |
| 41 | Morrison | 47 | 420 | 50 | field |
| 42 | Attendant | 43 | 410 | 48 | field |
| 43 | Mogmi | 51 | 410 | 55 | field |
| 44 | Ruby | 54 | 400 | 54 | field |
| 45 | Morrid | 45 | 373 | 45 | field |
| 46 | Elite Guard | 41 | 369 | 43 | field |
| 47 | Treasure Hunter | 37 | 363 | 37 | field |
| 48 | King Leo | 44 | 349 | 49 | field |
| 49 | Man | 38 | 345 | 38 | field |
| 50 | Young Man | 29 | 335 | 29 | field |
| 51 | Guard | 39 | 326 | 39 | field |
| 52 | Old Lady | 30 | 311 | 31 | field |
| 53 | Grandma Pickle | 36 | 303 | 36 | field |
| 54 | Choco | 30 | 291 | 45 | field |
| 55 | Aviator | 22 | 290 | 22 | field |
| 56 | Part-time Worker Mary | 30 | 286 | 31 | field |
| 57 | Nobleman | 29 | 282 | 44 | field |
| 58 | Bishop | 27 | 282 | 27 | field |
| 59 | Natalie | 25 | 280 | 30 | field |
| 60 | Dutiful Daughter Slai | 36 | 274 | 37 | field |
| 61 | Chocobo Gold | 28 | 270 | 36 | field |
| 62 | Adventurer | 22 | 269 | 30 | field |
| 63 | Quan | 29 | 267 | 29 | field |
| 64 | Puck | 49 | 266 | 49 | field |
| 65 | Rat Kid | 40 | 264 | 40 | field |
| 66 | Conductor | 34 | 261 | 34 | field |
| 67 | Forest Oracle Kildea | 27 | 260 | 27 | field |
| 68 | Quale | 39 | 258 | 70 | field |
| 69 | Crew Member | 21 | 248 | 21 | field |
| 70 | Ragtime Mouse | 48 | 246 | 140 | battle |
| 71 | Old Woman | 24 | 238 | 30 | field |
| 72 | Innkeeper Hal | 31 | 235 | 32 | field |
| 73 | Burmecian Soldier Dan | 32 | 234 | 36 | field |
| 74 | Worker | 24 | 213 | 28 | field |
| 75 | Tall Guard | 21 | 213 | 21 | field |
| 76 | Fratley | 27 | 212 | 27 | field |
| 77 | Zenero | 42 | 210 | 44 | field |
| 78 | Shopkeeper | 22 | 209 | 29 | field |
| 79 | Prison Cage | 40 | 208 | 40 | battle |
| 80 | Short Guard | 28 | 205 | 28 | field |

Full list: `analysis/script/characters.csv`. Every line: `analysis/script/voice_lines.csv`
(columns `kind, zone, msg, page, speaker, character, source, voice, text, voice_path`).

## Known gaps and design questions

* **Player-renamed characters.** 1,217 field lines say a party member's name inside the
  sentence. The audio will say the default name (Zidane, Dagger, ...).
* **Lines with variable values.** 393 lines contain a number (`[NUMB]`), 297 an item name
  (`[ITEM]`): gil amounts, card counts, items received. They need generic wording or no voice.
* **Party-dependent battle lines.** 76 lines (reactions to Eiko's first summon) are said by
  whichever party member is present; the speaker is marked "(party member)".
* **Battle guesses** (1,752 rows): some cutscene battles (e.g. "Prison Cage") have lines
  from party members, not the enemy. Needs a review pass.
* **Moogles.** 1,393 moogle lines (only 164 unique) have no printed name; individual moogles
  (Kupo, Mogmi, Stiltzkin, ...) are named on some lines. One shared moogle voice, or a few, is the
  simplest option. Memoria's `_ID<uid>` variant allows separate voices per moogle if wanted.
* **Generic NPCs** (Soldier, Old Man, Girl, ...): voice pools by role/model type keep the
  cast manageable.

## Tools (in `VoiceMod/tools/`)

```
G="/work/projects/ff9-ai-voice/game/FINAL FANTASY IX"; A=/work/projects/ff9-ai-voice/analysis
python3 -I dump_text.py "$G/x64/FF9_Data" $A/text_raw
python3 -I build_script.py $A/text_raw $A/script
python3 -I eb_speakers.py "$G/StreamingAssets/p0data7.bin" <memoria src> $A/refs/hades-workshop/Source $A/script
python3 -I battle_speakers.py "$G/StreamingAssets/p0data2.bin" "$G/StreamingAssets/p0data7.bin" <memoria src> $A/refs/hades-workshop/Source $A/text_raw $A/script
python3 -I merge_speakers.py $A/script
```
Needs `UnityPy`; `game/` holds the needed parts of the install (`x64/FF9_Data`, `p0data2.bin`, `p0data7.bin`).
