# Modül yazmak

Uygulamaya yeni bir bölüm (örn. GSB Pulse) eklemek için `desktop/modules/<ad>/` klasörü oluşturulur.
Şablon: `desktop/modules/_ornek/` (adı `_` ile başladığı için yüklenmez; kopyalayıp yeniden adlandır).

```
desktop/modules/gsb/
├── __init__.py      MODULE = {"id": "gsb", "title": "GSB Pulse", "icon": "📡"} ve setup(ctx)
└── ui/index.html    modülün sayfası (uygulamanın içinde açılır)
```

## setup(ctx)
| | |
|---|---|
| `ctx.add_route("GET", "/durum", handler)` | `/api/m/<id>/durum` ucunu ekler (uygulama anahtarıyla korunur) |
| `ctx.load_settings()` / `ctx.save_settings(d)` | modülün kendi ayar dosyası (`%APPDATA%\ALMS Ders İzleme\modules\<id>\`) |
| `ctx.folder` | modüle ait klasör |
| `ctx.log` | modülün logu (Kayıtlar sayfasında görünür) |
| `ctx.engine`, `ctx.client` | ders motoru ve ALMS istemcisi (gerekirse) |

## Sayfa
- Sol menüde `title` ve `icon` ile görünür; sayfa `/modules/<id>/index.html` olarak uygulamanın içinde açılır.
- API çağrılarında başlık: `X-App-Token: parent.TOKEN`.
- Görünüm için uygulamanın stili kullanılabilir: `<link rel="stylesheet" href="/ui/app.css">`.

## Paket
`packaging/alms.spec` modülleri ve `ui` klasörlerini otomatik ekler; yeni modül için ek ayar gerekmez.

## Kurallar
- Şifre/anahtar gibi gizli bilgiler dosyaya değil Windows kasasına (`keyring`) yazılmalı.
- Modül hata verirse uygulama çalışmaya devam eder; hata Kayıtlar'a yazılır.
