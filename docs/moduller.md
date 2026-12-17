# Modül yazmak

Modüller uygulamaya yeni bölümler ekler (örn. GSB Pulse). Sol menüdeki **Modüller** sayfasından eklenir, kapatılır ve silinir;
her modülün sürümü, yazarı, izinleri ve açıklaması orada görünür (VS Code eklentileri gibi).

İki tür modül vardır:
- **Dahili:** uygulamayla gelir (`desktop/modules/<ad>/`). Silinemez, kapatılabilir.
- **Harici:** `.zip` paketi olarak sonradan eklenir (`%APPDATA%\ALMS Ders İzleme\extensions\<id>\`). Silinebilir.

## Paket biçimi
```
ornek-modul/
├── module.json      kimlik ve bilgiler (zorunlu)
├── __init__.py      setup(ctx) (zorunlu; boş olabilir)
└── ui/index.html    modülün sayfası (isteğe bağlı; sol menüde görünür)
```

`module.json`:
```json
{ "id": "gsb-pulse", "title": "GSB Pulse", "version": "1.0.0", "author": "Ad Soyad",
  "description": "Ne işe yaradığını anlatan kısa metin.", "icon": "📡",
  "permissions": ["ALMS hesabı", "İnternet"], "homepage": "https://..." }
```
- `id`: küçük harf, rakam ve tire, 2-40 karakter. Uygulamayla gelen bir modülün kimliği kullanılamaz.
- `version`: `1.0.0` biçimi. Aynı kimlikli paket eklenirse eski sürümün yerine geçer.
- `permissions`: modülün neye eriştiğini kullanıcıya gösteren açıklama listesi (bilgilendirme amaçlı).

Paketlemek için: `python packaging/modul_paketle.py docs/ornek-modul` (örnek modül: `docs/ornek-modul.zip`).
Kullanıcı **Modüller → Modül ekle** ile `.zip`'i seçer; uygulama önce paketi **kod çalıştırmadan** inceler ve bilgilerini
onaya sunar. Kurulumdan sonra modülün çalışması için uygulama kapatılıp yeniden açılır.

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

## Güvenlik
- **Modüller uygulamayla aynı yetkiyle çalışır:** ALMS oturumunu ve bilgisayardaki dosyaları kullanabilirler. Sadece güvenilen
  kaynaklardan modül ekle. Topluluk modülleri ileride incelenip onaylanarak sunulacak.
- Şifre/anahtar gibi gizli bilgiler dosyaya değil Windows kasasına (`keyring`) yazılmalı.
- Modül hata verirse uygulama çalışmaya devam eder; hata Kayıtlar'a yazılır, modül "Hata" olarak işaretlenir.
- Harici modüller exe'de paketli olmayan Python kütüphanelerini kullanamaz (yalnızca uygulamanın içerdikleri).

## Dahili modül
`desktop/modules/<ad>/__init__.py` içinde `MODULE = {...}` (aynı alanlar). Şablon: `desktop/modules/_ornek/`
(adı `_` ile başladığı için yüklenmez; kopyalayıp yeniden adlandır). `packaging/alms.spec` modülleri ve `ui` klasörlerini
otomatik ekler.
