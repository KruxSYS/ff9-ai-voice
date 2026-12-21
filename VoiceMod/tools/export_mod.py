"""Export the studio's current takes as a Memoria voice mod folder (and optionally a zip).

Usage: python3 -I export_mod.py <studio data dir> <out mod dir> [--approved] [--scenes z2,z33,...] [--zip <file>]
  studio data dir: holds studio.db and takes/ (the studio's /data/store)
  out mod dir:     e.g. dist/FF9AIVoice
The logic lives in VoiceMod/studio/app/release.py (shared with the studio's download page).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "studio", "app"))
import release  # noqa: E402


def main():
    argv = sys.argv[1:]
    opt = lambda name: argv[argv.index(name) + 1] if name in argv else None
    pos = [a for i, a in enumerate(argv) if not a.startswith("--") and (i == 0 or argv[i - 1] not in ("--scenes", "--zip"))]
    scenes = set(opt("--scenes").split(",")) if opt("--scenes") else None
    s = release.export(pos[0], pos[1], approved="--approved" in argv, scenes=scenes)
    print(f"{s['files']} voice files ({s['encoded']} encoded, {s['removed']} removed), {s['characters']} characters -> {pos[1]}")
    if opt("--zip"):
        size = release.make_zip(pos[1], opt("--zip"))
        print(f"zip: {opt('--zip')} ({size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
