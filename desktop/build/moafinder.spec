# PyInstaller 설정: 폴더 하나(onedir)로 묶는다. 실행: pyinstaller build/moafinder.spec  (desktop/ 에서)
# 내장 모델(model/)과 화면(docfinder/ui/)을 함께 넣는다.
import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

root = os.path.abspath(os.getcwd())
datas = [(os.path.join(root, "docfinder", "ui"), os.path.join("docfinder", "ui"))]
if os.path.isdir(os.path.join(root, "model")):
    datas.append((os.path.join(root, "model"), "model"))
if os.path.isdir(os.path.join(root, "bin")):
    datas.append((os.path.join(root, "bin"), "bin"))
datas += collect_data_files("imageio_ffmpeg", include_py_files=False) + collect_data_files("soundcard")
datas += collect_data_files("pypdfium2") + collect_data_files("pypdfium2_raw")
binaries = collect_dynamic_libs("pypdfium2_raw") + collect_dynamic_libs("onnxruntime")

a = Analysis(
    [os.path.join(root, "run_moafinder.py")],
    pathex=[root], datas=datas, binaries=binaries,
    hiddenimports=["olefile", "defusedxml.ElementTree", "pystray._win32", "soundcard", "cffi", "_cffi_backend"] + collect_submodules("yt_dlp") + collect_submodules("py7zr"),
    excludes=["tkinter", "matplotlib", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MoaFinder", console=False,
          icon=os.path.join(root, "build", "moafinder.ico") if os.path.exists(os.path.join(root, "build", "moafinder.ico")) else None)
coll = COLLECT(exe, a.binaries, a.datas, name="MoaFinder")
