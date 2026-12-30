"""Opt in to scoped Folder Limit 1.0.7 in a single Obsidian Vault.

Run with the selected Vault closed. Only the upstream release and its
Obsidian community-install variant are supported. The plugin itself is
not bundled. No settings or enabled-plugin lists are changed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path


UPSTREAM = "f32dd1bc5036bad245bc362c0342c4ea0db666d4af423585e439b0f1d7de786f"
COMMUNITY = "611c1bdffb0ed5315bf2331f103e089bea3381dc4176b72fbf45e82c0ea5f71b"
SCOPED = "820480ee301cbd77d4511468777654c419232bbdbc7fb479ded78b2b85c48276"
COMMENT = b"\n/* nosourcemap */"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def adapt(data: bytes) -> bytes:
    version = digest(data)
    if version == SCOPED:
        return data
    if version == UPSTREAM:
        data += COMMENT
    if digest(data) != COMMUNITY:
        raise ValueError("Unsupported or edited Folder Limit build. Expected upstream 1.0.7.")
    # Retain the upstream settings, context menu, state and virtual-row filter.
    # Bridge supplies an ordered list only for managed Literature Radar folders.
    replacements = (
        ('if(!i||!("children"in i))return;',
         'if(!i||!("children"in i)||\n'
         " !this.app.plugins.plugins['literature-radar-bridge']?.canLimitFolder?.(i,this.settings.limit))return;"),
        ("let i=Object.getPrototypeOf(t);",
         "\n // Local integration: Bridge supplies the complete date-ordered list for managed folders only.\n"
         " const i=this;\n i.limitSortedItems=(folder,items)=>items;\n"),
        ("typeof i.getSortedFolderItems", "typeof i.limitSortedItems"),
        ("getSortedFolderItems(r){", "limitSortedItems(r){"),
        ("w={limit:5}", "w={limit:8}"),
        ('setPlaceholder("5")', 'setPlaceholder("8")'),
    )
    for old, new in replacements:
        if data.count(old.encode()) != 1:
            raise ValueError("Unexpected upstream structure")
        data = data.replace(old.encode(), new.encode())
    if digest(data) != SCOPED:
        raise ValueError("Adapted plugin failed integrity check")
    return data


def install(vault: Path, *, check: bool = False) -> dict:
    vault = vault.expanduser().resolve(strict=True)
    obsidian = vault / ".obsidian"
    plugins = obsidian / "plugins"
    folder = plugins / "folder-limit"
    manifest = folder / "manifest.json"
    script = folder / "main.js"
    backups = obsidian / "literature-radar-backups"
    if any(p.is_symlink() for p in (obsidian, plugins, folder, manifest, script, backups)):
        raise ValueError("Refusing symlinks in plugin or backup paths")
    meta = json.loads(manifest.read_text(encoding="utf-8"))
    if meta.get("id") != "folder-limit" or meta.get("version") != "1.0.7":
        raise ValueError("Install Folder Limit 1.0.7 first")
    original = script.read_bytes()
    updated = adapt(original)
    if updated == original:
        return {"status": "ALREADY_SCOPED"}
    if check:
        return {"status": "SUPPORTED"}
    backups.mkdir(mode=0o700, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix="folder-limit-1.0.7-", dir=backups)) / "main.js"
    backup.write_bytes(original)
    if backup.read_bytes() != original:
        raise OSError("Could not verify plugin backup")
    fd, tmp = tempfile.mkstemp(prefix=".scoped-", dir=folder)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(updated)
        if script.is_symlink() or script.read_bytes() != original:
            raise ValueError("Folder Limit changed during installation")
        os.replace(tmp, script)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return {"status": "SCOPED", "backup": str(backup)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", type=Path, required=True, help="Vault containing Folder Limit 1.0.7")
    parser.add_argument("--check", action="store_true", help="Verify compatibility without writing")
    args = parser.parse_args()
    try:
        print(json.dumps(install(args.vault, check=args.check), indent=2))
    except (ValueError, OSError) as error:
        parser.error(str(error))
