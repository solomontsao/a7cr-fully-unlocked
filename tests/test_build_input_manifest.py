"""Host-only manifest checks with ordinary temporary text files, no builds."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts/build_input_manifest.py"
MODULE_SPEC = importlib.util.spec_from_file_location("build_input_manifest", MODULE_PATH)
M = importlib.util.module_from_spec(MODULE_SPEC)
MODULE_SPEC.loader.exec_module(M)


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ordinary-build-inputs-")
        self.base = Path(self.temporary.name).resolve()
        self.root = self.base / "project"
        self.root.mkdir()
        self.write("source/main.txt", "ordinary source\n")
        self.write("source/helper.txt", "ordinary helper\n")
        self.write("source/.options", "hidden configuration\n")
        self.write("generated/build.txt", "ordinary generated text\r\n")
        self.write("metadata/options.rsp", "--option 'ordinary text'\n")
        self.write("metadata/all.d", "output: source/main.txt source/helper.txt\n")
        self.write("tools/text-tool", "ordinary executable identity, never executed\n")

    def tearDown(self):
        self.temporary.cleanup()

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path

    def spec(self, strategy="declared_inputs"):
        closure = {"strategy": strategy}
        if strategy == "full_source_tree":
            closure["paths"] = ["source"]
        elif strategy == "dependency_files":
            closure["files"] = [{"path": "metadata/all.d", "format": "make", "cwd": "."}]
        return {"schema": M.SPEC_SCHEMA, "capture_phase": "present_snapshot",
                "inputs": [{"path": "source/main.txt", "kind": "source"},
                           {"path": "generated/build.txt", "kind": "generated_text"}],
                "required_inputs": ["source/main.txt"], "closure": closure,
                "commands": [{"id": "ordinary-transform", "argv": ["text-tool", "@metadata/options.rsp"],
                              "cwd": ".", "environment": {"ORDINARY_MODE": "recorded"},
                              "toolchain": "ordinary-tool", "response_files": ["metadata/options.rsp"]}],
                "toolchains": [{"id": "ordinary-tool", "path": "tools/text-tool",
                                "version_text": "caller-provided ordinary version"}]}

    def test_declared_roundtrip_preserves_exact_generated_text_and_command_metadata(self):
        manifest = M.capture_manifest(self.root, self.spec())
        result = M.verify_manifest(self.root, manifest, expected_spec=self.spec())
        self.assertTrue(result["verified"])
        record = next(f for f in manifest["files"] if f["path"] == "generated/build.txt")
        self.assertEqual(record["text"], "ordinary generated text\r\n")
        self.assertEqual(record["sha256"], hashlib.sha256(record["text"].encode()).hexdigest())
        self.assertEqual(manifest["spec"]["commands"][0]["environment"], {"ORDINARY_MODE": "recorded"})
        self.assertFalse(manifest["snapshot_complete"])
        self.assertFalse(manifest["build_binding_verified"])
        self.assertFalse(manifest["build_performed"])

    def test_tree_discovery_and_addition_removal_detection(self):
        manifest = M.capture_manifest(self.root, self.spec("full_source_tree"))
        self.assertTrue(manifest["snapshot_complete"])
        self.assertIn("source/.options", [f["path"] for f in manifest["files"]])
        self.assertIn("source/helper.txt", [f["path"] for f in manifest["files"]])
        added = self.write("source/new-helper.txt", "added source\n")
        with self.assertRaises(M.ManifestError):
            M.verify_manifest(self.root, manifest)
        added.unlink()
        (self.root / "source/helper.txt").unlink()
        with self.assertRaises(M.ManifestError):
            M.verify_manifest(self.root, manifest)

    def test_dependencies_are_supplied_and_measured(self):
        manifest = M.capture_manifest(self.root, self.spec("dependency_files"))
        helper = next(f for f in manifest["files"] if f["path"] == "source/helper.txt")
        self.assertIn("dependency_input", helper["roles"])
        self.assertTrue(manifest["snapshot_complete"])
        self.assertIn("not independently proven", manifest["closure_scope"]["basis"])
        self.write("metadata/all.d", "output: source/main.txt\n")
        with self.assertRaises(M.ManifestError):
            M.verify_manifest(self.root, manifest)

    def test_required_omitted_helper_refused(self):
        spec = self.spec()
        spec["required_inputs"].append("source/helper.txt")
        with self.assertRaisesRegex(M.ManifestError, "required inputs"):
            M.capture_manifest(self.root, spec)
        spec["closure"] = {"strategy": "full_source_tree", "paths": ["source"]}
        M.capture_manifest(self.root, spec)

    def test_missing_declared_input_refused(self):
        spec = self.spec()
        spec["inputs"].append({"path": "source/absent.txt"})
        with self.assertRaises(M.ManifestError):
            M.capture_manifest(self.root, spec)

    def test_drift_in_each_declared_role_and_tool_refused(self):
        for path in ["source/main.txt", "generated/build.txt", "metadata/options.rsp", "tools/text-tool"]:
            with self.subTest(path=path):
                original = (self.root / path).read_bytes()
                manifest = M.capture_manifest(self.root, self.spec())
                (self.root / path).write_bytes(original + b"changed\n")
                with self.assertRaises(M.ManifestError):
                    M.verify_manifest(self.root, manifest)
                (self.root / path).write_bytes(original)

    def test_command_environment_and_version_intent_mismatch_refused(self):
        manifest = M.capture_manifest(self.root, self.spec())
        variants = [self.spec(), self.spec(), self.spec()]
        variants[0]["commands"][0]["argv"].append("--changed")
        variants[1]["commands"][0]["environment"]["ORDINARY_MODE"] = "changed"
        variants[2]["toolchains"][0]["version_text"] = "changed caller version"
        for spec in variants:
            with self.subTest(spec=spec):
                with self.assertRaises(M.ManifestError):
                    M.verify_manifest(self.root, manifest, expected_spec=spec)

    def test_integrity_digest_does_not_allow_forged_scope_or_binding(self):
        manifest = M.capture_manifest(self.root, self.spec())
        for field in ["snapshot_complete", "build_binding_verified", "build_performed"]:
            with self.subTest(field=field):
                changed = copy.deepcopy(manifest)
                changed[field] = True
                changed["manifest_sha256"] = M._digest({k: v for k, v in changed.items() if k != "manifest_sha256"})
                with self.assertRaises(M.ManifestError):
                    M.verify_manifest(self.root, changed)

    def test_noncanonical_paths_refused(self):
        for path in ["../outside.txt", "/absolute.txt", "./source/main.txt", "source//main.txt",
                     "source/../main.txt", "source/./main.txt", "source\\main.txt", "C:/main.txt",
                     "source/main.txt/", "source/\nmain.txt"]:
            with self.subTest(path=path):
                spec = self.spec()
                spec["inputs"][0]["path"] = path
                with self.assertRaises(M.ManifestError):
                    M.capture_manifest(self.root, spec)

    def test_explicit_duplicate_and_overlapping_tree_roots_refused(self):
        spec = self.spec()
        spec["inputs"].append(copy.deepcopy(spec["inputs"][0]))
        with self.assertRaises(M.ManifestError):
            M.capture_manifest(self.root, spec)
        for paths in [["source", "source"], [".", "source"], ["source", "source/sub"]]:
            with self.subTest(paths=paths):
                spec = self.spec("full_source_tree")
                spec["closure"]["paths"] = paths
                with self.assertRaises(M.ManifestError):
                    M.capture_manifest(self.root, spec)

    def test_symlink_input_parent_tree_tool_and_root_refused(self):
        target = self.base / "outside.txt"
        target.write_text("outside ordinary text\n", encoding="utf-8")
        alias = self.root / "source/alias.txt"
        alias.symlink_to(target)
        spec = self.spec()
        spec["inputs"].append({"path": "source/alias.txt"})
        with self.assertRaises(M.ManifestError):
            M.capture_manifest(self.root, spec)
        with self.assertRaises(M.ManifestError):
            M.capture_manifest(self.root, self.spec("full_source_tree"))
        alias.unlink()
        (self.root / "alias").symlink_to(self.root / "source", target_is_directory=True)
        spec["inputs"][-1]["path"] = "alias/main.txt"
        with self.assertRaises(M.ManifestError):
            M.capture_manifest(self.root, spec)
        tool = self.root / "tools/text-tool"
        tool.unlink()
        tool.symlink_to(target)
        with self.assertRaises(M.ManifestError):
            M.capture_manifest(self.root, self.spec())
        root_alias = self.base / "root-alias"
        root_alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(M.ManifestError):
            M.capture_manifest(root_alias, self.spec())

    def test_dependency_parser_supports_escapes_continuations_comments_and_phony_rules(self):
        text = ("out: source/main.txt source/space\\ name.txt " + "\\" + "\n"
                " source/hash\\#name.txt source/cash$$name.txt # comment\nsource/main.txt:\n")
        self.assertEqual(M.parse_make_dependencies(text), ["source/cash$name.txt", "source/hash#name.txt",
                                                         "source/main.txt", "source/space name.txt"])
        self.assertEqual(M.parse_make_dependencies("out: source/main.txt" + "\\" + "\nsource/helper.txt"),
                         ["source/helper.txt", "source/main.txt"])

    def test_dependency_ambiguous_syntax_and_escape_refused(self):
        for text in ["no colon", "target:", "target: $(INPUT)", "target:: source/main.txt",
                     "target: source/main.txt | generated.txt", "target: source/main.txt; recipe",
                     "target: source/main.txt\n\trecipe", "target: source/main.txt \\"]:
            with self.subTest(text=text):
                with self.assertRaises(M.ManifestError):
                    M.parse_make_dependencies(text)
        for dep in ["../outside.txt", "/outside.txt", "source/../main.txt"]:
            with self.subTest(dep=dep):
                self.write("metadata/all.d", "output: " + dep + "\n")
                with self.assertRaises(M.ManifestError):
                    M.capture_manifest(self.root, self.spec("dependency_files"))

    def test_depfile_cwd_is_explicit_and_not_inferred(self):
        self.write("metadata/all.d", "output: main.txt helper.txt\n")
        spec = self.spec("dependency_files")
        spec["closure"]["files"][0]["cwd"] = "source"
        manifest = M.capture_manifest(self.root, spec)
        self.assertIn("source/helper.txt", [f["path"] for f in manifest["files"]])

    def test_invalid_generated_utf8_refused(self):
        (self.root / "generated/build.txt").write_bytes(b"\xff")
        with self.assertRaises(M.ManifestError):
            M.capture_manifest(self.root, self.spec())

    def test_present_and_retrospective_snapshots_never_claim_a_build(self):
        for phase in M.PHASES:
            with self.subTest(phase=phase):
                spec = self.spec("full_source_tree")
                spec["capture_phase"] = phase
                manifest = M.capture_manifest(self.root, spec)
                self.assertFalse(manifest["build_performed"])
                self.assertFalse(manifest["build_binding_verified"])
                self.assertEqual(manifest["provenance"]["build_provenance"], "unbound")

    def test_external_tool_identity_is_hashed_without_execution(self):
        spec = self.spec()
        tool = self.base / "external-text-tool"
        tool.write_text("ordinary external tool identity\n", encoding="utf-8")
        spec["toolchains"][0]["path"] = str(tool)
        manifest = M.capture_manifest(self.root, spec)
        self.assertEqual(manifest["toolchains"][0]["sha256"], hashlib.sha256(tool.read_bytes()).hexdigest())
        self.assertEqual(manifest["toolchains"][0]["version_text_source"], "caller_provided_not_executed")

    def test_mode_drift_refused(self):
        path = self.root / "source/main.txt"
        manifest = M.capture_manifest(self.root, self.spec())
        path.chmod(path.stat().st_mode ^ 0o100)
        with self.assertRaises(M.ManifestError):
            M.verify_manifest(self.root, manifest)

    def test_second_pass_cross_file_mutation_is_refused(self):
        spec = self.spec("full_source_tree")
        original = M._read_stable
        helper_reads = 0
        def read(path):
            nonlocal helper_reads
            result = original(path)
            if Path(path).name == "main.txt":
                helper_reads += 1
                if helper_reads == 2:
                    self.write("source/helper.txt", "changed after helper read in pass two\n")
            return result
        with patch.object(M, "_read_stable", side_effect=read):
            with self.assertRaises(M.ManifestError):
                M.capture_manifest(self.root, spec)
        self.assertEqual(helper_reads, 2)

    def test_tree_membership_mutation_during_second_pass_is_refused(self):
        spec = self.spec("full_source_tree")
        original = M._read_stable
        tool_reads = 0
        def read(path):
            nonlocal tool_reads
            result = original(path)
            if Path(path).name == "text-tool":
                tool_reads += 1
                if tool_reads == 2:
                    self.write("source/late.txt", "late tree member\n")
            return result
        with patch.object(M, "_read_stable", side_effect=read):
            with self.assertRaises(M.ManifestError):
                M.capture_manifest(self.root, spec)
        self.assertEqual(tool_reads, 2)

    def run_cli(self, arguments):
        output, error = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            code = M.main(arguments)
        return code, output.getvalue(), error.getvalue()

    def test_cli_roundtrip_exclusive_output_and_drift_status(self):
        spec = self.base / "spec.json"
        spec.write_text(json.dumps(self.spec("full_source_tree")), encoding="utf-8")
        manifest = self.base / "manifest.json"
        args = ["capture", "--root", str(self.root), "--spec", str(spec), "--output", str(manifest)]
        code, out, err = self.run_cli(args)
        self.assertEqual((code, err), (0, ""))
        self.assertFalse(json.loads(out)["build_binding_verified"])
        self.assertEqual(self.run_cli(args)[0], 2)
        verify = ["verify", "--root", str(self.root), "--manifest", str(manifest), "--spec", str(spec)]
        self.assertEqual(self.run_cli(verify)[0], 0)
        self.write("source/main.txt", "drifted\n")
        self.assertEqual(self.run_cli(verify)[0], 2)

    def test_cli_rejects_output_under_tree_via_parent_or_symlink(self):
        spec = self.base / "spec.json"
        spec.write_text(json.dumps(self.spec("full_source_tree")), encoding="utf-8")
        (self.root / "outside").mkdir()
        (self.base / "output-alias").symlink_to(self.root / "source", target_is_directory=True)
        for output in [self.root / "source/manifest.json", self.root / "outside/../source/manifest.json",
                       self.base / "output-alias/manifest.json"]:
            with self.subTest(output=output):
                code, _, _ = self.run_cli(["capture", "--root", str(self.root), "--spec", str(spec),
                                          "--output", str(output)])
                self.assertEqual(code, 2)
                self.assertFalse((self.root / "source/manifest.json").exists())

    def test_duplicate_json_keys_refused(self):
        path = self.base / "duplicate.json"
        path.write_text('{"schema":"one","schema":"two"}', encoding="utf-8")
        with self.assertRaisesRegex(M.ManifestError, "duplicate JSON key"):
            M._load(str(path))


if __name__ == "__main__":
    unittest.main()
