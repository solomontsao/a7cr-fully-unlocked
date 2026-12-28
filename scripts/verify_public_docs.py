"""Verify the current documentation and the unmodified, indexed R2 payloads.

Standard library only. Reads the local checkout without starting an application
or running any code in the archives. The historical manifest is immutable.
Only indexed files are checked. Additional files are outside this comparison.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
INDEX = "docs/validation/sd260-firstframe/manifest.json"
LEDGER = "docs/validation/public-docs.json"
INDEX_DIGEST = "498d6568154991378bf05a68bcc17d19339485dbe7e82acb2cb4bdcae0b7b7f0"
LEDGER_DIGEST = "8b3d1b06d82e5ed8cf699626c41961f5e0764c7aac0bf42da0adb28781341957"
SAMPLES = "docs/examples/sd260/"
INPUTS = ("A7CR6.BIN", "six-reset-r2.BIN", "six-slot-r2.a7crproject")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def checked(root, name, expected):
    path = PurePosixPath(name)
    require(not path.is_absolute() and str(path) == name and ".." not in path.parts
            and "\\" not in name and ":" not in name, "Invalid entry")
    f = root / path
    require(f.is_file() and f.resolve() == f and not f.is_symlink(),
            "Not a regular checkout file: " + name)
    require(sha256(f.read_bytes()).hexdigest() == expected, "Content mismatch: " + name)
    return f


def check_examples(paths, index):
    members = 0
    for path in paths:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            require(len(set(names)) == len(names) and z.testzip() is None,
                    "Archive is incomplete: " + path.name)
            members += len(names)
            for filename in INPUTS:
                matches = [n for n in names if PurePosixPath(n).name == filename]
                require(len(matches) == 1 and
                        sha256(z.read(matches[0])).hexdigest() == index[SAMPLES + filename],
                        "Sample differs: " + path.name + " / " + filename)
    return members


def verify(root=ROOT, originals=None):
    original = json.loads(checked(root, INDEX, INDEX_DIGEST).read_bytes())
    revisions = json.loads(checked(root, LEDGER, LEDGER_DIGEST).read_bytes())
    files = original["files"]
    changed = revisions["documents"]
    require(original["bound_files"] == len(files) == 1515
            and original["installable"] is False
            and original["firmware_approved"] is False, "Wrong historical snapshot")
    require(revisions["schema"] == "public-documents/1"
            and revisions["original_index_sha256"] == INDEX_DIGEST
            and set(changed) < set(files)
            and len(changed) == revisions["count"] == 61, "Document list differs")
    additions = revisions["added_documents"]
    require(set(additions) == {"AGENTS.md", "docs/LOCAL-RELEASE.zh-CN.md"}
            and set(additions).isdisjoint(files), "Release policy list differs")
    for name, digest in additions.items():
        checked(root, name, digest)
    archives = []
    for name, expected in files.items():
        if name in changed:
            row = changed[name]
            require(name.endswith((".md", ".html")) and row["previous"] == expected
                    and row["current"] != expected, "Not a documentation change: " + name)
            if originals is not None:
                checked(originals, name, expected)
            expected = row["current"]
        p = checked(root, name, expected)
        if name.startswith(SAMPLES) and name.endswith(".zip"):
            archives.append(p)
    require(len(archives) == 7, "Kit list differs")
    return {
        "verified_files_from_previous_tree": len(files) + 1,
        "unchanged_including_original_index": len(files) - len(changed) + 1,
        "revised_documents": len(changed),
        "new_policy_documents": len(additions),
        "optional_originals_compared": len(changed) if originals is not None else 0,
        "r2_archives": len(archives),
        "members_checked": check_examples(archives, files),
        "matched_example_inputs": len(INPUTS) * len(archives),
        "historical_experiments_rerun": False,
        "firmware_approved": False,
        "camera_accessed": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-docs", type=Path,
                        help="Optional local archive of the former documentation only")
    args = parser.parse_args()
    try:
        data = verify(originals=args.original_docs.resolve() if args.original_docs else None)
    except (KeyError, OSError, ValueError, zipfile.BadZipFile) as e:
        print("Verification failed:", e, file=sys.stderr)
        sys.exit(1)
    print(json.dumps(data, sort_keys=True, indent=2))
