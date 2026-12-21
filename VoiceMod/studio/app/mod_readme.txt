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

Uninstall: remove "FF9AIVoice" from FolderNames (or delete the folder).

Notes
-----
* Battle shouts / barks are not voiced yet; battle story dialogue is.
* Lines whose text contains a renameable name, a number or an item are reworded
  generically so they fit any playthrough.
* Pure sound-effect text (heartbeats, bells, snoring) is not voiced.
* voice_manifest.json lists every voice file and its speaker.

Build: VERSION_PLACEHOLDER
