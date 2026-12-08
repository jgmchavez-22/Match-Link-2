# PyInstaller spec for the portable MatchLink2.exe (one file, no install).
# Build with build_exe.bat, or: python -m PyInstaller matchlink2.spec --noconfirm
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

hiddenimports = (
    collect_submodules("uvicorn")  # uvicorn loads its loop/protocol classes by name
    + collect_submodules("matchlink")
    + collect_submodules("dns")
)
datas = [
    ("static", "static"),
    ("matchlink/data", "matchlink/data"),
] + collect_data_files("phonenumbers")

a = Analysis(
    ["portable.py"],
    pathex=["."],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "PyInstaller"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="MatchLink2",
    icon="g9.ico",
    console=True,  # the window shows the address; closing it stops MatchLink
    upx=False,
)
