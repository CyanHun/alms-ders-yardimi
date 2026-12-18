import asyncio
import io
import re
import uuid
from pathlib import Path

from aiohttp import web
from desktop.downloader import windows_downloads_dir, open_in_explorer


def pages(spec, count):
    result = []
    for token in spec.split(","):
        m = re.fullmatch(r"([0-9]{1,5})(?:\s*-\s*([0-9]{1,5}))?", token.strip())
        if not m:
            raise ValueError("Örnek sayfa seçimi 1-3, 5")
        a, b = int(m[1]), int(m[2] or m[1])
        if not 1 <= a <= b <= count or len(result)+b-a+1 > 500:
            raise ValueError(f"Belgede {count} sayfa var. En fazla 500 sayfa seç.")
        result.extend(range(a-1, b))
    return result


def convert(mode, files, spec):
    from pypdf import PdfReader, PdfWriter
    if mode not in {"merge","split","compress","images"} or not 1 <= len(files) <= 30:
        raise ValueError("1–30 dosya seç.")
    if mode in ("split","compress") and len(files)!=1:
        raise ValueError("Tek PDF seç.")
    if mode=="merge" and len(files)<2:
        raise ValueError("Birleştirmek için en az iki PDF seç.")
    writer = PdfWriter()
    pixels = 0
    for raw in files:
        if mode=="images":
            from PIL import Image, ImageOps
            with Image.open(io.BytesIO(raw),formats=["JPEG","PNG"]) as im:
                pixels += im.width*im.height
                if pixels>60000000:
                    raise ValueError("Görseller toplam 60 megapikseli aşamaz.")
                frame=ImageOps.exif_transpose(im).convert("RGBA")
                image=Image.new("RGB", frame.size, "white")
                image.paste(frame, mask=frame.getchannel("A"))
                buf=io.BytesIO()
                image.save(buf,"PDF",resolution=150,quality=90)
                raw=buf.getvalue()
        reader=PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            raise ValueError("Önce PDF’nin parolasını kaldır.")
        if not len(reader.pages):
            raise ValueError("Boş PDF işlenemez.")
        selected=pages(spec,len(reader.pages)) if mode=="split" else range(len(reader.pages))
        if len(writer.pages)+len(selected)>500:
            raise ValueError("En fazla 500 sayfa işlenebilir.")
        for i in selected:
            page=writer.add_page(reader.pages[i])
            if mode=="compress":
                page.compress_content_streams()
    if mode=="compress":
        writer.compress_identical_objects()
    out=io.BytesIO()
    writer.write(out)
    return out.getvalue()


def setup(ctx):
    lock=asyncio.Lock()
    folder=Path(windows_downloads_dir())/"Cyan PDF"

    async def process(request):
        if lock.locked():
            raise ValueError("Önceki işlem devam ediyor.")
        async with lock:
            form=await request.multipart()
            files=[]
            size=0
            async for part in form:
                if part.name!="file" or len(files)>=30:
                    raise ValueError("Geçersiz dosya veya fazla dosya.")
                raw=bytearray()
                while chunk:=await part.read_chunk():
                    size+=len(chunk)
                    if size>20*1024*1024:
                        raise ValueError("Toplam sınır 20 MB.")
                    raw.extend(chunk)
                files.append(bytes(raw))
            mode=request.query.get("mode")
            try:
                result=await asyncio.to_thread(convert,mode,files,request.query.get("pages",""))
            except ImportError:
                raise ValueError("Cyan 0.8.11 veya üstüne güncelle.")
            except ValueError:
                raise
            except Exception:
                raise ValueError("Dosya okunamadı. Biçimini ve içeriğini kontrol et.")
            if mode=="compress" and len(result)>=size:
                return web.json_response(dict(message="Dosya zaten küçük. Daha büyük bir kopya oluşturulmadı."))
            folder.mkdir(parents=True,exist_ok=True)
            dest=folder/("Cyan-"+uuid.uuid4().hex[:10]+".pdf")
            with dest.open("xb") as handle:
                handle.write(result)
            return web.json_response(dict(message=f"{dest} • {len(result)/1024:.1f} KB"))

    async def reveal(request):
        folder.mkdir(parents=True,exist_ok=True)
        open_in_explorer(str(folder))
        return web.json_response({"ok":True})
    ctx.add_route("POST","/process",process)
    ctx.add_route("POST","/folder",reveal)
