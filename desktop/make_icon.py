# -*- coding: utf-8 -*-
"""يبني أيقونة .ico للبرنامج من نفس رسمة أيقونة التراي."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gametracker import tray_image  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "app.ico"
sizes = [16, 24, 32, 48, 64, 128, 256]
imgs = [tray_image(s) for s in sizes]
d = os.path.dirname(out)
if d:
    os.makedirs(d, exist_ok=True)
imgs[-1].save(out, format="ICO", sizes=[(s, s) for s in sizes])
print("icon written:", out, os.path.getsize(out), "bytes")
