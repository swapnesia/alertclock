"""Validate a release request and build its source archive; no credentials or writes to GitHub."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tomllib
from zipfile import ZIP_DEFLATED, ZipFile


PROJECTS = {
    "swapnesia/alertclock": ("alertclock", "alertclock"),
    "swapnesia/reviewreceipt": ("reviewreceipt", "reviewreceipt"),
    "swapnesia/vex-import-receipt": ("vex-import-receipt", "vex-receipt"),
}
REQUEST = ".github/release-request.json"
CONTROL = {".github/portfolio_release.py", ".github/workflows/portfolio-release.yml"}
VERSION = r"(?:0|[1-9][0-9]{0,3})\.(?:0|[1-9][0-9]{0,3})\.(?:0|[1-9][0-9]{0,3})"
SHA = r"[0-9a-f]{40}"


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON key")
        out[key] = value
    return out


def git(*args):
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE).stdout


def changed(before, after):
    return set(git("diff", "--name-only", "-z", "--no-renames", before, after, "--").decode().split("\0"))


def request_bytes(data, repository, version, before):
    if len(data) > 5000:
        raise ValueError("request is too large")
    request = json.loads(data, object_pairs_hook=unique)
    if not isinstance(request, dict) or set(request) != {"repository", "version", "previous_version", "notes"}:
        raise ValueError("request has unexpected fields")
    if (request["repository"], request["version"], request["previous_version"]) != (repository, version, before):
        raise ValueError("request must match repository and both committed versions")
    notes = request["notes"]
    if not isinstance(notes, str) or not 20 <= len(notes) <= 2000 or notes != notes.strip():
        raise ValueError("notes must be plain text, 20 to 2000 characters")
    if any(not (char.isprintable() or char == "\n") for char in notes) or any(char in notes for char in "<>@"):
        raise ValueError("notes cannot include controls, HTML or mentions")
    if tuple(map(int, version.split("."))) <= tuple(map(int, before.split("."))):
        raise ValueError("version must increase")
    return request


def metadata(raw, name):
    project = tomllib.loads(raw.decode())["project"]
    if project["name"] != name or not re.fullmatch(VERSION, project["version"]):
        raise ValueError("pyproject name or version is not supported")
    return project["version"]


def plan(event, repository, sha):
    name, cli = PROJECTS[repository]
    before = event["before"]
    if (event["repository"]["full_name"] != repository or event["ref"] != "refs/heads/main"
            or event["after"] != sha or not re.fullmatch(SHA, sha)
            or not re.fullmatch(SHA, before) or not int(before, 16)
            or event.get("forced") is not False or event.get("deleted") is not False):
        raise ValueError("not a normal push to the allowed repository's main")
    if git("rev-parse", "HEAD").decode().strip() != sha:
        raise ValueError("checkout is not the triggering commit")
    git("merge-base", "--is-ancestor", before, sha)
    same_push = changed(before, sha)
    version = metadata(git("show", f"{sha}:pyproject.toml"), name)
    out = {"release": False, "name": name, "cli": cli, "version": version, "sha": sha}
    if REQUEST not in same_push:
        return out
    if same_push & CONTROL:
        raise ValueError("install or change workflow and request releases in different pushes")
    if REQUEST not in changed(f"{sha}^", sha):
        raise ValueError("request must be changed in the head commit")
    if len(git("rev-list", "--parents", "-n", "1", sha).decode().split()) != 2:
        raise ValueError("release request must be a single-parent commit")
    old_version = metadata(git("show", f"{before}:pyproject.toml"), name)
    out["notes"] = request_bytes(git("show", f"{sha}:{REQUEST}"), repository, version, old_version)["notes"]
    out["release"] = True
    return out


def archive_source(path, name, version, sha):
    with ZipFile(path, "x", ZIP_DEFLATED, compresslevel=9) as archive:
        for line in git("ls-tree", "-rz", "--full-tree", sha).split(b"\0"):
            if not line:
                continue
            object_spec, raw = line.split(b"\t", 1)
            mode, kind, key = object_spec.decode().split()
            value = raw.decode()
            rel = PurePosixPath(value)
            if rel.is_absolute() or ".." in rel.parts or value != rel.as_posix() or "\\" in value:
                raise ValueError("unsafe project path")
            if mode not in ("100644", "100755") or kind != "blob" or any(
                item in {".env", ".git", ".netrc", ".npmrc", ".pypirc", "id_rsa", "id_ed25519"}
                or item.startswith(".env.") or item.endswith((".pem", ".key", ".p12"))
                for item in rel.parts
            ):
                raise ValueError("non-regular or potentially private source file")
            if value != REQUEST:
                archive.writestr(f"{name}-{version}/{value}", git("cat-file", "blob", key))


def build(plan_path, out):
    plan = json.loads(plan_path.read_text())
    name, version, sha = (plan[k] for k in ("name", "version", "sha"))
    if not plan["release"] or (name, plan["cli"]) not in PROJECTS.values() or not re.fullmatch(VERSION, version):
        raise ValueError("invalid package plan")
    wheel_name = name.replace("-", "_") + f"-{version}-py3-none-any.whl"
    wheel = out / wheel_name
    source = out / f"{name}-{version}-source.zip"
    if list(out.iterdir()) != [wheel] or wheel.is_symlink() or not wheel.is_file():
        raise ValueError("expected exactly one universal wheel before packaging")
    archive_source(source, name, version, sha)
    (out / "release-notes.txt").write_text(plan["notes"] + "\n")
    sums = "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in (source, wheel))
    (out / "SHA256SUMS.txt").write_text(sums)


def main():
    parser = argparse.ArgumentParser()
    handlers = parser.add_subparsers(dest="command", required=True)
    a = handlers.add_parser("plan")
    a.add_argument("plan", type=Path)
    a = handlers.add_parser("build")
    a.add_argument("plan", type=Path)
    a.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "plan":
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        out = plan(event, os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_SHA"])
        args.plan.write_text(json.dumps(out))
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as log:
            for key in ("release", "name", "cli", "version"):
                print(f"{key}={str(out[key]).lower()}", file=log)
    else:
        build(args.plan, args.output)


if __name__ == "__main__":
    main()
