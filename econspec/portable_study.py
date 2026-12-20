"""Package a completed EconSpec study and its pinned offline runtime.

The packer uses only the Python standard library. It never imports the supplied
runner or wheel, executes a record, or follows a path from the study manifest.
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import os
import re
import stat
import sys
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZIP_STORED, BadZipFile, ZipFile, ZipInfo

_FIXED = {"study.json", "results.json", "claims.csv", "index.html"}
_DIRS = {"models", "records"}
_TIME = (1980, 1, 1, 0, 0, 0)
_RESERVED = re.compile(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", re.IGNORECASE)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _pin(data, wanted, label):
    _require(
        isinstance(wanted, str) and re.fullmatch(r"[a-f0-9]{64}", wanted),
        f"Expected a lowercase SHA-256 for {label}.",
    )
    _require(_sha(data) == wanted, f"{label} SHA-256 differs from the registered digest.")


def _real(info):
    return not (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _directory(path):
    info = path.lstat()
    _require(_real(info) and stat.S_ISDIR(info.st_mode), f"Expected a real directory: {path}")


def _local(raw):
    """Do not resolve user-controlled symlink components on the way to a file."""
    path = Path(raw)
    _require(
        ".." not in path.parts and not (path.drive and not path.root),
        "Parent traversal and drive-relative paths are not allowed.",
    )
    path = path.absolute()
    # Darwin's system aliases are common even in tempfile.gettempdir().
    # Address their system targets directly, never follow a user-supplied link.
    if sys.platform == "darwin" and path.parts[1:2] in (("var",), ("tmp",)):
        path = Path("/private", *path.parts[1:])
    for parent in reversed(path.parents):
        _directory(parent)
    return path


def _read(path):
    info = path.lstat()
    _require(
        _real(info) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
        f"Expected a regular file with no links: {path}",
    )
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as stream:
        _require(os.path.samestat(info, os.fstat(stream.fileno())), "File changed before reading.")
        data = stream.read()
        after = os.fstat(stream.fileno())
        _require(
            len(data) == info.st_size == after.st_size
            and info.st_mtime_ns == after.st_mtime_ns
            and after.st_nlink == 1,
            "File changed while reading.",
        )
    return data


def _unique(pairs):
    values = {}
    for name, value in pairs:
        _require(name not in values, "Duplicate JSON field in the study manifest.")
        values[name] = value
    return values


def _study(root, manifest_sha256, runner_sha256):
    _directory(root)
    manifest = _read(root / "manifest.json")
    _pin(manifest, manifest_sha256, "Study manifest")
    header = json.loads(manifest.decode("utf-8"), object_pairs_hook=_unique)
    _require(
        isinstance(header, dict)
        and set(header) == {"format", "econspec_version", "tool_sha256", "files"}
        and header["format"] == "econspec.study.v1",
        "Unexpected study format.",
    )
    version = header["econspec_version"]
    _require(
        isinstance(version, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+){2}", version),
        "Expected a released EconSpec version.",
    )
    _require(header["tool_sha256"] == runner_sha256, "Study was built by a different runner.")
    inventory = header["files"]
    _require(
        isinstance(inventory, dict)
        and {p.name for p in root.iterdir()} == _FIXED | _DIRS | {"manifest.json"},
        "Unexpected study layout.",
    )
    # Enumerate the two known flat folders. Manifest keys are never opened.
    paths = {name: root / name for name in _FIXED}
    names = {}
    for folder in sorted(_DIRS):
        parent = root / folder
        _directory(parent)
        names[folder] = set()
        for child in parent.iterdir():
            _require(
                re.fullmatch(r"[a-z][a-z0-9_-]{0,47}\.json", child.name)
                and not _RESERVED.fullmatch(child.stem),
                "Invalid study member name.",
            )
            names[folder].add(child.name)
            paths[f"{folder}/{child.name}"] = child
    _require(names["models"] and names["records"] <= names["models"], "Orphan or missing models.")
    _require(inventory.keys() == paths.keys(), "Study inventory differs from the manifest.")
    members = {"study/manifest.json": manifest}
    verified = {}
    for name, path in sorted(paths.items()):
        data = _read(path)
        row = inventory[name]
        verified[name] = {"bytes": len(data), "sha256": _sha(data)}
        _require(
            isinstance(row, dict) and type(row.get("bytes")) is int and row == verified[name],
            f"Study file size or digest differs: {name}",
        )
        members[f"study/{name}"] = data
    # The supplied runner compares the manifest bytes, not just its JSON values.
    expected = {
        "format": "econspec.study.v1",
        "econspec_version": version,
        "tool_sha256": runner_sha256,
        "files": verified,
    }
    _require(
        manifest == (json.dumps(expected, indent=2) + "\n").encode(),
        "Manifest bytes differ from the study builder format.",
    )
    return version, members


def _wheel_paths(archive, metadata):
    """Validate names before accessing wheel data, including case-insensitive collisions."""
    files, seen, folders = set(), set(), set()
    for entry in archive.infolist():
        raw = entry.orig_filename
        _require(raw and raw == entry.filename, "Invalid wheel member name.")
        name = raw.removesuffix("/")
        parts = name.split("/")
        mode = stat.S_IFMT(entry.external_attr >> 16)
        directory = entry.is_dir()
        _require(
            parts[0] in {"econspec", metadata}
            and all(
                re.fullmatch(r"[A-Za-z0-9_+-][A-Za-z0-9_+.-]*", p)
                and not p.endswith(".")
                and not _RESERVED.fullmatch(p.split(".")[0])
                for p in parts
            ),
            "Unsafe wheel member path.",
        )
        _require(
            mode in (0, stat.S_IFDIR if directory else stat.S_IFREG)
            and not entry.flag_bits & 1
            and not entry.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "Wheel links, special files and encrypted entries are not supported.",
        )
        key = name.lower()
        _require(key not in seen, "Duplicate wheel member.")
        seen.add(key)
        folders.update("/".join(parts[:i]).lower() for i in range(1, len(parts)))
        if not directory:
            files.add(name)
    _require(not (folders & {name.lower() for name in files}), "Wheel file shadows a directory.")
    return files


def _wheel(data, name, version):
    base = f"econspec-{version}"
    _require(name == f"{base}-py3-none-any.whl", "Wheel name and study version disagree.")
    metadata = base + ".dist-info"
    record = metadata + "/RECORD"
    with ZipFile(io.BytesIO(data)) as archive:
        files = _wheel_paths(archive, metadata)
        _require(
            {"econspec/__init__.py", metadata + "/METADATA", metadata + "/WHEEL", record} <= files,
            "Missing wheel metadata or EconSpec package.",
        )
        meta = BytesParser().parsebytes(archive.read(metadata + "/METADATA"), headersonly=True)
        wheel = BytesParser().parsebytes(archive.read(metadata + "/WHEEL"), headersonly=True)
        _require(
            meta.get_all("Name") == ["econspec"]
            and meta.get_all("Version") == [version]
            and wheel.get_all("Tag") == ["py3-none-any"]
            and wheel.get_all("Root-Is-Purelib") == ["true"],
            "Wheel metadata differs.",
        )
        rows = csv.reader(io.StringIO(archive.read(record).decode("utf-8")), strict=True)
        remaining = set(files)
        for row in rows:
            _require(
                len(row) == 3 and row[0] in remaining, "Unknown or duplicate wheel RECORD row."
            )
            filename, digest, size = row
            remaining.remove(filename)
            if filename == record:
                _require(not digest and not size, "Unexpected digest for RECORD itself.")
                continue
            member = archive.read(filename)
            encoded = base64.urlsafe_b64encode(hashlib.sha256(member).digest()).rstrip(b"=")
            _require(
                digest == "sha256=" + encoded.decode("ascii") and size == str(len(member)),
                "Wheel RECORD hash or size mismatch.",
            )
        _require(not remaining, "Incomplete wheel RECORD.")


def _readme(wheel, version, wheel_pin, runner_pin, manifest_pin):
    return f"""# EconSpec {version} 离线研究包

此包包含原始研究目录 study/、配套的纯 Python wheel 和可信复算工具 research_package.py。
无须源代码仓库或网络。请在新目录中操作，使用带 venv 与 pip 的 Python 3.11 或更高版本。
建议复用研究者登记的 Python 版本和计算平台，以便逐字节比较数值记录。

## 先核对来源

请先用独立渠道留存的 SHA-256 核对 ZIP 原件和下表，再检查 SHA256SUMS。
文件摘要清单覆盖所有普通文件，清单本身除外。仅凭压缩包内部的摘要无法确认发布者身份。

| 文件 | 登记的 SHA-256 |
| --- | --- |
| {wheel} | `{wheel_pin}` |
| research_package.py | `{runner_pin}` |
| study/manifest.json | `{manifest_pin}` |

## 在解压后的根目录复算

以下命令适用于 macOS 或 Linux。若系统只有 sha256sum，第一条命令改用 sha256sum -c SHA256SUMS。
先确认每个文件都通过核对，再继续安装和复算。

```sh
shasum -a 256 -c SHA256SUMS
python3 -I -m venv .venv
.venv/bin/python -I -m pip --isolated install --no-index --no-deps --no-cache-dir ./{wheel}
.venv/bin/python -I research_package.py verify study --manifest-sha256 {manifest_pin}
```

Windows 可先用本地 SHA-256 工具逐项核对，再用 py -3 创建环境，将 .venv/bin/python 换成 .venv/Scripts/python.exe。
成功时终端 JSON 的 status 为 reproduced。此时可打开 study/index.html 查看中文报告。
study/study.json 保存研究设定，models 和 records 子目录分别存各场景的模型与实验记录。
失败、未确认与未判定也可能原样重现。复算成功仅表示归档内容可以重建，经济假设和命题仍须单独审查。
""".encode()


def _zip(members):
    # Explicit directories preserve a legitimately empty records/ folder.
    directories = {"study/", "study/models/", "study/records/"}
    stream = io.BytesIO()
    with ZipFile(stream, "w", compression=ZIP_STORED) as archive:
        for name in sorted(set(members) | directories):
            entry = ZipInfo(name, _TIME)
            entry.create_system = 3
            if name in directories:
                entry.external_attr = ((stat.S_IFDIR | 0o755) << 16) | 0x10
                archive.writestr(entry, b"")
            else:
                entry.external_attr = (stat.S_IFREG | 0o644) << 16
                archive.writestr(entry, members[name])
    return stream.getvalue()


def build(study, wheel, runner, output, *, wheel_sha256, manifest_sha256, runner_sha256):
    """Verify pinned inputs, then create a deterministic archive at a new path."""
    root, wheel, runner, output = map(_local, (study, wheel, runner, output))
    _directory(root)
    _require(
        not any(root.samefile(p) for p in output.parents), "Write the ZIP outside the study tree."
    )
    _require(not os.path.lexists(output), "Choose a new output file.")
    script = _read(runner)
    _pin(script, runner_sha256, "Runner")
    version, members = _study(root, manifest_sha256, runner_sha256)
    data = _read(wheel)
    _pin(data, wheel_sha256, "Wheel")
    _wheel(data, wheel.name, version)
    members[wheel.name] = data
    members["research_package.py"] = script
    members["README.md"] = _readme(
        wheel.name, version, wheel_sha256, runner_sha256, manifest_sha256
    )
    members["SHA256SUMS"] = "".join(
        f"{_sha(content)}  {name}\n" for name, content in sorted(members.items())
    ).encode("ascii")
    payload = _zip(members)
    with output.open("xb") as stream:
        stream.write(payload)
    return {
        "status": "packed",
        "econspec_version": version,
        "files": len(members),
        "archive_bytes": len(payload),
        "archive_sha256": _sha(payload),
        "checksums_sha256": _sha(members["SHA256SUMS"]),
        "manifest_sha256": manifest_sha256,
        "runner_sha256": runner_sha256,
        "wheel_sha256": wheel_sha256,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("study", "wheel", "runner", "output"):
        parser.add_argument("--" + field, type=Path, required=True)
    for field in ("wheel", "manifest", "runner"):
        parser.add_argument("--" + field + "-sha256", required=True)
    try:
        summary = build(**vars(parser.parse_args(argv)))
    except (
        OSError,
        ValueError,
        TypeError,
        BadZipFile,
        csv.Error,
        RecursionError,
        NotImplementedError,
    ) as exc:
        print(
            json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr
        )
        return 2
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
