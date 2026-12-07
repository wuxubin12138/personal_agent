# coding: utf-8
# @Author: wuxubin
import sys
from pathlib import Path

note = Path("note.txt")
note.write_text(sys.stdin.read(), encoding="utf-8")
print(note.read_text(encoding="utf-8"))
