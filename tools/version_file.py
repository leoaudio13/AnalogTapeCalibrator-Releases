"""Write the Windows version resource for PyInstaller (--version-file): Properties > Details of the .exe
shows AnalogTapeCalibrator, the version and the copyright.   python tools/version_file.py OUT.txt"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from atc import VERSION  # noqa: E402

nums = [int(x) for x in (VERSION.split(".") + ["0", "0", "0"])[:4] if x.isdigit()]
nums = (nums + [0, 0, 0, 0])[:4]
t = tuple(nums)
text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                    subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Clarity Productions'),
      StringStruct('FileDescription', 'AnalogTapeCalibrator'),
      StringStruct('FileVersion', '{VERSION}'),
      StringStruct('InternalName', 'AnalogTapeCalibrator'),
      StringStruct('LegalCopyright', 'Copyright (C) 2026 Leo Ngo - Clarity Productions. Engineered for Clarity.'),
      StringStruct('OriginalFilename', 'AnalogTapeCalibrator.exe'),
      StringStruct('ProductName', 'AnalogTapeCalibrator'),
      StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
with open(sys.argv[1], "w", encoding="utf-8") as f:
    f.write(text)
print("    version resource", VERSION)
