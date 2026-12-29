"""Scoped filesystem tools: confined to runs/<run_id>/. No delete or move."""
from pathlib import Path

READ_ONLY = {"census.json", "anchors.json", "competitors.json", "metrics.json", "scores.json"}
MAX_READ = 400_000

class FsError(Exception): pass

class RunFs:
    def __init__(self, run_dir: Path): self.root = Path(run_dir).resolve()
    def _resolve(self, rel):
        if not isinstance(rel, str) or not rel or Path(rel).is_absolute() or ".." in Path(rel).parts or ":" in rel:
            raise FsError(f"path not allowed: {rel!r}")
        p = (self.root / rel)
        if p.exists() and p.is_symlink(): raise FsError("symlinks are not allowed")
        p = p.resolve()
        if self.root not in p.parents and p != self.root: raise FsError("path escapes the run folder")
        return p
    def list_files(self):
        return sorted(str(p.relative_to(self.root)).replace("\\", "/") for p in self.root.rglob("*") if p.is_file())
    def read_file(self, rel):
        p = self._resolve(rel)
        if not p.is_file(): raise FsError(f"not found: {rel}")
        return p.read_bytes()[:MAX_READ].decode("utf-8", "replace")
    def write_file(self, rel, content, *, actor="code"):
        p = self._resolve(rel)
        if actor == "llm": raise FsError("the model may not write files (code writes every run file)")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content if isinstance(content, str) else str(content), encoding="utf-8")
