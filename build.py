"""Reproduce ZY-M100-S1 ZT3L lab1, lab2 and lab3. No programmer, serial or MQTT access."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

PROJECT = "zy-m100-s1-zt3l"
ROOT = Path(__file__).resolve().parent
BUILD = ROOT / ".build"
VENDOR = ROOT / "vendor"
REV = "ed3cc593875414ff7f0a97f1744ae5fd8f7a9cc2"
S1 = "zy_m100_s1_experimental.bin"
WIRED = "ZY-M100-S_1_sxm7l9xa_ZT3L-lab1.bin"
OTA = "6565-5331-ZY-M100-S1-ZRD-v1.0.07.zigbee"
LAB3_BIN = "ZY-M100-S_1_sxm7l9xa_ZT3L-lab3.bin"
LAB3_OTA = "6565-5331-ZY-M100-S1-ZRD-v1.0.08.zigbee"
# Patches are retained for comparison with the original revision.
PROFILES = {
    "s1-lab1": ("S1-lab1.patch", "20261228", "unit", S1, WIRED),
    "s1-lab2": ("S1-lab2.patch", "20261229", "unit", S1, OTA),
    "s1-lab3": ("S1-lab3.patch", "20261231", "unit", S1, LAB3_BIN),
}
HASH = {
    WIRED: "07a81a46494512081535621738d7fa97ac817e2c0288df07eacb4920de9741ac",
    OTA: "f7866fcead1d074f20bfdfee177cc6021612e21fa942bfc0d2923f1a0d34ad17",
    S1: "c658d0e64037254b1e5ab7b52cc6e68286918eea610d3c7c07591f373016efcc",
    LAB3_BIN: "2d7aa12421d64de27c6059c524bbe1dabc913aff273af309f47225d2d350ff13",
    LAB3_OTA: "813103c299a74c7e77b20b18761d4ab3281792f3ff18e5a59cdb78071ba84074",
}
COMPILER = "tc32_gcc_v2.0.tar.bz2"
SDK = "V3.7.2.0.zip"


def check(path, expected):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != expected:
        raise ValueError(f"{path}: unexpected SHA-256 {digest}, expected {expected}")
    print(f"OK  {digest}  {path.name}", flush=True)


def check_ota(name, index, previous, current, expected_bin):
    data = (ROOT / name).read_bytes()
    magic, _, header, _, manufacturer, kind, version, _, _, size = struct.unpack_from(
        "<I5HIH32sI", data)
    if (magic, header, manufacturer, kind, version, size) != (
            0x0BEEF11E, 56, 0x6565, 0x5331, current, len(data)):
        raise ValueError("Unexpected OTA header")
    tag, image_size = struct.unpack_from("<HI", data, header)
    if tag != 0 or image_size != len(data) - header - 6:
        raise ValueError("Unexpected OTA image subelement")
    image = data[header + 6:]
    if hashlib.sha256(image).hexdigest() != HASH[expected_bin]:
        raise ValueError("Unexpected firmware inside OTA image")
    if int.from_bytes(image[2:6], "little") != version or len(data) >= 0x40000:
        raise ValueError("Incorrect firmware version or OTA slot size")
    [entry] = json.loads((ROOT / index).read_text(encoding="utf-8"))
    expected = dict(fileVersion=version, fileSize=size, imageType=kind,
                    manufacturerCode=manufacturer, modelId="ZY-M100-S1-ZRD",
                    manufacturerName=["Radar-ZRD"], minFileVersion=previous,
                    maxFileVersion=previous, url="radar-s1/" + name,
                    sha512=hashlib.sha512(data).hexdigest())
    if entry != expected:
        raise ValueError("Incorrect OTA index or source version")
    print(f"OK  {index} / 0x{previous:08X} -> 0x{version:08X}")


def check_release():
    for name in (WIRED, OTA, LAB3_BIN, LAB3_OTA):
        check(ROOT / name, HASH[name])
    check_ota(OTA, "lab2.json", 0x10063001, 0x10073001, S1)
    check_ota(LAB3_OTA, "lab3.json", 0x10073001, 0x10083001, LAB3_BIN)


def run(folder, *cmd):
    subprocess.run(cmd, check=True, cwd=folder)


def fetch(name, url, expected, offline):
    path = VENDOR / name
    if path.exists():
        check(path, expected)
        return path
    # Also recognize a cache from the older, patch-based builder.
    old = BUILD / name
    if old.exists():
        check(old, expected)
        VENDOR.mkdir(exist_ok=True)
        shutil.copyfile(old, path)
        check(path, expected)
        return path
    if offline:
        raise FileNotFoundError(f"Offline build needs {path}. Run build.py deps on a connected computer and copy vendor/.")
    VENDOR.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=VENDOR) as td:
        tmp = Path(td) / name
        run(td, "curl", "-fLsS", "--retry", "3", "-o", tmp, url)
        check(tmp, expected)
        tmp.replace(path)
    return path


def archives(offline):
    # Only the two archives used by the toolchain. Never download third-party dumps.
    tc = fetch(COMPILER,
               "https://raw.githubusercontent.com/pvvx/ZigbeeTLc/"
               "ff6512ea6352a844216226e95f69f4870b9d87e0/tools/linux/" + COMPILER,
               "33b854be3e3db3dba4b4dacdda2cd4ea1c94dfd4d562864a095956de7991b430", offline)
    sdk = fetch(SDK, "https://github.com/telink-semi/telink_zigbee_sdk/archive/refs/tags/" + SDK,
                "77ca35173fc9d6c4fc8a6f6a97bd601d66c7a607a5c89e3012c138736ae0c049", offline)
    return tc, sdk


def dependencies(folder, offline):
    tc, sdk = archives(offline)
    deps = folder / ".deps"
    deps.mkdir(exist_ok=True)
    run(deps, "tar", "xjf", tc)
    with ZipFile(sdk) as z:
        z.extractall(deps)
    (deps / "telink_zigbee_sdk-3.7.2.0/tl_zigbee_sdk").rename(deps / "tl_zigbee_sdk")


def build(profile, options):
    patch, date, test, binary, target = PROFILES[profile]
    folder = Path(tempfile.mkdtemp(prefix=profile + "-", dir=BUILD))
    print("Source:", folder, flush=True)
    if options.source:
        # Optional historical comparison. Only use a local, complete Git repository.
        source = options.source.resolve(strict=True)
        run(folder, "git", "init", "-q")
        run(folder, "git", "fetch", "-q", "--depth=1", source, REV)
        run(folder, "git", "-c", "core.autocrlf=false", "checkout", "-q", "--detach", REV)
        run(folder, "git", "-c", "core.autocrlf=false", "apply", ROOT / patch)
    else:
        tree = ROOT / "sources" / profile
        shutil.copytree(tree, folder, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("out", "bin", "build", ".deps", "__pycache__", "*.o"))
    if options.prepare:
        return
    dependencies(folder, options.offline)
    (folder / "firmware/bin").mkdir(exist_ok=True)
    run(folder, "make", "-C", "firmware/tests", test)
    run(folder, "make", "-C", "firmware", "pre-build")
    day = ",".join(str(ord(c)) for c in date)
    run(folder, "make", "-C", "firmware", "-j3", "BUILD_DAY=" + day, "out/" + binary)
    result = folder / "firmware/out" / binary
    outputs = {}
    if target != OTA:
        outputs[target] = result
    if target in (OTA, LAB3_BIN):
        ota_file = OTA if target == OTA else LAB3_OTA
        check(result, HASH[S1 if target == OTA else LAB3_BIN])
        run(folder, "python3", "firmware/tools/package_ota.py", result, folder / ota_file,
            "--manuf", "0x6565", "--type", "0x5331")
        outputs[ota_file] = folder / ota_file
    for name, path in outputs.items():
        check(path, HASH[name])
    for name, path in outputs.items():
        shutil.copyfile(path, BUILD / name)
        print("Verified build:", BUILD / name)


def bundle(offline):
    """Package verified release files only. Exclude all other local data."""
    manifest = ROOT / "MANIFEST.sha256"
    listing = manifest.read_bytes()
    files = []
    for line in listing.decode("utf-8").splitlines():
        expected, name = line.split("  ", 1)
        path = ROOT / name
        if (path.resolve() != path or not path.is_relative_to(ROOT)
                or ".." in path.parts or path.relative_to(ROOT).as_posix() != name):
            raise ValueError(f"Invalid manifest path: {name}")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Modified release file: {name}. Package a clean checkout.")
        files.append((name, data))
    compiler, sdk = archives(offline)
    BUILD.mkdir(exist_ok=True)
    output = BUILD / (PROJECT + "-offline.zip")
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        archive = Path(tmp) / output.name
        # Fixed timestamps keep the archive independent of the checkout date.
        with ZipFile(archive, "w") as z:
            files.append((manifest.name, listing))
            for name, data in files:
                z.writestr(ZipInfo(PROJECT + "/" + name), data, compress_type=ZIP_DEFLATED)
            for path in (compiler, sdk):
                z.writestr(ZipInfo(PROJECT + "/vendor/" + path.name), path.read_bytes())
        archive.replace(output)
    print("Offline kit:", output)
    print("SHA-256:", hashlib.sha256(output.read_bytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=["all", "bundle", "deps", "check", *PROFILES])
    parser.add_argument("--source", type=Path, help="Local Git repository containing the pinned revision")
    parser.add_argument("--prepare", action="store_true", help="Only prepare a clean copy of the source tree")
    parser.add_argument("--offline", action="store_true", help="Use only local source and verified cached archives")
    options = parser.parse_args()
    if options.profile in ("check", "bundle", "deps") and (options.prepare or options.source):
        parser.error("--source and --prepare require a build profile or all")
    if options.profile == "bundle":
        return bundle(options.offline)
    if options.source and options.offline:
        parser.error("--offline always uses the included sources. Omit --source.")
    if options.profile == "deps":
        archives(options.offline)
        return
    if options.profile == "check":
        return check_release()
    if not options.prepare and (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        parser.error("Use Linux x86_64 for building or --prepare for source only")
    if " " in str(BUILD) and not options.prepare:
        parser.error("The Telink makefiles require a directory without spaces")
    BUILD.mkdir(exist_ok=True)
    for name in PROFILES if options.profile == "all" else [options.profile]:
        build(name, options)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as err:
        sys.exit(f"ERROR: {err}")
