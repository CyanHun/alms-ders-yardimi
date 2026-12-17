"""Uygulama simgesini (packaging/app.ico) Cyan marka simgesinden uretir (docs/marka/cyan-simge-1024.png)."""
import os

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "docs", "marka", "cyan-simge-1024.png")


def main() -> str:
    sizes = [16, 24, 32, 48, 64, 128, 256]
    out = os.path.join(HERE, "app.ico")
    Image.open(SRC).convert("RGBA").save(out, sizes=[(n, n) for n in sizes])
    return out


if __name__ == "__main__":
    print(main())
