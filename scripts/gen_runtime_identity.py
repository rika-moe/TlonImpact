import argparse
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "src/tlon_operations/_locked_dependencies.py"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the locked dependency fingerprint.")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    lock_text = (ROOT / "uv.lock").read_text(encoding="utf-8")
    digest = hashlib.sha256(lock_text.encode("utf-8")).hexdigest()
    expected = f'LOCK_DIGEST = "{digest}"\n'
    if args.check:
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != expected:
            raise SystemExit("Runtime dependency fingerprint is stale; run scripts/gen_runtime_identity.py")
        print("Runtime dependency fingerprint is fresh")
    else:
        TARGET.write_text(expected, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
