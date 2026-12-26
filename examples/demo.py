"""Demo: shared memory changes behaviour across cases and sessions.

Modes:
  python3 examples/demo.py            offline, deterministic, local memory
  python3 examples/demo.py --llm      live DeepSeek + Doubao reviewers
                                      (connector helpers, deterministic floor)
  python3 examples/demo.py --meko     real Meko datapack over MCP
                                      (env: MEKO_MCP_URL, MEKO_API_KEY,
                                       MEKO_DATAPACK_ID; flags combine)
"""
import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from auditmesh import (  # noqa: E402
    Case, Coordinator, DeepSeekLogicReviewer, DoubaoInfoReviewer,
    LocalMemoryStore, MekoMemoryStore,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm", action="store_true",
                        help="use live DeepSeek/Doubao reviewers")
    parser.add_argument("--meko", action="store_true",
                        help="use a real Meko datapack over MCP (env config)")
    args = parser.parse_args()

    if args.meko:
        store = MekoMemoryStore()
        print("Meko health:", store.health())
    else:
        store = LocalMemoryStore(Path(tempfile.mkdtemp()) / "demo_memory.json")
    logic = DeepSeekLogicReviewer() if args.llm else None
    info = DoubaoInfoReviewer() if args.llm else None
    coord = Coordinator(store, logic=logic, info=info)
    ev = ["invoice pdf", "bank statement"]

    print(coord.run_case(Case("c1", "Reimburse cloud hosting", 120.0, "AcmeCloud", "INV-100", ev)))
    print("\nSame invoice submitted again -> shared memory catches the duplicate:")
    print(coord.run_case(Case("c2", "Reimburse cloud hosting", 120.0, "AcmeCloud", "INV-100", ev)))
    print("\n" + coord.explain("c2"))


if __name__ == "__main__":
    main()
