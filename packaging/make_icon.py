"""Uygulama simgesini (packaging/app.ico) uretir: mavi yuvarlak kare icinde beyaz 'oynat' ucgeni."""
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))


def draw(size: int) -> Image.Image:
    s = size * 4  # yumusak kenar icin buyuk ciz, sonra kucult
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=s // 4, fill=(79, 140, 255, 255))
    pad = s * 0.30
    d.polygon([(pad * 1.12, pad), (pad * 1.12, s - pad), (s - pad * 0.85, s / 2)], fill=(255, 255, 255, 255))
    return img.resize((size, size), Image.LANCZOS)


def main() -> str:
    sizes = [16, 24, 32, 48, 64, 128, 256]
    out = os.path.join(HERE, "app.ico")
    draw(256).save(out, sizes=[(n, n) for n in sizes])
    return out


if __name__ == "__main__":
    print(main())
