"""Build Refocus Timer for Windows or package it as a release ZIP."""

import argparse
import importlib.metadata
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--release", nargs="?", const="ffmpeg", metavar="FFMPEG",
        help="build a Windows release ZIP using ffmpeg or the supplied ffmpeg path",
    )
    args = parser.parse_args()
    if sys.platform != "win32":
        sys.exit("Build the executable on Windows.")
    import tkinter
    from refocus_timer.music import numbered_tracks

    tkinter.Tcl()

    project = Path(__file__).resolve().parent
    dist = project / "dist"
    assets_target = "refocus_timer/assets"
    assets = project / assets_target
    music = assets / "music"
    tracks = numbered_tracks(music)
    music_credits = music / "ATTRIBUTION.md"
    if args.release:
        if not tracks or not music_credits.is_file():
            parser.error("The release needs countdown tracks and ATTRIBUTION.md in refocus_timer/assets/music.")
        wav_names = {track.with_suffix(".wav").name.casefold() for track in tracks}
        if len(wav_names) != len(tracks):
            parser.error("Each release track needs a distinct filename before its extension.")

    with TemporaryDirectory(prefix="refocus-timer-build-") as workspace:
        work = Path(workspace)
        output = work / "dist" if args.release else dist
        command = [
            sys.executable, "-m", "PyInstaller",
            "--noconfirm", "--onefile", "--windowed", "--noupx", "--name", "RefocusTimer",
            "--icon", str(assets / "images" / "refocus_timer.ico"),
            "--distpath", str(output),
            "--specpath", workspace,
            "--workpath", str(work / "work"),
        ]
        for asset in assets.iterdir():
            if asset.name != "music":
                destination = f"{assets_target}/{asset.name}" if asset.is_dir() else assets_target
                command.extend(("--add-data", f"{asset}:{destination}"))
        release_music = work / "music"
        if args.release:
            release_music.mkdir()
        for track in tracks:
            if args.release and track.suffix.lower() == ".mp3":
                # The waveform driver plays MP3 frames in a WAV container.
                wrapped = release_music / track.with_suffix(".wav").name
                subprocess.run([
                    args.release, "-nostdin", "-v", "error", "-i", str(track),
                    "-map_metadata", "-1", "-c:a", "copy", str(wrapped),
                ], check=True)
                track = wrapped
            command.extend(("--add-data", f"{track}:{assets_target}/music"))
        if music_credits.is_file():
            command.extend(("--add-data", f"{music_credits}:{assets_target}/music"))
        python_license = Path(sys.base_prefix) / "LICENSE.txt"
        if python_license.is_file():
            command.extend(("--add-data", f"{python_license}:licenses"))
        pyinstaller = importlib.metadata.distribution("pyinstaller")
        for item in pyinstaller.files or ():
            if item.name == "COPYING.txt":
                command.extend(("--add-data", f"{pyinstaller.locate_file(item)}:licenses"))
                break
        subprocess.run([*command, str(project / "RefocusTimer.pyw")], cwd=project, check=True)

        if args.release:
            dist.mkdir(exist_ok=True)
            with TemporaryDirectory(dir=dist) as package_dir:
                release_zip = Path(package_dir) / "RefocusTimer-Windows.zip"
                with ZipFile(release_zip, "w", compression=ZIP_DEFLATED) as package:
                    package.write(output / "RefocusTimer.exe", "RefocusTimer.exe")
                    package.write(project / "README.md", "README.md")
                    package.write(music_credits, "MUSIC-CREDITS.md")
                release_zip.replace(dist / release_zip.name)


if __name__ == "__main__":
    main()

