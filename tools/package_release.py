"""Assemble a local release from an explicit allowlist after verification."""
from __future__ import annotations

import ast
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import zipfile


ROOT = Path(__file__).resolve().parents[1]
VERSION = "2.0.0"
EXES = ("FineOps周报助手.exe", "FineOpsCLI.exe")


def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def read_json(name):
    return json.loads((ROOT / "test-results" / name).read_text(encoding="utf-8"))


def verified_test_count(log, tests, inputs):
    files = sorted(tests.glob("test_*.py"))
    if log.stat().st_mtime_ns < max(p.stat().st_mtime_ns for p in [*inputs, *files]):
        raise RuntimeError("Test results predate the current sources")
    expected = set()
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for cls in tree.body:
            if isinstance(cls, ast.ClassDef):
                expected.update(f"{path.stem}.{cls.name}.{fn.name}" for fn in cls.body
                                if isinstance(fn, ast.FunctionDef) and fn.name.startswith("test_"))
    text = log.read_text(encoding="utf-8-sig")
    runs = re.findall(r"^Ran (\d+) tests? in .+$", text, re.MULTILINE)
    passed = re.findall(r"^test_\w+ \(([\w.]+)\)", text, re.MULTILINE)
    if (not expected or set(passed) != expected or len(passed) != len(expected)
            or runs != [str(len(expected))] or text.rstrip().splitlines()[-1] != "OK"):
        raise RuntimeError("The complete verbose test suite must pass before packaging")
    return len(expected)


def main():
    from PyInstaller.archive.readers import CArchiveReader
    revision = subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"], cwd=ROOT, text=True).strip()
    integration = read_json("packaged-integration.json")
    desktop = read_json("desktop-verification.json")
    if not integration["success"] or not desktop["success"]:
        raise RuntimeError("Packaged integration and desktop verification must pass first")
    exe_hashes = {name: sha(ROOT / "dist" / name) for name in EXES}
    if desktop["exe_sha256"] != exe_hashes[EXES[0]]:
        raise RuntimeError("Desktop verification refers to a different executable")
    if integration["sha256"] != exe_hashes[EXES[1]]:
        raise RuntimeError("Integration verification refers to a different executable")
    inputs = [ROOT / "weekly_load_report.py", *sorted(ROOT.glob("fineops_*.py")),
              ROOT / "requirements.txt", ROOT / "requirements-build.txt",
              ROOT / "build" / "FineOps周报填报.spec", ROOT / "build" / "version_info.txt",
              *sorted(p for p in (ROOT / "assets").glob("*") if p.is_file())]
    test_count = verified_test_count(ROOT / "test-results" / "unittest.log", ROOT / "tests", inputs)
    if min((ROOT / "dist" / n).stat().st_mtime_ns for n in EXES) < max(p.stat().st_mtime_ns for p in inputs):
        raise RuntimeError("Executables predate the current build inputs")
    archive_checks = {}
    forbidden = {"config.json", "feishu_ledger.json", "pressure_store.json", "user_count_store.json", "peak-task-result.json", "scheduler-state.json", "scheduler.sqlite"}
    modules = {p.stem for p in ROOT.glob("fineops_*.py")}
    for name in EXES:
        archive = CArchiveReader(str(ROOT / "dist" / name))
        entries = list(archive.toc)
        for entry in entries:
            path = Path(entry.replace("\\", "/"))
            if path.name in forbidden or path.suffix.lower() in {".xlsx", ".log", ".cookie", ".key", ".pem"} or "feishu_profile" in path.parts:
                raise RuntimeError(f"Runtime data found in archive: {entry}")
        bundled_modules = archive.open_embedded_archive("PYZ.pyz").toc
        if not modules.issubset(bundled_modules):
            raise RuntimeError("Missing project modules in executable")
        resources = [x for x in entries if x.startswith("customtkinter")]
        if not any(x.endswith(".json") for x in resources) or not any(x.endswith(".otf") for x in resources):
            raise RuntimeError("Missing CustomTkinter theme/font assets")
        archive_checks[name] = {"runtime_data_absent": True, "modules": sorted(modules), "ui_resource_count": len(resources)}
    manifest = {
        "version": VERSION,
        "source_base": revision,
        "assembled_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(),
        "build_completed_at": dt.datetime.fromtimestamp(max((ROOT / "dist" / n).stat().st_mtime for n in EXES), dt.timezone(dt.timedelta(hours=8))).isoformat(),
        "source_sha256": {p.relative_to(ROOT).as_posix(): sha(p) for p in inputs},
        "exe_sha256": exe_hashes, "archive_checks": archive_checks,
        "validation": {"automated_tests_passed": test_count, "desktop": True, "packaged_cli_loopback": True},
    }
    release = ROOT / "release" / f"FineOps-{VERSION}"
    release.mkdir(parents=True, exist_ok=True)
    for name in EXES:
        shutil.copy2(ROOT / "dist" / name, release / name)
    (release / "docs").mkdir(exist_ok=True)
    for doc in sorted((ROOT / "docs").glob("*.md")):
        shutil.copy2(doc, release / "docs" / doc.name)
    readme = (ROOT / "README.md").read_text(encoding="utf-8").replace(
        "](FineOps项目交接文档.md)", f"](https://github.com/Smile-Arc/FineOps-weekly-report/blob/{revision}/FineOps项目交接文档.md)")
    (release / "README.md").write_text(readme, encoding="utf-8")
    guide = (ROOT / "docs" / "用户操作说明.md").read_text(encoding="utf-8").replace(
        "](测试与验收.md)", "](docs/测试与验收.md)").replace(
        "](../README.md)", "](README.md)")
    (release / "使用说明.md").write_text(guide, encoding="utf-8")
    manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    (ROOT / "test-results" / "build-manifest.json").write_text(manifest_text, encoding="utf-8")
    (release / "build-manifest.json").write_text(manifest_text, encoding="utf-8")
    allowed = {*EXES, "README.md", "使用说明.md", "build-manifest.json", "SHA256SUMS.txt",
               *("docs/" + p.name for p in (ROOT / "docs").glob("*.md"))}
    files = sorted(p for p in release.rglob("*") if p.is_file())
    if any(p.relative_to(release).as_posix() not in allowed for p in files):
        raise RuntimeError("Unexpected file in release directory; refusing to package it")
    for doc in release.rglob("*.md"):
        for ref in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
            if "://" not in ref and not ref.startswith("#") and not (doc.parent / ref.split("#")[0]).exists():
                raise RuntimeError(f"Broken local document link in {doc.name}: {ref}")
    sums = "".join(f"{sha(p)}  {p.relative_to(release).as_posix()}\n" for p in files if p.name != "SHA256SUMS.txt")
    (release / "SHA256SUMS.txt").write_text(sums, encoding="utf-8")
    archive_path = release.parent / f"{release.name}.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(p for p in release.rglob("*") if p.is_file()):
            bundle.write(path, path.relative_to(release.parent).as_posix())
    with zipfile.ZipFile(archive_path) as bundle:
        if bundle.testzip() is not None:
            raise RuntimeError("ZIP CRC verification failed")
        for path in sorted(p for p in release.rglob("*") if p.is_file()):
            if hashlib.sha256(bundle.read(path.relative_to(release.parent).as_posix())).hexdigest() != sha(path):
                raise RuntimeError("ZIP member hash mismatch")
    archive_path.with_suffix(".zip.sha256").write_text(f"{sha(archive_path)}  {archive_path.name}\n", encoding="utf-8")
    print(json.dumps({"directory": str(release), "zip": str(archive_path), "zip_sha256": sha(archive_path), "files": len(files) + (not any(p.name == 'SHA256SUMS.txt' for p in files)), "archive_checks": archive_checks}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
