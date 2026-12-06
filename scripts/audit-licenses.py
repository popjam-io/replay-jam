"""Inventory installed runtime metadata and preserve the packages' notice files.

Run after uv sync and npm ci in all three JS packages. This reports declarations
and copies notices, not a legal opinion. Optional wheels can be inspected without
installing or executing them with --optional-wheels DIR.
"""

import argparse
import hashlib
import importlib.metadata as metadata
import json
import platform
import re
import tomllib
import zipfile
from collections import defaultdict
from email.parser import BytesParser
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]
ALIASES = {
    "Apache 2.0": "Apache-2.0",
    "Apache License, Version 2.0": "Apache-2.0",
    "MIT License": "MIT",
    "3-Clause BSD License": "BSD-3-Clause",
}
CLASSIFIERS = {"MIT License": "MIT", "Apache Software License": "Apache-2.0", "ISC License (ISCL)": "ISC"}


def notice_name(path: str) -> bool:
    return bool(re.match(r"(?i)^(licen[cs]e|notice|copying|copyright)([._-]|$)", Path(path).name))


def declared_license(meta, name: str) -> str:
    value = meta.get("License-Expression") or meta.get("License")
    if value:
        value = value.strip()
        # This wheel's BSD declaration is disambiguated by its two-clause notice.
        if name == "pyasn1-modules" and value == "BSD":
            return "BSD-2-Clause"
        if len(value) < 150:
            return ALIASES.get(value, value)
    for classifier in meta.get_all("Classifier", []):
        if classifier.startswith("License ::"):
            last = classifier.rsplit(" :: ", 1)[-1]
            if last in CLASSIFIERS:
                return CLASSIFIERS[last]
    return "UNKNOWN"


def destination_key(name: str, version: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", f"{name}@{version}")


def copy_notice(source: Path, target: Path) -> dict:
    target.parent.mkdir(parents=True, exist_ok=True)
    data = source.read_bytes()
    target.write_bytes(data)
    return {"file": str(target), "sha256": hashlib.sha256(data).hexdigest()}


def python_inventory(project: dict, notice_dir: Path) -> list[dict]:
    scopes: dict[str, set[str]] = defaultdict(set)
    extras: dict[str, set[str]] = defaultdict(set)
    queue = [(Requirement(value), "runtime") for value in project["dependencies"]]
    for extra, values in project.get("optional-dependencies", {}).items():
        queue.extend((Requirement(value), f"optional:{extra}") for value in values)
    missing: dict[str, dict] = {}
    while queue:
        requirement, scope = queue.pop()
        name = canonicalize_name(requirement.name)
        requested = set(requirement.extras) | {""}
        if scope in scopes[name] and requested <= extras[name]:
            continue
        scopes[name].add(scope)
        extras[name] |= requested
        try:
            distribution = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            missing[name] = {
                "name": name,
                "version": None,
                "license": "NOT INSTALLED",
                "scopes": sorted(scopes[name]),
                "notices": [],
            }
            continue
        for value in distribution.requires or []:
            child = Requirement(value)
            if child.marker is None or any(child.marker.evaluate({"extra": extra}) for extra in extras[name]):
                queue.append((child, scope))
    result = []
    for name in sorted(scopes):
        if name in missing:
            result.append(missing[name])
            continue
        distribution = metadata.distribution(name)
        notices = []
        for path in distribution.files or []:
            if notice_name(str(path)):
                source = distribution.locate_file(path)
                if source.is_file():
                    # Preserve nested third-party notices shipped inside a wheel too.
                    suffix = Path(*Path(path).parts[1:])
                    target = notice_dir / "python" / destination_key(name, distribution.version) / suffix
                    notices.append(copy_notice(source, target))
        urls = distribution.metadata.get_all("Project-URL", [])
        result.append(
            {
                "name": name,
                "version": distribution.version,
                "license": declared_license(distribution.metadata, name),
                "scopes": sorted(scopes[name]),
                "project_urls": urls,
                "notices": notices,
            }
        )
    return result


def wheel_inventory(directory: Path | None, notice_dir: Path) -> list[dict]:
    if directory is None:
        return []
    result = []
    for path in sorted(directory.glob("*.whl")):
        with zipfile.ZipFile(path) as archive:
            info_path = next(name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))
            meta = BytesParser().parsebytes(archive.read(info_path))
            name, version = canonicalize_name(meta["Name"]), meta["Version"]
            notices = []
            for entry in archive.namelist():
                if not notice_name(entry) or entry.endswith("/"):
                    continue
                suffix = Path(*Path(entry).parts[1:])
                target = notice_dir / "python" / destination_key(name, version) / suffix
                target.parent.mkdir(parents=True, exist_ok=True)
                data = archive.read(entry)
                target.write_bytes(data)
                notices.append({"file": str(target), "sha256": hashlib.sha256(data).hexdigest()})
            result.append(
                {
                    "name": name,
                    "version": version,
                    "license": declared_license(meta, name),
                    "scopes": ["optional:postgres"],
                    "status": "inspected wheel, not installed",
                    "wheel": path.name,
                    "wheel_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "notices": notices,
                }
            )
    return result


def javascript_inventory(notice_dir: Path) -> list[dict]:
    result = []
    for directory in ("web", "packages/recorder", "renderer"):
        base = ROOT / directory
        lock = json.loads((base / "package-lock.json").read_text())
        for relative, item in sorted(lock["packages"].items()):
            if not relative:
                continue
            package = base / relative
            name = relative.rsplit("node_modules/", 1)[-1]
            installed = (package / "package.json").is_file()
            notices = []
            if installed:
                for source in sorted(package.iterdir()):
                    if source.is_file() and notice_name(source.name):
                        target = (
                            notice_dir / "javascript" / destination_key(name, item["version"]) / source.name
                        )
                        notices.append(copy_notice(source, target))
                rrweb_packages = {
                    "@rrweb/record",
                    "@rrweb/replay",
                    "@rrweb/types",
                    "@rrweb/utils",
                    "rrweb",
                    "rrdom",
                    "rrweb-snapshot",
                }
                if not notices and name in rrweb_packages and item["version"] == "2.3.1":
                    source = ROOT / "third_party/upstream/rrweb-2.3.1-LICENSE"
                    provenance = json.loads((ROOT / "third_party/upstream/provenance.json").read_text())[
                        "rrweb-2.3.1"
                    ]
                    if hashlib.sha256(source.read_bytes()).hexdigest() != provenance["sha256"]:
                        raise ValueError("The preserved rrweb upstream license hash changed")
                    target = notice_dir / "javascript" / destination_key(name, item["version"]) / "LICENSE"
                    notice = copy_notice(source, target)
                    notice["source"] = provenance["source"]
                    notices.append(notice)
                if name == "lucide-react":
                    source = ROOT / "third_party/upstream/feather-4.29.2-LICENSE"
                    target = (
                        notice_dir / "javascript" / destination_key(name, item["version"]) / "FEATHER-LICENSE"
                    )
                    notices.append(copy_notice(source, target))
            result.append(
                {
                    "name": name,
                    "version": item["version"],
                    "license": item.get("license", "UNKNOWN"),
                    "package": directory,
                    "scope": "build" if item.get("dev") else "runtime",
                    "optional": item.get("optional", False),
                    "installed": installed,
                    "source": item.get("resolved"),
                    "integrity": item.get("integrity"),
                    "notices": notices,
                }
            )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/dependency-licenses.json")
    parser.add_argument("--notices-dir", type=Path, default=ROOT / "third_party/licenses")
    parser.add_argument("--public-notices", type=Path, default=ROOT / "web/public/third-party-notices.txt")
    parser.add_argument(
        "--recorder-notices", type=Path, default=ROOT / "packages/recorder/THIRD_PARTY_NOTICES.txt"
    )
    parser.add_argument("--optional-wheels", type=Path)
    args = parser.parse_args()
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    python = python_inventory(project, args.notices_dir)
    optional = wheel_inventory(args.optional_wheels, args.notices_dir)
    inspected = {item["name"] for item in optional}
    python = [item for item in python if item["name"] not in inspected] + optional
    javascript = javascript_inventory(args.notices_dir)
    concerns = []
    for item in python + javascript:
        if item["license"] == "UNKNOWN":
            concerns.append(f"Unknown license: {item['name']} {item['version']}")
        required = (
            "runtime" in item.get("scopes", []) or item.get("scope") == "runtime" and item.get("installed")
        )
        if required and not item["notices"]:
            concerns.append(f"Runtime notice file absent: {item['name']} {item['version']}")
    # Browser delivery needs the full notices too, particularly the two OFL fonts.
    lines = [
        "Replay Jam browser dependencies",
        "",
        "The following third-party software and unmodified font files retain their original licenses.",
        "",
    ]
    seen = set()
    for item in javascript:
        if item["package"] not in {"web", "packages/recorder"} or item["scope"] != "runtime":
            continue
        key = (item["name"], item["version"])
        if key in seen:
            continue
        seen.add(key)
        lines += [
            f"=== {item['name']} {item['version']} ({item['license']}) ===",
            f"Source: {item['source']}",
            "",
        ]
        for notice in item["notices"]:
            lines += [Path(notice["file"]).read_text(errors="replace"), ""]
    args.public_notices.parent.mkdir(parents=True, exist_ok=True)
    args.public_notices.write_text("\n".join(lines))
    recorder_lines = [
        "Replay Jam recorder dependencies",
        "",
        "Original dependency licenses and copyright notices follow.",
        "",
    ]
    for item in javascript:
        if item["package"] != "packages/recorder" or item["scope"] != "runtime":
            continue
        recorder_lines += [
            f"=== {item['name']} {item['version']} ({item['license']}) ===",
            f"Source: {item['source']}",
            "",
        ]
        for notice in item["notices"]:
            recorder_lines += [Path(notice["file"]).read_text(errors="replace"), ""]
    args.recorder_notices.parent.mkdir(parents=True, exist_ok=True)
    args.recorder_notices.write_text("\n".join(recorder_lines))
    # Make the saved snapshot portable and avoid exposing local workstation paths.
    for item in python + javascript:
        for notice in item["notices"]:
            target = Path(notice["file"])
            notice["file"] = (
                str(target.relative_to(ROOT))
                if target.is_relative_to(ROOT)
                else str(target.relative_to(args.notices_dir))
            )
    report = {
        "scope": "Installed Python runtime graph and all three JavaScript lockfiles; build dependencies included for transparency. Optional wheel inspection does not execute wheel code.",
        "platform": {
            "python": platform.python_version(),
            "system": platform.system(),
            "machine": platform.machine(),
        },
        "python": sorted(python, key=lambda x: x["name"]),
        "javascript": javascript,
        "concerns": concerns,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {"python_packages": len(python), "javascript_entries": len(javascript), "concerns": concerns}
        )
    )
    if concerns:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
