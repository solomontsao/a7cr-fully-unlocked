#!/usr/bin/env python3
"""Capture and verify a current, caller-scoped build input snapshot.

This module uses only the standard library and never runs a build or toolchain.
Dependency files are supplied by the caller, not inferred from source regexes.
Even a complete snapshot does not bind an earlier or later build to its inputs.
See ``--help`` and the accompanying review for the JSON specification.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
from typing import Any


SPEC_SCHEMA = "build-input-spec/v1"
MANIFEST_SCHEMA = "build-input-manifest/v1"
KINDS = {"source", "generated_text", "response_file", "metadata"}
PHASES = {"present_snapshot", "before_build", "after_build", "unknown"}


class ManifestError(ValueError):
    """The declaration, filesystem, or manifest cannot be verified."""


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _object(value: Any, label: str, allowed: set[str]) -> dict:
    if not isinstance(value, dict) or any(not isinstance(k, str) for k in value):
        raise ManifestError(f"{label} must be an object")
    unknown = set(value) - allowed
    if unknown:
        raise ManifestError(f"{label} has unknown fields: {sorted(unknown)}")
    return value


def _list(value: Any, label: str) -> list:
    if not isinstance(value, list):
        raise ManifestError(f"{label} must be an array")
    return value


def _string(value: Any, label: str, *, empty: bool = False) -> str:
    if not isinstance(value, str) or (not empty and not value) or "\0" in value:
        raise ManifestError(f"{label} must be {'a' if empty else 'a nonempty'} string")
    return value


def _relative(value: Any, label: str, *, directory: bool = False) -> str:
    value = _string(value, label)
    if directory and value == ".":
        return value
    if ("\\" in value or ":" in value or any(ord(c) < 32 for c in value)
            or value.startswith("/") or str(PurePosixPath(value)) != value
            or any(c in ("", ".", "..") for c in value.split("/"))):
        raise ManifestError(f"{label} must be a normalized relative POSIX path: {value!r}")
    return value


def _identifier(value: Any, label: str) -> str:
    value = _string(value, label)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", value) or value in (".", ".."):
        raise ManifestError(f"{label} is not a safe identifier")
    return value


def _unique(values: list[str], label: str) -> None:
    if len(values) != len(set(values)):
        raise ManifestError(f"duplicate {label}")


def normalize_spec(spec: dict) -> dict:
    """Validate and normalize declarations, without reading or executing them."""
    spec = _object(spec, "spec", {"schema", "capture_phase", "inputs", "required_inputs",
                                  "closure", "commands", "toolchains"})
    if spec.get("schema") != SPEC_SCHEMA:
        raise ManifestError(f"spec.schema must be {SPEC_SCHEMA!r}")
    phase = _string(spec.get("capture_phase", "unknown"), "capture_phase")
    if phase not in PHASES:
        raise ManifestError("invalid capture_phase")
    inputs = []
    for item in _list(spec.get("inputs", []), "inputs"):
        item = _object(item, "input", {"path", "kind"})
        kind = _string(item.get("kind", "source"), "input.kind")
        if kind not in KINDS:
            raise ManifestError("invalid input.kind")
        inputs.append({"path": _relative(item.get("path"), "input.path"), "kind": kind})
    _unique([i["path"] for i in inputs], "input path")
    required = [_relative(p, "required_input") for p in
                _list(spec.get("required_inputs", []), "required_inputs")]
    _unique(required, "required input")
    closure = _object(spec.get("closure", {"strategy": "declared_inputs"}), "closure",
                      {"strategy", "paths", "files"})
    strategy = closure.get("strategy")
    if strategy == "declared_inputs":
        if set(closure) != {"strategy"}:
            raise ManifestError("declared_inputs closure only accepts strategy")
        normalized_closure = {"strategy": strategy}
    elif strategy == "full_source_tree":
        if set(closure) != {"strategy", "paths"}:
            raise ManifestError("full_source_tree requires paths and permits no exclusions")
        paths = [_relative(p, "tree path", directory=True)
                 for p in _list(closure.get("paths"), "closure.paths")]
        if not paths:
            raise ManifestError("full_source_tree needs at least one path")
        _unique(paths, "tree path")
        for i, path in enumerate(paths):
            if any(other == "." or path.startswith(other + "/")
                   for j, other in enumerate(paths) if i != j):
                raise ManifestError("overlapping full_source_tree paths")
        normalized_closure = {"strategy": strategy, "paths": sorted(paths)}
    elif strategy == "dependency_files":
        if set(closure) != {"strategy", "files"}:
            raise ManifestError("dependency_files requires files")
        files = []
        for item in _list(closure.get("files"), "closure.files"):
            item = _object(item, "dependency file", {"path", "format", "cwd"})
            if item.get("format") != "make":
                raise ManifestError("only the explicit make dependency format is supported")
            files.append({"path": _relative(item.get("path"), "dependency path"),
                          "format": "make",
                          "cwd": _relative(item.get("cwd", "."), "dependency cwd", directory=True)})
        if not files:
            raise ManifestError("dependency_files needs at least one file")
        _unique([f["path"] for f in files], "dependency file")
        normalized_closure = {"strategy": strategy, "files": sorted(files, key=lambda i: i["path"])}
    else:
        raise ManifestError("invalid closure.strategy")
    toolchains = []
    for item in _list(spec.get("toolchains", []), "toolchains"):
        item = _object(item, "toolchain", {"id", "path", "version_text"})
        path = _string(item.get("path"), "toolchain.path")
        if path.startswith("/"):
            if ("\\" in path or any(ord(c) < 32 for c in path)
                    or str(PurePosixPath(path)) != path
                    or any(p in ("", ".", "..") for p in path.split("/")[1:])):
                raise ManifestError("toolchain.path must be normalized")
        else:
            path = _relative(path, "toolchain.path")
        toolchains.append({"id": _identifier(item.get("id"), "toolchain.id"), "path": path,
                           "version_text": _string(item.get("version_text", ""),
                                                   "toolchain.version_text", empty=True)})
    _unique([t["id"] for t in toolchains], "toolchain id")
    _unique([t["path"] for t in toolchains], "toolchain path")
    tool_ids = {t["id"] for t in toolchains}
    commands = []
    for item in _list(spec.get("commands", []), "commands"):
        item = _object(item, "command", {"id", "argv", "cwd", "environment", "toolchain", "response_files"})
        argv = [_string(s, "argument", empty=True) for s in _list(item.get("argv"), "argv")]
        if not argv or not argv[0]:
            raise ManifestError("command.argv needs a nonempty executable argument")
        env = item.get("environment", {})
        if not isinstance(env, dict):
            raise ManifestError("command.environment must be an object")
        environment = {}
        for k, v in env.items():
            k = _string(k, "environment key")
            if "=" in k:
                raise ManifestError("environment key contains equals")
            environment[k] = _string(v, "environment value", empty=True)
        responses = [_relative(p, "response file") for p in
                     _list(item.get("response_files", []), "response_files")]
        _unique(responses, "command response file")
        command = {"id": _identifier(item.get("id"), "command.id"), "argv": argv,
                   "cwd": _relative(item.get("cwd", "."), "command.cwd", directory=True),
                   "environment": environment, "response_files": sorted(responses)}
        if "toolchain" in item:
            tool_id = _identifier(item["toolchain"], "command.toolchain")
            if tool_id not in tool_ids:
                raise ManifestError(f"command references unknown toolchain {tool_id!r}")
            command["toolchain"] = tool_id
        commands.append(command)
    _unique([c["id"] for c in commands], "command id")
    return {"schema": SPEC_SCHEMA, "capture_phase": phase,
            "inputs": sorted(inputs, key=lambda i: i["path"]), "required_inputs": sorted(required),
            "closure": normalized_closure, "commands": commands,
            "toolchains": sorted(toolchains, key=lambda i: i["id"])}


def _root(root: os.PathLike | str) -> Path:
    path = Path(root)
    if path.is_symlink():
        raise ManifestError("root must not be a symlink")
    try:
        path = path.resolve(strict=True)
    except OSError as exc:
        raise ManifestError(f"unavailable root: {exc}") from exc
    if not path.is_dir():
        raise ManifestError("root is not a directory")
    return path


def _no_symlinks(path: Path) -> None:
    # This is also repeated around reads; O_NOFOLLOW protects the leaf open.
    current = Path(path.anchor)
    for component in path.parts[1:]:
        current /= component
        try:
            mode = current.lstat().st_mode
        except OSError as exc:
            raise ManifestError(f"missing or inaccessible path {current}: {exc}") from exc
        if stat.S_ISLNK(mode):
            raise ManifestError(f"symlink path is forbidden: {current}")


def _local(root: Path, relative: str, *, directory: bool = False) -> Path:
    path = root if relative == "." else root.joinpath(*relative.split("/"))
    _no_symlinks(path)
    mode = path.stat().st_mode
    if directory and not stat.S_ISDIR(mode):
        raise ManifestError(f"not a directory: {relative}")
    if not directory and not stat.S_ISREG(mode):
        raise ManifestError(f"not a regular file: {relative}")
    return path


def _identity(info: os.stat_result) -> tuple:
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def _read_stable(path: Path) -> bytes:
    """Read a regular file and reject replacement or mutation during the read."""
    _no_symlinks(path)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise ManifestError(f"not a regular file: {path}")
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
        with os.fdopen(fd, "rb") as stream:
            opened = os.fstat(stream.fileno())
            if _identity(before) != _identity(opened):
                raise ManifestError(f"file replaced while opening: {path}")
            raw = stream.read()
            after = os.fstat(stream.fileno())
        _no_symlinks(path)
        if (_identity(before) != _identity(after)
                or _identity(before) != _identity(path.lstat()) or len(raw) != before.st_size):
            raise ManifestError(f"file changed while reading: {path}")
    except OSError as exc:
        raise ManifestError(f"cannot read {path}: {exc}") from exc
    return raw


def _text(raw: bytes, label: str) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ManifestError(f"{label} must be UTF-8 text") from exc


def parse_make_dependencies(text: str) -> list[str]:
    """Read a conservative make depfile dialect, refusing ambiguous syntax.

    Supports backslash escapes/line continuations, comments, $$, multiple rules,
    and empty phony rules. Variables, recipes, order-only prerequisites, and
    double-colon rules are refused. Targets are not build inputs.
    """
    text = text.replace("\\\r\n", " ").replace("\\\n", " ")
    dependencies = []
    have_rule = False
    for line in text.splitlines():
        if line.startswith("\t"):
            raise ManifestError("dependency file recipes are unsupported")
        targets, prerequisites, token = [], [], []
        destination = targets
        colon = False
        index = 0
        def finish() -> None:
            if token:
                destination.append("".join(token))
                token.clear()
        while index < len(line):
            char = line[index]
            if char == "\\":
                index += 1
                if index == len(line):
                    raise ManifestError("trailing escape in dependency file")
                token.append(line[index])
            elif char == "$":
                index += 1
                if index == len(line) or line[index] != "$":
                    raise ManifestError("make variable expansion is unsupported")
                token.append("$")
            elif char == "#":
                break
            elif char == ":":
                if colon:
                    raise ManifestError("extra colon in dependency file")
                finish()
                colon = True
                destination = prerequisites
            elif char == "|" or char == ";":
                raise ManifestError("unsupported dependency file syntax")
            elif char.isspace():
                finish()
            else:
                token.append(char)
            index += 1
        finish()
        if not targets and not prerequisites and not colon:
            continue
        if not colon or not targets:
            raise ManifestError("dependency file rule requires a target and colon")
        have_rule = True
        dependencies.extend(prerequisites)
    if not have_rule or not dependencies:
        raise ManifestError("dependency file contains no prerequisites")
    return sorted(set(dependencies))


def _tree_files(root: Path, relative: str) -> list[str]:
    directory = _local(root, relative, directory=True)
    found = []
    for entry in sorted(os.scandir(directory), key=lambda e: e.name):
        path = entry.name if relative == "." else relative + "/" + entry.name
        _relative(path, "discovered path")
        if entry.is_symlink():
            raise ManifestError(f"symlink tree entry is forbidden: {path}")
        if entry.is_dir(follow_symlinks=False):
            found.extend(_tree_files(root, path))
        elif entry.is_file(follow_symlinks=False):
            found.append(path)
        else:
            raise ManifestError(f"non-regular tree entry is forbidden: {path}")
    return found


def _measure(root: Path, spec: dict) -> dict:
    roles: dict[str, set[str]] = defaultdict(set)
    tree_members: dict[str, list[str]] = {}
    dependency_contents: dict[str, bytes] = {}
    for item in spec["inputs"]:
        roles[item["path"]].add(item["kind"])
    closure = spec["closure"]
    if closure["strategy"] == "full_source_tree":
        for relative in closure["paths"]:
            tree_members[relative] = _tree_files(root, relative)
            for path in tree_members[relative]:
                roles[path].add("tree_member")
    elif closure["strategy"] == "dependency_files":
        for item in closure["files"]:
            _local(root, item["cwd"], directory=True)
            path = item["path"]
            roles[path].add("dependency_file")
            dependency_contents[path] = _read_stable(_local(root, path))
            text = _text(dependency_contents[path], path)
            for dep in parse_make_dependencies(text):
                dep = _relative(dep, "dependency prerequisite")
                if item["cwd"] != ".":
                    dep = item["cwd"] + "/" + dep
                roles[dep].add("dependency_input")
    for command in spec["commands"]:
        _local(root, command["cwd"], directory=True)
        for path in command["response_files"]:
            roles[path].add("response_file")
    missing = set(spec["required_inputs"]) - set(roles)
    if missing:
        raise ManifestError(f"required inputs are not captured: {sorted(missing)}")
    measured_paths = {relative: _local(root, relative) for relative in roles}
    tool_paths = {tool["id"]: (Path(tool["path"]) if tool["path"].startswith("/")
                               else _local(root, tool["path"])) for tool in spec["toolchains"]}
    observed = {}
    for path in list(measured_paths.values()) + list(tool_paths.values()):
        _no_symlinks(path)
        observed[path] = _identity(path.lstat())
    files = []
    for relative in sorted(roles):
        raw = _read_stable(measured_paths[relative])
        if relative in dependency_contents and raw != dependency_contents[relative]:
            raise ManifestError(f"dependency file changed during measurement: {relative}")
        item = {"path": relative, "roles": sorted(roles[relative]),
                "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                "mode": stat.S_IMODE(measured_paths[relative].stat().st_mode)}
        if roles[relative] & {"generated_text", "response_file", "dependency_file"}:
            item["text"] = _text(raw, relative)
        files.append(item)
    toolchains = []
    for tool in spec["toolchains"]:
        path = tool_paths[tool["id"]]
        raw = _read_stable(path)
        toolchains.append({**tool, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                           "mode": stat.S_IMODE(path.stat().st_mode),
                           "version_text_source": "caller_provided_not_executed"})
    for path, identity in observed.items():
        _no_symlinks(path)
        if identity != _identity(path.lstat()):
            raise ManifestError(f"file changed during measurement: {path}")
    for relative, members in tree_members.items():
        if members != _tree_files(root, relative):
            raise ManifestError(f"tree membership changed during measurement: {relative}")
    return {"files": files, "toolchains": toolchains}


def capture_manifest(root: os.PathLike | str, spec: dict) -> dict:
    """Capture a current snapshot twice; fail if bytes or tree membership drift."""
    root = _root(root)
    spec = normalize_spec(spec)
    first = _measure(root, spec)
    second = _measure(root, spec)
    if first != second:
        raise ManifestError("inputs changed during capture; snapshot is not stable")
    strategy = spec["closure"]["strategy"]
    complete = strategy in {"full_source_tree", "dependency_files"}
    closure_scope = {"strategy": strategy, "declaration": spec["closure"],
                     "basis": ("all regular files under explicitly declared roots; no exclusions"
                               if strategy == "full_source_tree" else
                               "caller-supplied dependency files; dependency closure is not independently proven"
                               if strategy == "dependency_files" else
                               "explicit inputs only; transitive closure is not claimed")}
    manifest = {"schema": MANIFEST_SCHEMA,
                "captured_at_utc": datetime.now(timezone.utc).isoformat(),
                "spec": spec, "spec_sha256": _digest(spec), **second,
                "closure_scope": closure_scope, "snapshot_complete": complete,
                "build_performed": False, "build_binding_verified": False,
                "provenance": {"status": "complete_snapshot" if complete else "partial_snapshot",
                               "capture_phase": spec["capture_phase"],
                               "build_provenance": "unbound",
                               "meaning": "Current declared-scope snapshot only; no prior or future build is certified.",
                               "response_files": "caller-declared; not recursively expanded",
                               "toolchain_scope": "executable bytes only; dynamic libraries, SDKs and environment outside declarations are not inferred"}}
    manifest["manifest_sha256"] = _digest(manifest)
    return manifest


def verify_manifest(root: os.PathLike | str, manifest: dict, *, expected_spec: dict | None = None) -> dict:
    """Reject malformed, changed or scope-drifted snapshots; never execute tools."""
    if not isinstance(manifest, dict) or manifest.get("schema") != MANIFEST_SCHEMA:
        raise ManifestError("unsupported manifest schema")
    unsigned = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    if manifest.get("manifest_sha256") != _digest(unsigned):
        raise ManifestError("manifest integrity digest mismatch")
    if expected_spec is not None and normalize_spec(expected_spec) != manifest.get("spec"):
        raise ManifestError("expected declaration differs from captured spec")
    current = capture_manifest(root, manifest.get("spec"))
    ignored = {"captured_at_utc", "manifest_sha256"}
    expected = {k: v for k, v in manifest.items() if k not in ignored}
    measured = {k: v for k, v in current.items() if k not in ignored}
    if expected != measured:
        changed = [key for key in set(expected) | set(measured) if expected.get(key) != measured.get(key)]
        raise ManifestError(f"snapshot drift or invalid manifest fields: {sorted(changed)}")
    return {"schema": "build-input-verification/v1", "verified": True,
            "manifest_sha256": manifest["manifest_sha256"],
            "file_count": len(current["files"]), "toolchain_count": len(current["toolchains"]),
            "closure_scope": current["closure_scope"], "snapshot_complete": current["snapshot_complete"],
            "build_performed": False, "build_binding_verified": False,
            "provenance_status": current["provenance"]["status"]}


def _load(path: str) -> dict:
    def no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict:
        result = {}
        for key, value in pairs:
            if key in result:
                raise ManifestError(f"duplicate JSON key: {key}")
            result[key] = value
        return result
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=no_duplicate_keys)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ManifestError(f"cannot load JSON {path}: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("capture", help="capture current inputs without running a build")
    capture.add_argument("--root", required=True)
    capture.add_argument("--spec", required=True)
    capture.add_argument("--output", required=True)
    verify = commands.add_parser("verify", help="verify bytes, scope, metadata and toolchain identities")
    verify.add_argument("--root", required=True)
    verify.add_argument("--manifest", required=True)
    verify.add_argument("--spec", help="optional expected spec; detects changed command/version intent")
    args = parser.parse_args(argv)
    try:
        if args.command == "capture":
            output = Path(args.output).absolute()
            for component in (output, *output.parents):
                if component.is_symlink():
                    raise ManifestError(f"symlink output path is forbidden: {component}")
            output = output.resolve(strict=False)
            if output.exists() or output.is_symlink():
                raise ManifestError("output must be a new file, kept outside the captured source trees")
            root = _root(args.root)
            spec = normalize_spec(_load(args.spec))
            try:
                relative = output.relative_to(root).as_posix()
            except ValueError:
                relative = None
            if relative and spec["closure"]["strategy"] == "full_source_tree":
                for tree in spec["closure"]["paths"]:
                    if tree == "." or relative.startswith(tree + "/"):
                        raise ManifestError("manifest output must be outside captured source trees")
            result = capture_manifest(root, spec)
            output.parent.mkdir(parents=True, exist_ok=True)
            _no_symlinks(output.parent)
            with output.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, ensure_ascii=False, sort_keys=True, indent=2)
                stream.write("\n")
            print(json.dumps({"manifest": str(output), "manifest_sha256": result["manifest_sha256"],
                              "file_count": len(result["files"]),
                              "snapshot_complete": result["snapshot_complete"],
                              "build_binding_verified": False}, sort_keys=True))
        else:
            result = verify_manifest(args.root, _load(args.manifest),
                                     expected_spec=_load(args.spec) if args.spec else None)
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    except (ManifestError, OSError, TypeError) as exc:
        print(f"build-input-manifest: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
