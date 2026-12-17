# Geliştirici API'si: `setup(ctx)`

Modülün `__init__.py` dosyasında `setup(ctx)` fonksiyonu tanımlarsan uygulama başlarken bir kez çağrılır (ya da modül
kapalıysa hiç çağrılmaz). Fonksiyon **hata fırlatırsa** modül "Hata" olarak işaretlenir ve uygulama çalışmaya devam eder.

```python
from aiohttp import web


def setup(ctx):
    async def durum(request):
        return web.json_response({"ok": True, "hesap": ctx.client.username})

    ctx.add_route("GET", "/durum", durum)          # -> GET /api/m/<id>/durum
```

## `ctx` nesnesi

| Üye | Açıklama |
|---|---|
| `ctx.id` | Modül kimliği |
| `ctx.add_route(method, path, handler)` | `/api/m/<id>/<path>` ucunu ekler. Uygulama anahtarıyla korunur (anahtarsız istek 401). `handler` aiohttp işleyicisidir. |
| `ctx.settings()` | Kullanıcının **Ayarlar** sekmesindeki değerleri (varsayılanlarla birlikte); `secret` alanları yoktur |
| `ctx.secret(key)` | `secret` türündeki bir ayarın değeri (Windows kasasından) |
| `ctx.on_settings_changed(fn)` | Kullanıcı ayarları kaydedince `fn()` çağrılır |
| `ctx.add_background(coro_fn)` | Uygulama açılınca çalışan, kapanırken iptal edilen arka plan görevi (`coro_fn` bir coroutine döndürür). Görev `asyncio.CancelledError`'ı yutmamalı. |
| `ctx.load_settings()` / `ctx.save_settings(d)` | Modülün **kendi verisi** için serbest bir JSON dosyası (`settings.json`) |
| `ctx.folder` | Modüle ait veri klasörü (`%APPDATA%\ALMS Ders İzleme\modules\<id>`) |
| `ctx.log` | `logging.Logger`; satırlar **Kayıtlar** sayfasında görünür. Şifre, token, kimlik no gibi bilgileri yazma. |
| `ctx.engine`, `ctx.client` | Ders motoru ve ALMS istemcisi (örn. `ctx.client.username`); gerekmiyorsa kullanma |

### Arka plan görevi örneği

```python
import asyncio


def setup(ctx):
    async def dongu():
        while True:
            ayar = ctx.settings()                   # her turda taze oku
            if ayar["acik"]:
                ctx.log.info("kontrol yapılıyor")
            await asyncio.sleep(ayar["dakika"] * 60)

    ctx.add_background(dongu)
```

## Modül sayfası (`ui/index.html`)

Sayfa, uygulamanın içinde bir `iframe` olarak ve aynı kaynaktan (`/modules/<id>/index.html`) açılır:

- **API çağrıları:** `fetch("/api/m/<id>/durum", {headers: {"X-App-Token": parent.TOKEN}})`.
- **Görünüm:** `<link rel="stylesheet" href="/ui/app.css">` ile uygulamanın stilini (kartlar, düğmeler, çubuklar, renkler)
  kullanabilirsin. Tema değişkenleri (`--accent`, `--surface`, `--text`, `--muted`, `--ok`, `--warn`, `--bad` ...) ve seçili tema
  uygulamadan aktarılır: sayfan açılırken ve her turda
  `document.documentElement.dataset.theme = parent.document.documentElement.dataset.theme;` çalıştır.
  Arka planı şeffaf yap (`body { background: transparent !important }`) ki uygulamanın galaksi arka planı görünsün.
- **Güncelleme:** Sayfa kendi kendine yenilenmez; `setInterval` ile `/api/m/<id>/durum` gibi bir ucu 3-5 saniyede bir sor.
- Modülün `ui/` klasörü herkese açık statik dosya olarak sunulur (anahtar gerektirmez); **içine gizli bilgi koyma**.

## Başka ne yapabilirim?

- Hesap bilgileri ve ders verisi için `ctx.engine` / `ctx.client` kullanabilirsin, ama bunlar uygulamanın iç yapısıdır ve sürümler
  arasında değişebilir; kararlı olan yüzey bu belgedeki `ctx` üyeleridir.
- İnternete istek için `aiohttp` kullan (uygulamayla paketlidir). TLS doğrulamasını **kapatma**.
- Windows'a özel işler için `subprocess`, `winreg`, `ctypes` standart kütüphaneden kullanılabilir.

## Hata ayıklama

1. `python -m desktop.app --demo` ile sahte verilerle uygulamayı aç (gerçek ALMS'ye bağlanmaz).
2. Modülünü paketleyip **Modül ekle** ile yükle (ya da klasörünü `%APPDATA%\ALMS Ders İzleme\demo\extensions\<id>\` altına kopyala).
3. Uygulamayı yeniden aç. **Kayıtlar** sayfasında `Harici modul: <id> ...` satırını ve modülünün loglarını gör.
4. Testlerde `ctx` yerine küçük bir sahte nesne kullanabilirsin; GSB Pulse örneği için `tests/test_gsb_pulse.py` dosyasına bak
   (sahte bir yerel sunucuya karşı istemci testleri).
