"""Print the app version (single source: atc/__init__.py → VERSION = "X.Y.Z")."""
import os
import re

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = open(os.path.join(root, "atc", "__init__.py"), encoding="utf-8").read()
print(re.search(r'VERSION\s*=\s*"([^"]+)"', src).group(1))
