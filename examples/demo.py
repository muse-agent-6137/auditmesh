"""Offline demo: three cases showing memory changing behaviour.

Run: python3 examples/demo.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from auditmesh import Case, Coordinator, LocalMemoryStore  # noqa: E402


def main() -> None:
    store = LocalMemoryStore(Path(tempfile.mkdtemp()) / "demo_memory.json")
    coord = Coordinator(store)
    ev = ["invoice pdf", "bank statement"]

    print(coord.run_case(Case("c1", "Reimburse cloud hosting", 120.0, "AcmeCloud", "INV-100", ev)))
    print("\nSame invoice submitted again -> shared memory catches the duplicate:")
    print(coord.run_case(Case("c2", "Reimburse cloud hosting", 120.0, "AcmeCloud", "INV-100", ev)))
    print("\n" + coord.explain("c2"))


if __name__ == "__main__":
    main()
