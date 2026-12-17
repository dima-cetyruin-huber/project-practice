import sys
from pathlib import Path

current = Path(__file__).resolve().parent
for candidate in [current, *current.parents]:
    if (candidate / "core").is_dir() and (candidate / "ui").is_dir():
        if str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))
        break

from UI import CinemaApp

def main():
    app = CinemaApp()
    app.mainloop()

if __name__ == "__main__":
    main()
