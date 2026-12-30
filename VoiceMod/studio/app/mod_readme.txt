FF9 AI Voice - full voice-over mod for FINAL FANTASY IX (PC / Steam), for Memoria
==================================================================================

Every character and every story line voiced: about 470 characters, each with their own
designed AI voice kept consistent through the whole game, and a delivery (happy, angry, sad,
afraid...) chosen per line. Voices are synthetic and designed from text descriptions;
no real person's voice was cloned.

Requirements
------------
* FINAL FANTASY IX for PC (Steam version).
* Memoria, the community engine mod that adds voice acting support:
  https://github.com/Albeoris/Memoria  (download the latest release)

Install
-------
1. Install Memoria: run Memoria.Patcher.exe from its latest release and point it at the
   game folder (or use the Memoria launcher).
2. Copy the folder "FF9AIVoice" into the game folder, next to FF9_Launcher.exe:
       FINAL FANTASY IX\FF9AIVoice\StreamingAssets\...
3. Open Memoria.ini in the game folder and set:

       [Mod]
       FolderNames = "FF9AIVoice"

       [VoiceActing]
       Enabled = 1

   If FolderNames already lists other mods, add "FF9AIVoice" to the list, e.g.
   FolderNames = "FF9AIVoice", "OtherMod".
   Useful options in the same [VoiceActing] section:
     Volume = 100                          voice volume
     StopVoiceWhenDialogDismissed = 1      skipping a box stops its line
     AutoDismissDialogAfterCompletion = 1  boxes close when the line ends

With the Memoria launcher instead: drop the zip onto the launcher window (or install it from the
Mod Manager), activate "FF9 AI Voice", and say yes when it offers to turn voice acting on.

Uninstall: remove "FF9AIVoice" from FolderNames (or delete the folder).

Notes
-----
* Battle shouts: party members call out at the start of a fight, when attacking, hurt, healed,
  knocked out, in Trance and when they win. They are new lines written for this mod.
  To hear fewer, lower the numbers in BattleVoiceEffects.txt (in this folder); to turn them
  off, delete that file.
* Signs, notices, books and letters are read by a narrator, tutorials by the moogle giving the
  lesson. Messages that repeat all the time (item pickups, button prompts, scores) stay silent.
* Lines whose text contains a renameable name, a number or an item are reworded
  generically so they fit any playthrough.
* Written sound effects (snoring, heartbeats, ribbits...) are played as real sounds.
* voice_manifest.json lists every voice file and its speaker.

Build: VERSION_PLACEHOLDER
