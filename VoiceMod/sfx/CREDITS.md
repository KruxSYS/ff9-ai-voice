# Sound effects

Real recordings used where the script writes a body sound (`<BELCH!>`, `Hack-hack!`, `Yawn.`), because a
TTS voice can only say the word. `merge_speakers.py` turns those into markers in the spoken text
(`{belch}`, `{burp}`, `{cough}`, `{yawn}`, and `{ribbit}` / `{gwok}` for Regent Cid as a frog / oglop); `generate_lines.py` splices the clip in at that point and voices
the words around it. Clips are trimmed, faded and loudness-matched to the voices (-18 LUFS).

All clips are CC0 / public domain. Except where noted they are from BigSoundBank (https://bigsoundbank.com),
by Joseph Sardin.

| File        | Source                                                       |
|-------------|--------------------------------------------------------------|
| belch.ogg   | "Eructation" — https://bigsoundbank.com/sound-1338-eructation.html |
| burp.ogg    | "Burp 3" — https://bigsoundbank.com/burp-3-s1709.html          |
| cough.ogg   | "Man cough 7" (two coughs) — https://bigsoundbank.com/sound-2186.html |
| ribbit.ogg  | Pacific tree frog (*Pseudacris regilla*), recorded by iNaturalist user bradenjudson, CC0 — https://www.inaturalist.org/observations/71726313 |
| gwok.ogg, gwokgwok.ogg | "One frog" (single croaks, re-pitched and paired) — https://bigsoundbank.com/one-frog-s0819.html |
| snore, heartbeat, sniff, whisper (reversed), rustle, trickle, bark, chirp | sounds 0170, 0244, 1095, 3255, 0013, 1717, 0916, 0672 |
| wham, pow, whack, bam | punches 2460, 2461, 2468, 2459 |
| yawn.ogg    | "Yawn 1" — https://bigsoundbank.com/yawn-1-s1406.html          |

Hiccups ("Hic!"), sighs, panting and huffing stay voiced by the character: no free hiccup recording was
found, and breaths sound right in the character's own voice.
