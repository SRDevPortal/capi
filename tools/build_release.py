"""Build portable source archives. Run from any directory; no site files included."""
import hashlib
import json
from pathlib import Path
import tarfile
import zipfile

root = Path(__file__).resolve().parents[1]
version = (root / "capi/__init__.py").read_text().split('"')[1]
out = root / "dist"
out.mkdir(exist_ok=True)
allowed = {"capi", "tests", "integrations", "tools"}
files = sorted(p for p in root.rglob("*") if p.is_file()
    and (p.relative_to(root).parts[0] in allowed or p.parent == root)
    and not any(part.startswith(".") or part == "__pycache__" or part.endswith(".egg-info")
                for part in p.relative_to(root).parts)
    and p.suffix not in {".pyc", ".pyo"})
manifest = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode()
base = "capi-" + version
with zipfile.ZipFile(out / (base + ".zip"), "w", zipfile.ZIP_DEFLATED) as archive:
    for p in files:
        archive.write(p, "capi/" + str(p.relative_to(root)))
    archive.writestr("capi/RELEASE-MANIFEST.json", manifest_bytes)
import io
with tarfile.open(out / (base + ".tar.gz"), "w:gz") as archive:
    for p in files:
        archive.add(p, arcname="capi/" + str(p.relative_to(root)), recursive=False)
    entry = tarfile.TarInfo("capi/RELEASE-MANIFEST.json")
    entry.size = len(manifest_bytes)
    entry.mode = 0o644
    archive.addfile(entry, io.BytesIO(manifest_bytes))
checksums = "".join(hashlib.sha256((out / (base + ext)).read_bytes()).hexdigest()
                    + "  " + base + ext + "\n" for ext in (".zip", ".tar.gz"))
(out / "SHA256SUMS").write_text(checksums)
print(json.dumps({"version": version, "source_files": len(files), "directory": str(out)}))
