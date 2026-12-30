import hashlib
import os
from pathlib import Path
import zipfile
import difflib

root=Path(__file__).resolve().parent
os.chdir(root)
out=root/"artifacts"
out.mkdir(exist_ok=True)
files=[Path(p) for p in ["app.py","main.py","salon.py","storage.py","catalog.json","requirements.txt","README.md","max-root.pem"]]
files.extend([Path("Dockerfile"), Path("mailing.py")])
files.extend(sorted(p for p in Path("public").iterdir() if p.is_file() and p.suffix in
                    (".webp",".jpg",".woff2",".txt",".js",".html",".css")))
diff=[]
manifest=[]
with zipfile.ZipFile(out/"BLOOM.zip","w",zipfile.ZIP_DEFLATED) as z:
    for path in files:
        name=path.as_posix()
        data=path.read_bytes()
        manifest.append(hashlib.sha256(data).hexdigest()+"  "+name+"\n")
        z.writestr(name,data)
        if path.suffix not in (".webp",".jpg",".woff2"):
            diff.extend(difflib.unified_diff([],data.decode().splitlines(True),"/dev/null","b/"+name))
        else:
            diff.append("Binary file added: "+manifest[-1])
with zipfile.ZipFile(out/"BLOOM.zip") as z:
    assert z.testzip() is None
    assert all(z.read(p.as_posix())==p.read_bytes() for p in files)
(out/"DIFF.patch").write_text("".join(diff),encoding="utf8",newline="\n")
(out/"ROLLBACK.sh").write_text("""#!/bin/sh
set -eu
[ "$#" = 1 ] && [ -d "$1" ] && [ ! -L "$1" ] || exit 2
cd -- "$1"
[ "$PWD" != / ] && [ ! -L public ] && [ ! -e .bloom-rollback ] || exit 2
manifest() {
cat <<'EOF'
"""+"".join(manifest)+"""EOF
}
manifest | sha256sum --check --status -
mkdir .bloom-rollback
mkdir .bloom-rollback/public
manifest | while read -r hash path; do
  [ ! -L "$path" ] && mv -- "$path" ".bloom-rollback/$path" || exit 3
done
echo "BLOOM: absent"
""",encoding="utf8",newline="\n")
(out/"ROLLBACK.sh").chmod(0o755)
print("BLOOM.zip: OK")
