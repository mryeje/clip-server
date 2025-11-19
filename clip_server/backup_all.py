#!/usr/bin/env python3
"""
backup_all.py

Snapshot a set of key scripts/files. Options:
- Provide files on the command line or via a list file (--list).
- Either create a timestamped/suffix subdirectory under a backup folder (default ./backups/<suffix>/...)
  OR copy files to a destination while appending a suffix to filenames (--append-suffix).
- Optionally create a zip of the backup.
- Optionally add an entry to a changelog and optionally commit the backup dir to git.

Examples:
  # backup files listed in scripts_to_backup.txt into backups/my-suffix/
  python backup_all.py --list scripts_to_backup.txt --suffix my-suffix

  # append suffix to filenames and copy into backups/snapshots/
  python backup_all.py --files a.py b.py --suffix v1 --append-suffix --dest backups/snapshots

  # create a zip and commit the backup dir into git
  python backup_all.py --list scripts_to_backup.txt --suffix release-2025-10-02 --zip --git-commit "backup: release-2025-10-02"
"""
from __future__ import annotations
import argparse
import os
import shutil
import sys
import datetime
import zipfile
import subprocess
from typing import List, Optional

def find_git_root(start: str = ".") -> Optional[str]:
    try:
        p = subprocess.run(["git", "-C", start, "rev-parse", "--show-toplevel"],
                           check=True, capture_output=True, text=True)
        return p.stdout.strip()
    except Exception:
        return None

def read_list_file(path: str) -> List[str]:
    files = []
    with open(path, "r", encoding="utf-8") as fh:
        for ln in fh:
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            files.append(s)
    return files

def ensure_parent_dir(path: str):
    d = os.path.dirname(path)
    if d and not os.path.exists(d):
        os.makedirs(d, exist_ok=True)

def copy_preserve_rel(src: str, dest_root: str, repo_root: str, append_suffix: Optional[str]=None) -> str:
    """
    Copy src into dest_root preserving relative path with respect to repo_root.
    If append_suffix provided, append to filename before extension: file_suffix.ext
    Returns destination path.
    """
    src_abs = os.path.abspath(src)
    try:
        rel = os.path.relpath(src_abs, repo_root)
    except Exception:
        rel = os.path.basename(src_abs)
    dest_path = os.path.join(dest_root, rel)
    if append_suffix:
        base, ext = os.path.splitext(os.path.basename(dest_path))
        newname = base + "_" + append_suffix + ext
        dest_path = os.path.join(os.path.dirname(dest_path), newname)
    ensure_parent_dir(dest_path)
    shutil.copy2(src_abs, dest_path)
    return dest_path

def make_zip_of_dir(dir_path: str, zip_path: str):
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(dir_path):
            for fn in files:
                full = os.path.join(root, fn)
                arcname = os.path.relpath(full, start=os.path.dirname(dir_path))
                zf.write(full, arcname=arcname)

def git_commit(path: str, message: str) -> bool:
    """
    Git-add and commit the given path (file or directory). Returns True on success.
    """
    try:
        subprocess.run(["git", "add", path], check=True)
        subprocess.run(["git", "commit", "-m", message], check=True)
        return True
    except subprocess.CalledProcessError as e:
        print("git commit failed:", e, file=sys.stderr)
        return False

def main():
    p = argparse.ArgumentParser(description="Backup a set of files with a common suffix or into a named snapshot directory.")
    p.add_argument("--files", nargs="*", help="List of files to back up")
    p.add_argument("--list", help="Text file with files to back up (one per line). Lines starting with # ignored")
    p.add_argument("--dest", default="backups", help="Destination folder root (default: ./backups)")
    p.add_argument("--suffix", required=True, help="Suffix/name for this snapshot (e.g. v1, 2025-10-02, release-1)")
    p.add_argument("--append-suffix", action="store_true", help="Append suffix to filenames instead of creating subdir")
    p.add_argument("--zip", action="store_true", help="Create a zip archive of the snapshot")
    p.add_argument("--git-commit", nargs="?", const="backup: snapshot", help="If set, git-add and commit the snapshot directory with optional commit message")
    p.add_argument("--changelog", default=None, help="Path to changelog file to append (default: <dest>/backup_log.md)")
    p.add_argument("--repo-root", default=".", help="Repository root (used to preserve relative paths). Default: current directory or git root if detected.")
    args = p.parse_args()

    files: List[str] = []
    if args.list:
        if not os.path.exists(args.list):
            print("List file not found:", args.list, file=sys.stderr)
            sys.exit(2)
        files.extend(read_list_file(args.list))
    if args.files:
        files.extend(args.files)

    if not files:
        print("No files specified. Use --files or --list.", file=sys.stderr)
        sys.exit(2)

    # prefer git root as repo_root if available
    gitroot = find_git_root(args.repo_root)
    repo_root = gitroot if gitroot else os.path.abspath(args.repo_root)

    # prepare destination
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    if args.append_suffix:
        dest_root = os.path.abspath(args.dest)
    else:
        # create named subdir to group this snapshot
        dest_root = os.path.abspath(os.path.join(args.dest, args.suffix + "_" + timestamp))
    os.makedirs(dest_root, exist_ok=True)

    copied = []
    for f in files:
        if not os.path.exists(f):
            print(f"Warning: file not found, skipping: {f}", file=sys.stderr)
            continue
        try:
            dest = copy_preserve_rel(f, dest_root, repo_root, append_suffix=(args.suffix if args.append_suffix else None))
            copied.append((f, dest))
        except Exception as e:
            print(f"Failed to copy {f}: {e}", file=sys.stderr)

    if not copied:
        print("No files were copied. Exiting.", file=sys.stderr)
        sys.exit(1)

    # Optional zip
    zip_path = None
    if args.zip:
        zip_name = f"{args.suffix}_{timestamp}.zip"
        zip_path = os.path.abspath(os.path.join(args.dest if args.append_suffix else os.path.dirname(dest_root), zip_name))
        make_zip_of_dir(dest_root if not args.append_suffix else dest_root, zip_path)
        print("Created zip:", zip_path)

    # Changelog entry
    changelog_path = args.changelog or os.path.join(os.path.abspath(args.dest), "backup_log.md")
    entry_ts = datetime.datetime.now().isoformat(sep=" ", timespec="seconds")
    with open(changelog_path, "a", encoding="utf-8") as ch:
        ch.write(f"- {entry_ts}  snapshot: {args.suffix}\n")
        if args.append_suffix:
            ch.write(f"  appended-suffix -> files copied into: {os.path.abspath(args.dest)}\n")
        else:
            ch.write(f"  snapshot-dir -> {os.path.abspath(dest_root)}\n")
        for src, dst in copied:
            ch.write(f"    - {src} -> {dst}\n")
        if zip_path:
            ch.write(f"  zip: {zip_path}\n")
        ch.write("\n")
    print("Wrote changelog entry to:", changelog_path)

    # Optional git commit (commits the snapshot dir or zip path)
    if args.git_commit:
        commit_target = zip_path if zip_path else (dest_root if not args.append_suffix else os.path.abspath(args.dest))
        commit_msg = args.git_commit if isinstance(args.git_commit, str) and args.git_commit.strip() else f"backup: snapshot {args.suffix}"
        # ensure path is added relative to git repo
        git_root = find_git_root(repo_root)
        if not git_root:
            print("No git repo found; cannot git-commit the snapshot.", file=sys.stderr)
        else:
            # compute path relative to git root
            rel_target = os.path.relpath(commit_target, start=git_root)
            print("Git-committing:", rel_target)
            success = git_commit(rel_target, commit_msg)
            if success:
                print("Git commit succeeded.")
            else:
                print("Git commit failed.", file=sys.stderr)

    print("Backup finished. Files copied:", len(copied))
    for src, dst in copied:
        print("  ", src, "->", dst)

if __name__ == "__main__":
    main()