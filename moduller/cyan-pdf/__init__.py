import asyncio
import base64
import io
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

from aiohttp import web
from desktop.downloader import windows_downloads_dir, open_in_explorer


# --- Office (DOCX / PPTX / XLSX) -> PDF -------------------------------------
# Dönüştürme, bu bilgisayarda yüklü Microsoft Office ile COM üzerinden yapılır.
# PowerShell'e yalnızca aşağıdaki sabit betik verilir; kullanıcı verisi (dosya
# adı, içerik) hiçbir zaman komut satırına konmaz. Betik, modülün kendi
# oluşturduğu geçici klasördeki sabit adlı yolları ortam değişkenlerinden okur.

OFFICE_TIMEOUT = 180
OFFICE_MAX_UNZIPPED = 250*1024*1024
OFFICE_MAX_PDF = 200*1024*1024
OFFICE = {
    ".docx": dict(kind="word", label="Word", acc="Word’ü", exe="winword.exe",
                  ct="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"),
    ".pptx": dict(kind="powerpoint", label="PowerPoint", acc="PowerPoint’i", exe="powerpnt.exe",
                  ct="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"),
    ".xlsx": dict(kind="excel", label="Excel", acc="Excel’i", exe="excel.exe",
                  ct="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"),
}

OFFICE_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$kind = [string]$env:CYAN_PDF_KIND
$src = [string]$env:CYAN_PDF_IN
$dst = [string]$env:CYAN_PDF_OUT
$m = [Type]::Missing
$apps = @{ word = @('WINWORD', 'Word.Application'); powerpoint = @('POWERPNT', 'PowerPoint.Application'); excel = @('EXCEL', 'Excel.Application') }
if (-not $apps.ContainsKey($kind) -or -not [IO.File]::Exists($src) -or [IO.File]::Exists($dst)) { exit 2 }
if ($kind -eq 'powerpoint' -and @(Get-Process -Name $apps[$kind][0] -ErrorAction SilentlyContinue).Count -gt 0) { exit 11 }
$app = $null; $doc = $null; $code = 10; $wordLinks = $null
function Get-OpenCount {
  if ($kind -eq 'word') { return $app.Documents.Count }
  if ($kind -eq 'excel') { return $app.Workbooks.Count }
  return $app.Presentations.Count
}
function Close-Doc {
  if ($kind -eq 'word') { $doc.Close(0) } elseif ($kind -eq 'excel') { $doc.Close($false) } else { $doc.Close() }
}
try {
  $app = New-Object -ComObject $apps[$kind][1]
  $code = 11
  if ((Get-OpenCount) -ne 0) { throw 'busy' }
  $code = 12
  if ($kind -eq 'word') {
    $app.Visible = $false
    $app.DisplayAlerts = 0
    $app.AutomationSecurity = 3
    try { $wordLinks = $app.Options.UpdateLinksAtOpen; $app.Options.UpdateLinksAtOpen = $false } catch { $wordLinks = $null }
    $doc = $app.Documents.Open($src, $false, $true, $false)
    $code = 13
    $doc.ExportAsFixedFormat($dst, 17, $false)
  } elseif ($kind -eq 'excel') {
    $app.Visible = $false
    $app.DisplayAlerts = $false
    $app.ScreenUpdating = $false
    $app.EnableEvents = $false
    $app.AutomationSecurity = 3
    $doc = $app.Workbooks.Open($src, 0, $true)
    $code = 13
    $doc.ExportAsFixedFormat(0, $dst)
  } else {
    $app.DisplayAlerts = 1
    $app.AutomationSecurity = 3
    $doc = $app.Presentations.Open($src, -1, 0, 0)
    $code = 13
    $doc.SaveAs($dst, 32)
  }
  Close-Doc
  [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($doc)
  $doc = $null
  if (-not [IO.File]::Exists($dst)) { throw 'missing' }
  $code = 0
} catch {
} finally {
  if ($null -ne $doc) {
    try { Close-Doc } catch {}
    try { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($doc) } catch {}
    $doc = $null
  }
  if ($null -ne $app) {
    if ($kind -eq 'word' -and $null -ne $wordLinks) { try { $app.Options.UpdateLinksAtOpen = $wordLinks } catch {} }
    try {
      if ((Get-OpenCount) -eq 0) {
        if ($kind -eq 'word') { try { $app.NormalTemplate.Saved = $true } catch {}; $app.Quit(0) } else { $app.Quit() }
      }
    } catch {}
    try { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($app) } catch {}
    $app = $null
  }
  [GC]::Collect()
  [GC]::WaitForPendingFinalizers()
}
exit $code
"""
OFFICE_ENCODED = base64.b64encode(OFFICE_SCRIPT.encode("utf-16-le")).decode("ascii")

BLOCKED_WORD_FIELDS = {b"INCLUDETEXT", b"INCLUDEPICTURE", b"INCLUDE", b"DDE", b"DDEAUTO", b"LINK", b"IMPORT", b"DATABASE"}
BLOCKED_EXCEL_FUNCS = re.compile(
    rb"(?i)(?<![A-Z0-9_.])(?:_xlfn\.|_xlws\.)?(?:WEBSERVICE|RTD|IMAGE|STOCKHISTORY|CALL|REGISTER\.ID)\s*\(")
EXTERNAL_MSG = ("Belge dış kaynaklara bağlantı içeriyor (bağlı resim, şablon, veri veya nesne). "
                "Güvenlik için dönüştürülmedi. Bağlantıları kaldırıp ya da içeriği belgeye gömüp tekrar dene.")
MACRO_MSG = "Makro veya ActiveX denetimi içeren belgeler güvenlik nedeniyle dönüştürülmez."


def _zip_read(zf, info, limit):
    with zf.open(info) as handle:
        data = handle.read(limit+1)
    if len(data) > limit:
        raise ValueError("Belge çok büyük veya bozuk.")
    return data


def _word_field_blocked(data):
    def blocked(instr):
        words = instr.strip().split()
        return bool(words) and words[0].upper() in BLOCKED_WORD_FIELDS
    for m in re.finditer(rb'<(?:\w+:)?fldSimple\b[^>]*?\binstr\s*=\s*"([^"]*)"', data):
        if blocked(m[1]):
            return True
    stack = []
    for m in re.finditer(rb'<(?:\w+:)?fldChar\b[^>]*?fldCharType\s*=\s*"(begin|separate|end)"'
                         rb'|<(?:\w+:)?instrText\b[^>]*>([^<]*)<', data):
        if m[1] == b"begin":
            stack.append([b"", False])
        elif m[1] in (b"separate", b"end"):
            if stack and not stack[-1][1]:
                if blocked(stack[-1][0]):
                    return True
                stack[-1][1] = True
            if m[1] == b"end" and stack:
                stack.pop()
        elif stack:
            stack[-1][0] += m[2] or b""
    return any(not done and blocked(instr) for instr, done in stack)


def validate_office(raw, name):
    """Dosyayı Office'e vermeden önce doğrular; uygun Office türünü döndürür."""
    ext = Path(name or "").suffix.lower()
    info = OFFICE.get(ext)
    if not info:
        raise ValueError("Yalnız .docx, .pptx veya .xlsx dosyası seç.")
    label = info["label"]
    if raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError("Parola korumalı veya eski biçimli (.doc, .ppt, .xls) dosyalar dönüştürülemez. "
                         "Parolayı kaldırıp dosyayı yeni biçimde kaydet.")
    if raw[:4] != b"PK\x03\x04":
        raise ValueError(f"Dosya geçerli bir {label} ({ext}) belgesi değil.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except (zipfile.BadZipFile, ValueError, OSError):
        raise ValueError(f"Dosya geçerli bir {label} ({ext}) belgesi değil veya bozuk.")
    with zf:
        infos = zf.infolist()
        if not infos or len(infos) > 5000 or sum(i.file_size for i in infos) > OFFICE_MAX_UNZIPPED:
            raise ValueError("Belge çok büyük veya bozuk.")
        if any(i.flag_bits & 1 for i in infos):
            raise ValueError("Parola korumalı belgeler dönüştürülemez. Parolayı kaldırıp tekrar dene.")
        parts = {}
        for i in infos:
            parts.setdefault(i.filename.replace("\\", "/").lstrip("/").lower(), i)
        if any(n.endswith(("vbaproject.bin", "vbadata.xml")) or "/activex/" in n
               or n.startswith(("xl/macrosheets/", "xl/intlmacrosheets/")) for n in parts):
            raise ValueError(MACRO_MSG)
        if "[content_types].xml" not in parts:
            raise ValueError(f"Dosya geçerli bir {label} ({ext}) belgesi değil.")
        ct = _zip_read(zf, parts["[content_types].xml"], 2*1024*1024)
        if re.search(rb"(?i)macroenabled|vbaproject|macrosheet|activex", ct):
            raise ValueError(MACRO_MSG)
        mains = set(re.findall(
            rb'ContentType\s*=\s*"(application/vnd\.openxmlformats-officedocument\.'
            rb'(?:wordprocessingml\.document|presentationml\.presentation|spreadsheetml\.sheet)\.main\+xml)"', ct))
        if mains != {info["ct"].encode()}:
            raise ValueError(f"Dosyanın içeriği {ext} uzantısıyla uyuşmuyor ya da desteklenmeyen bir "
                             f"{label} biçimi (şablon, gösteri vb.). Dosyayı {ext} olarak yeniden kaydet.")
        budget = OFFICE_MAX_UNZIPPED

        def read(i):
            nonlocal budget
            data = _zip_read(zf, i, budget)
            budget -= len(data)
            return data

        for n, i in parts.items():
            if n.endswith(".rels"):
                for tag in re.finditer(rb"<(?:\w+:)?Relationship\b[^>]*>", read(i)):
                    t = tag[0]
                    if re.search(rb'TargetMode\s*=\s*["\']External["\']', t, re.I):
                        typ = re.search(rb'\bType\s*=\s*["\']([^"\']*)["\']', t)
                        if not typ or not typ[1].endswith(b"/hyperlink"):
                            raise ValueError(EXTERNAL_MSG)
        if info["kind"] == "word":
            for n, i in parts.items():
                if re.fullmatch(r"word/[^/]+\.xml", n) and _word_field_blocked(read(i)):
                    raise ValueError(EXTERNAL_MSG)
        elif info["kind"] == "excel":
            for n, i in parts.items():
                if n == "xl/connections.xml" or n.startswith(("xl/pivotcache/", "xl/querytables/")):
                    if re.search(rb'(?i)\b(?:refreshOnLoad\s*=\s*["\'](?:1|true)|interval\s*=\s*["\']0*[1-9])', read(i)):
                        raise ValueError("Çalışma kitabı açılışta dış veriyi yenileyen bağlantılar içeriyor. "
                                         "Güvenlik için dönüştürülmedi.")
                elif n == "xl/workbook.xml" or re.fullmatch(r"xl/worksheets/[^/]+\.xml", n):
                    data = read(i)
                    for f in re.finditer(rb"<(?:\w+:)?(?:f|definedName)\b[^>]*>([^<]*)<", data):
                        if BLOCKED_EXCEL_FUNCS.search(f[1]):
                            raise ValueError("Çalışma kitabı internetten veri çeken formüller "
                                             "(WEBSERVICE, IMAGE, RTD vb.) içeriyor. Güvenlik için dönüştürülmedi.")
    return info


def _check_pdf(data):
    from pypdf import PdfReader
    if not data.startswith(b"%PDF-"):
        raise ValueError("Office geçerli bir PDF üretmedi. Tekrar dene.")
    count = len(PdfReader(io.BytesIO(data)).pages)
    if not count:
        raise ValueError("Oluşan PDF boş. Belgede yazdırılabilir içerik olduğundan emin ol.")
    if count > 500:
        raise ValueError(f"Oluşan PDF {count} sayfa. En fazla 500 sayfa destekleniyor.")


def convert_office(raw, name):
    if os.name != "nt":
        raise ValueError("Office dönüştürmesi yalnız Windows’ta, Microsoft Office yüklüyken kullanılabilir.")
    info = validate_office(raw, name)
    label, acc = info["label"], info["acc"]
    powershell = Path(os.environ.get("SystemRoot") or r"C:\Windows")/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    if not powershell.is_file():
        raise ValueError("Windows PowerShell bulunamadı. Office dönüştürmesi yapılamıyor.")
    tmp = Path(tempfile.mkdtemp(prefix="cyan-pdf-"))
    try:
        src = tmp/("girdi"+Path(name).suffix.lower())
        dst = tmp/"cikti.pdf"
        with src.open("xb") as handle:
            handle.write(raw)
        env = dict(os.environ, CYAN_PDF_KIND=info["kind"], CYAN_PDF_IN=str(src), CYAN_PDF_OUT=str(dst))
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 0  # SW_HIDE
        proc = subprocess.Popen(
            [str(powershell), "-NoProfile", "-NonInteractive", "-NoLogo", "-WindowStyle", "Hidden",
             "-EncodedCommand", OFFICE_ENCODED],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            cwd=str(tmp), env=env, startupinfo=startup,
            creationflags=subprocess.CREATE_NO_WINDOW, close_fds=True)
        try:
            code = proc.wait(timeout=OFFICE_TIMEOUT)
        except subprocess.TimeoutExpired:
            # Yalnızca bizim başlattığımız PowerShell yardımcısı durdurulur;
            # hiçbir Office süreci bu modül tarafından kapatılmaz.
            proc.kill()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
            raise ValueError(f"{label} {OFFICE_TIMEOUT} saniye içinde yanıt vermedi; dönüştürme iptal edildi. "
                             f"Açık {label} pencereleri kapatılmadı. Belgeyi {label}’de açıp kontrol et, sonra tekrar dene.")
        messages = {
            10: f"Microsoft {label} başlatılamadı. Office’in bu bilgisayarda yüklü ve etkin olduğundan emin ol.",
            11: f"{label} şu anda açık. Açık belgelerine dokunmamak için {acc} kapatıp tekrar dene.",
            12: f"Belge {label} ile açılamadı. Dosya bozuk, parola korumalı veya desteklenmeyen içerik barındırıyor olabilir.",
            13: (f"PDF oluşturulamadı. Belgede yazdırılabilir içerik olduğundan emin ol."
                 + (" Excel’de yazdırma alanını ve sayfa yapısını kontrol et." if info["kind"] == "excel" else "")),
        }
        if code != 0:
            raise ValueError(messages.get(code, "Office dönüştürmesi tamamlanamadı. Tekrar dene."))
        try:
            if dst.stat().st_size > OFFICE_MAX_PDF:
                raise ValueError("Oluşan PDF çok büyük (200 MB üstü).")
            data = dst.read_bytes()
        except OSError:
            raise ValueError("Office PDF dosyasını oluşturamadı. Tekrar dene.")
        _check_pdf(data)
        return data
    finally:
        for _ in range(20):
            shutil.rmtree(tmp, ignore_errors=True)
            if not tmp.exists():
                break
            time.sleep(0.5)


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
            names=[]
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
                names.append(part.filename or "")
            mode=request.query.get("mode")
            try:
                if mode=="office":
                    if len(files)!=1:
                        raise ValueError("Tek bir Word, PowerPoint veya Excel dosyası seç.")
                    result=await asyncio.to_thread(convert_office,files[0],names[0])
                else:
                    result=await asyncio.to_thread(convert,mode,files,request.query.get("pages",""))
            except ImportError:
                raise ValueError("Cyan 0.8.12 veya üstüne güncelle.")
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
