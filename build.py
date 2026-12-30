"""Reproduce ZY-M100-S1 ZT3L lab1 and lab2. No programmer, serial or MQTT access."""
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
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / ".build"
SOURCE = "https://github.com/jkaberg/M100_24Ghz_radar.git"
REV = "ed3cc593875414ff7f0a97f1744ae5fd8f7a9cc2"
S1 = "zy_m100_s1_experimental.bin"
WIRED = "ZY-M100-S_1_sxm7l9xa_ZT3L-lab1.bin"
OTA = "6565-5331-ZY-M100-S1-ZRD-v1.0.07.zigbee"
# Each patch is independent and applies to the same clean tree.
PROFILES = {
    "s1-lab1": ("S1-lab1.patch", "20261228", "unit", S1, WIRED),
    "s1-lab2": ("S1-lab2.patch", "20261229", "unit", S1, OTA),
}
HASH = {
    WIRED: "07a81a46494512081535621738d7fa97ac817e2c0288df07eacb4920de9741ac",
    OTA: "f7866fcead1d074f20bfdfee177cc6021612e21fa942bfc0d2923f1a0d34ad17",
    S1: "c658d0e64037254b1e5ab7b52cc6e68286918eea610d3c7c07591f373016efcc",
}
COMPILER = "tc32_gcc_v2.0.tar.bz2"
SDK = "V3.7.2.0.zip"


def check(path, expected):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != expected:
        raise ValueError(f"{path}: unexpected SHA-256 {digest}, expected {expected}")
    print(f"OK  {digest}  {path.name}", flush=True)


def check_release():
    for name in (WIRED, OTA):
        check(ROOT / name, HASH[name])
    data = (ROOT / OTA).read_bytes()
    magic, _, header, _, manufacturer, kind, version, _, _, size = struct.unpack_from(
        "<I5HIH32sI", data)
    if (magic, header, manufacturer, kind, version, size) != (
            0x0BEEF11E, 56, 0x6565, 0x5331, 0x10073001, len(data)):
        raise ValueError("Unexpected OTA header")
    tag, image_size = struct.unpack_from("<HI", data, header)
    if tag != 0 or image_size != len(data) - header - 6:
        raise ValueError("Unexpected OTA image subelement")
    if hashlib.sha256(data[header + 6:]).hexdigest() != HASH[S1]:
        raise ValueError("Unexpected firmware inside OTA image")
    [entry] = json.loads((ROOT / "lab2.json").read_text(encoding="utf-8"))
    expected = dict(fileVersion=version, fileSize=size, imageType=kind,
                    manufacturerCode=manufacturer, modelId="ZY-M100-S1-ZRD",
                    manufacturerName=["Radar-ZRD"], minFileVersion=0x10063001,
                    maxFileVersion=0x10063001, url="radar-s1/" + OTA,
                    sha512=hashlib.sha512(data).hexdigest())
    if entry != expected:
        raise ValueError("Incorrect OTA index or source version")
    print("OK  OTA index / lab1 -> lab2")


def run(folder, *cmd):
    subprocess.run(cmd, check=True, cwd=folder)


def fetch(name, url, expected):
    path = BUILD / name
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=BUILD) as td:
            tmp = Path(td) / name
            run(td, "curl", "-fLsS", "--retry", "3", "-o", tmp, url)
            check(tmp, expected)
            tmp.replace(path)
    else:
        check(path, expected)
    return path


def dependencies(folder):
    # Only the two archives used by the toolchain. Never download third-party dumps.
    tc = fetch(COMPILER,
               "https://raw.githubusercontent.com/pvvx/ZigbeeTLc/"
               "ff6512ea6352a844216226e95f69f4870b9d87e0/tools/linux/" + COMPILER,
               "33b854be3e3db3dba4b4dacdda2cd4ea1c94dfd4d562864a095956de7991b430")
    sdk = fetch(SDK, "https://github.com/telink-semi/telink_zigbee_sdk/archive/refs/tags/" + SDK,
                "77ca35173fc9d6c4fc8a6f6a97bd601d66c7a607a5c89e3012c138736ae0c049")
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
    run(folder, "git", "init", "-q")
    source = options.source.resolve() if options.source else SOURCE
    run(folder, "git", "fetch", "-q", "--depth=1", source, REV)
    run(folder, "git", "-c", "core.autocrlf=false", "checkout", "-q", "--detach", REV)
    run(folder, "git", "-c", "core.autocrlf=false", "apply", "--check", ROOT / patch)
    run(folder, "git", "-c", "core.autocrlf=false", "apply", ROOT / patch)
    if options.prepare:
        return
    dependencies(folder)
    (folder / "firmware/bin").mkdir(exist_ok=True)
    run(folder, "make", "-C", "firmware/tests", test)
    run(folder, "make", "-C", "firmware", "pre-build")
    day = ",".join(str(ord(c)) for c in date)
    run(folder, "make", "-C", "firmware", "-j3", "BUILD_DAY=" + day, "out/" + binary)
    result = folder / "firmware/out" / binary
    if target == OTA:
        check(result, HASH[S1])
        run(folder, "python3", "firmware/tools/package_ota.py", result, folder / OTA,
            "--manuf", "0x6565", "--type", "0x5331")
        result = folder / OTA
    check(result, HASH[target])
    out = BUILD / target
    shutil.copyfile(result, out)
    print("Verified build:", out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=["all", "check", *PROFILES])
    parser.add_argument("--source", type=Path, help="Local Git repository containing the pinned revision")
    parser.add_argument("--prepare", action="store_true", help="Only check out sources and apply patches")
    options = parser.parse_args()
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
