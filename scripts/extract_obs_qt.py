"""Stage only the Qt build headers/libs and offscreen lab support from OBS SDK."""
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import zipfile

from fetch_obs import ROOT, sha256


def stage(archive, output):
    pin=ROOT/"obs/buildspec.json"
    entry=json.loads(pin.read_text())["assets"]["windows-qt6-x64"]
    if archive.name!=entry["file"] or sha256(archive)!=entry["sha256"]:
        raise ValueError("Exact official OBS Qt development archive required")
    picks=("include/QtCore/","include/QtGui/","include/QtWidgets/")
    libs={f"lib/Qt6{x}.lib" for x in ("Core","Gui","Widgets")}
    runner={"plugins/platforms/qoffscreen.dll","plugins/platforms/qminimal.dll"}
    moved=set()
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            if info.is_dir(): continue
            parts=PurePosixPath(info.filename).parts
            for index, part in enumerate(parts):
                path="/".join(parts[index:])
                if part not in ("include","lib","plugins"): continue
                if not path.startswith(picks) and path not in libs|runner: continue
                if path in moved or ".." in parts or "\\" in info.filename:
                    raise ValueError("Ambiguous Qt SDK path")
                moved.add(path)
                dest=output/Path(path)
                dest.parent.mkdir(parents=True,exist_ok=True)
                with z.open(info) as src, dest.open("wb") as dst:
                    shutil.copyfileobj(src,dst)
    if not libs<=moved or not all(any(name.startswith(x) for name in moved) for x in picks):
        raise ValueError("Qt development headers or static import libraries incomplete")
    print("Qt development includes, host import libraries and optional lab platform staged.")


if __name__=="__main__":
    stage(*map(Path,sys.argv[1:]))
