from pathlib import Path
import sys
root = Path(sys.argv[1])
print("BLOOM:", "present" if (root/"app.py").is_file() else "absent")
