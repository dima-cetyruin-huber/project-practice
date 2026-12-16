import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from UI.app import CuratorCabinetApp  # noqa: E402


def main():
    app = CuratorCabinetApp()
    app.mainloop()


if __name__ == "__main__":
    main()