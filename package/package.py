"""Writes a release's archives (docs/specification.md §13): package.py PLAN, which package.bzl writes.

The runtime archive has the runtime, the documents, the schemas, the example, the licences of all that it carries, an SBOM (SPDX 2.3) and a
manifest of its files. The relink archive has what glibc's and FriBidi's licence (LGPL-2.1) asks for: the objects and libraries that the
native programs are linked from, the two libraries' sources, and the commands that link them. The manifest is written beside the
archives too.

The same inputs give the same bytes: files go in by name, each owned by 0 with its mode and the time 0, and are compressed by the
zstd of deps.lock's Python on one thread.
"""

import hashlib
import io
import json
import os
import sys
import tarfile
from compression import zstd

# Where each library's archive has its licence.
LICENCES = {
    "zlib": ["LICENSE"], "openssl": ["LICENSE.txt"], "nghttp2": ["COPYING"], "curl": ["COPYING"], "libpng": ["LICENSE"],
    "libjpeg-turbo": ["LICENSE.md", "README.ijg"], "lcms2": ["LICENSE"], "freetype": ["LICENSE.TXT", "docs/FTL.TXT"], "harfbuzz": ["COPYING"],
    "fribidi": ["COPYING"], "brotli": ["LICENSE"], "woff2": ["LICENSE"], "glibc": ["COPYING.LESSERv2", "LICENSES"],
}
# What of deps.lock the runtime has in it beside those libraries, and how.
CARRIED = {
    "noto-sans": "resources/fonts", "noto-serif": "resources/fonts", "noto-sans-mono": "resources/fonts",
    "noto-sans-arabic": "resources/fonts", "noto-naskh-arabic": "resources/fonts", "noto-sans-hebrew": "resources/fonts",
    "noto-serif-hebrew": "resources/fonts", "ca-bundle": "resources/ca-bundle.pem",
    "tzdata": "resources/intl.dat", "cldr-json": "resources/intl.dat",
    "public-suffix-list": "flint_supervisor and flint_worker", "rattle": "flint_supervisor and flint_worker",
    "c-toolchain": "GCC's runtime libraries (libgcc, libstdc++) in flint and the helpers, by the GCC Runtime Library Exception",
}
# Programs, by their paths in the archive; every other file is data.
EXECUTABLE = {"flint", "flint_supervisor", "flint_worker", "flint_network", "flint_codec"}
SOURCES = {"fribidi": ".tar.xz", "glibc": ".tar"}


def fail(message):
    sys.exit("package.py: " + message)


def read(path):
    with open(path, "rb") as file:
        return file.read()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def as_json(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def mode_of(path):
    return 0o755 if path in EXECUTABLE or path.endswith(".sh") else 0o644


def archive(folder, files, level):
    """The bytes of a compressed tar of `files`, by their paths, in one folder."""
    folders = {folder}
    for path in files:
        parts = path.split("/")[:-1]
        folders.update("/".join([folder, *parts[:i + 1]]) for i in range(len(parts)))
    entries = [(name, None) for name in folders] + [(f"{folder}/{path}", path) for path in files]
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, path in sorted(entries):
            entry = tarfile.TarInfo(name)
            if path is None:
                entry.type, entry.mode = tarfile.DIRTYPE, 0o755
                tar.addfile(entry)
            else:
                entry.size, entry.mode = len(files[path]), mode_of(path)
                tar.addfile(entry, io.BytesIO(files[path]))
    options = {zstd.CompressionParameter.compression_level: level, zstd.CompressionParameter.checksum_flag: 1}
    return zstd.compress(out.getvalue(), options=options), len(out.getvalue())


def member(archive_path, name):
    """A file of a source archive, whose folder at the top is left out of its name."""
    with tarfile.open(archive_path) as tar:
        for entry in tar:
            if entry.isfile() and entry.name.split("/", 1)[-1] == name:
                return tar.extractfile(entry).read()
    fail(f"{archive_path} has no {name}")


def package_of(entry):
    """An entry of deps.lock as an SPDX package."""
    name = entry["name"]
    known = {"Zlib", "Apache-2.0", "MIT", "curl", "libpng-2.0", "FTL", "MIT-Modern-Variant", "LGPL-2.1-or-later", "OFL-1.1", "MPL-2.0", "IJG AND BSD-3-Clause AND Zlib"}
    licence = entry["license"]
    out = {
        "SPDXID": "SPDXRef-" + name, "name": name, "versionInfo": entry["version"], "downloadLocation": entry["url"], "filesAnalyzed": False,
        "checksums": [{"algorithm": "SHA256", "checksumValue": entry["sha256"]}],
        "licenseConcluded": licence if licence in known else "NOASSERTION", "licenseDeclared": licence if licence in known else "NOASSERTION",
        "copyrightText": "NOASSERTION", "comment": "In " + CARRIED[name] if name in CARRIED else "Linked statically into the native programs",
    }
    if licence not in known:
        out["licenseComments"] = licence
    if entry.get("commit"):
        out["sourceInfo"] = "commit " + entry["commit"]
    return out


def sbom(release, build, commit, created, entries):
    packages = [{
        "SPDXID": "SPDXRef-flint", "name": "flint", "versionInfo": release, "downloadLocation": "NOASSERTION", "filesAnalyzed": False,
        "licenseConcluded": "Apache-2.0", "licenseDeclared": "Apache-2.0", "copyrightText": "NOASSERTION", "sourceInfo": f"commit {commit}, build {build}",
        "comment": "Files that come from other projects keep their licences: THIRD-PARTY-NOTICES.md lists them.",
    }] + [package_of(entry) for entry in entries]
    return {
        "spdxVersion": "SPDX-2.3", "dataLicense": "CC0-1.0", "SPDXID": "SPDXRef-DOCUMENT", "name": f"flint-{release}-linux-x86_64",
        "documentNamespace": f"https://flint.invalid/spdx/{release}/{commit}",
        "creationInfo": {"created": created, "creators": ["Tool: flint package.py"]},
        "packages": packages,
        "relationships": [{"spdxElementId": "SPDXRef-DOCUMENT", "relationshipType": "DESCRIBES", "relatedSpdxElement": "SPDXRef-flint"}] + [
            {"spdxElementId": "SPDXRef-flint", "relationshipType": "STATIC_LINK" if entry["name"] in LICENCES else "CONTAINS", "relatedSpdxElement": "SPDXRef-" + entry["name"]}
            for entry in entries],
    }


def main():
    plan = json.loads(read(sys.argv[1]))
    release, build = plan["release"], read(plan["build"]).decode().strip()
    status = dict(line.split(" ", 1) for line in read(plan["status"]).decode().splitlines() if " " in line)
    commit, created = status.get("STABLE_FLINT_COMMIT"), status.get("STABLE_FLINT_COMMIT_TIME")
    if not commit or not created:
        fail("the build was not told its commit: scripts/package.sh does")
    lock = {entry["name"]: entry for entry in json.loads(read(plan["lock"]))["entries"]}
    if set(plan["locked"]) != set(LICENCES):
        fail("the libraries given are not those whose licences are known: " + ", ".join(sorted(set(plan["locked"]) ^ set(LICENCES))))

    files = {}
    for path, source in plan["files"]:
        if path in files:
            fail(f"two files are {path}")
        files[path] = read(source)
    files["README.md"] = files["README.md"].replace(b"@RELEASE@", release.encode())
    # The package has its resources in a folder of its own, and the notices name them by the repository's.
    files["THIRD-PARTY-NOTICES.md"] = files["THIRD-PARTY-NOTICES.md"].replace(b"crates/flint/resources/", b"resources/")
    licences = {f"{name}/{os.path.basename(path)}": member(plan["locked"][name], path) for name, paths in LICENCES.items() for path in paths}
    files.update({"licenses/libraries/" + path: data for path, data in licences.items()})
    files["sbom.spdx.json"] = as_json(sbom(release, build, commit, created, [lock[name] for name in sorted([*LICENCES, *CARRIED])]))
    manifest = {
        "name": "flint", "release": release, "build": build, "commit": commit, "platform": "linux-x86_64", "protocol": 1,
        "toolchain": {name: {"version": lock[name]["version"], "sha256": lock[name]["sha256"]} for name in ("rattle", "rattle-compiler", "c-toolchain")},
        "files": [{"path": path, "mode": "%04o" % mode_of(path), "size": len(files[path]), "sha256": digest(files[path])} for path in sorted(files)],
    }
    written = as_json(manifest)
    files["manifest.json"] = written

    guide = read(plan["relink_readme"]).replace(b"@RELEASE@", release.encode()).replace(b"@TOOLCHAIN@", lock["c-toolchain"]["url"].encode())
    relink = {"README.md": guide, "relink.sh": read(plan["relink_script"])}
    commands = []
    for program in plan["programs"]:
        # What crates/flint/native/build.sh linked it from, one a line: objects/FILE, lib/ARCHIVE of its libraries, or a flag.
        parts = []
        for part in read(program["link"]).decode().splitlines():
            if not part.startswith("-"):
                folder, file = part.split("/")
                source = os.path.join(program["objects"], file) if folder == "objects" else os.path.join(program["libraries"], folder, file)
                part = f"{folder}/{program['path']}/{file}"
                relink[part] = read(source)
            parts.append(part)
        commands.append("\t".join([program["path"], *parts]))
    relink["programs.tsv"] = ("\n".join(commands) + "\n").encode()
    relink.update({f"sources/{name}{suffix}": read(plan["locked"][name]) for name, suffix in SOURCES.items()})
    relink.update({"licenses/" + path: data for path, data in licences.items()})

    runtime, extracted = archive(f"flint-{release}-linux-x86_64", files, 19)
    again, _ = archive(f"flint-{release}-relink-linux-x86_64", relink, 9)
    for path, data in zip(plan["outs"], (runtime, written, again), strict=True):
        with open(path, "wb") as out:
            out.write(data)
    print(f"runtime archive: {len(runtime)} bytes, {extracted} extracted; relink archive: {len(again)} bytes")


if __name__ == "__main__":
    main()
