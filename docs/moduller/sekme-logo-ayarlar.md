# Sol menüde sekme, logo ve Ayarlar sekmesi

Sayfası (`ui/index.html`) olan her modül, sol menüde **Araçlar** grubunda **Modüller** öğesinin altında kendi sekmesini alır.
Sekmeyi modülün kendisi biçimlendirir.

## Menü sekmesi, logo ve renk

```json
{ "title": "GSB Pulse", "icon": "icon.svg", "accent": "#34d399" }
```

- **`title`** menüde yazan addır (örn. "GSB Pulse").
- **`icon`** üç biçimde olabilir:
  - boş: uygulamanın varsayılan modül simgesi,
  - kısa bir **emoji/karakter**: `"📡"` (en çok 4 karakter),
  - `ui/` klasöründeki bir **resim dosyası**: `"icon.svg"`, `"logo.png"`, `"logo.webp"`, `"logo.jpg"`.
    Yol `ui/` klasörüne göredir; `..` ya da `/` ile başlayan yollar reddedilir. **Kare ve şeffaf arka planlı SVG** en iyisidir
    (menüde 18 px, Modüller sayfasında 84 px görünür).
- **`accent`** seçili sekmenin sol çizgisini ve logo parıltısını boyar; modül sayfasının başlığındaki logo kutusu da bu rengi alır.

Modül sayfası açılınca üstte logo, ad, sürüm ve sekmeler görünür:

| Sekme | Ne zaman | İçerik |
|---|---|---|
| **Genel** | her zaman | Senin `ui/index.html` sayfan (iframe içinde) |
| **Ayarlar** | `settings` şeması varsa | Şemadan otomatik üretilen form |

## Ayarlar sekmesi: `settings` şeması

`module.json` içindeki `settings` listesi, uygulamanın **Ayarlar** sekmesini ve kaydetme/doğrulama işini senin yerine yapar.
Form kodu yazmana gerek yoktur.

```json
"settings": [
  {"key": "tc", "type": "secret", "group": "Hesap", "label": "T.C. kimlik no", "help": "Windows kasasında saklanır."},
  {"key": "digerCihaz", "type": "select", "group": "Bağlantı", "label": "Başka cihaz bağlıysa", "default": "ask",
   "options": [{"value": "ask", "label": "Bana sor"}, {"value": "auto", "label": "Otomatik çıkar"}]},
  {"key": "otoPilot", "type": "toggle", "group": "Otomatik pilot", "label": "Kendiliğinden bağlan", "default": false},
  {"key": "kontrolDakika", "type": "number", "label": "Kontrol aralığı", "min": 1, "max": 30, "default": 3, "unit": "dk"}
]
```

Her alanda ortak: `key` (zorunlu; harfle başlar, harf/rakam/`_`, en çok 40), `type`, `label`, `help` (alt açıklama), `group`
(aynı grup adındaki alanlar ardışık durup başlık altında toplanır).

| `type` | Ek alanlar | Modül kodunda değer |
|---|---|---|
| `toggle` | `default` (true/false) | `bool` |
| `number` | `min`, `max`, `step`, `default`, `unit` | `int` ya da `float` (sınırlar sunucuda da denetlenir) |
| `text` | `default`, `maxLength`, `placeholder` | `str` |
| `select` | `options: [{value, label}]`, `default` | seçeneğin `value`'su (`str`) |
| `secret` | `maxLength`, `placeholder` | `str`, **sadece `ctx.secret(key)` ile** |

### Gizli alanlar (`secret`)

Şifre, anahtar, T.C. kimlik no gibi bilgiler için kullan. Bu alanlar:

- **Windows Kimlik Bilgisi Yöneticisi**'nde saklanır (servis adı `Cyan Ders Yardimcisi Modul <id>`); ayar dosyasına, loga ve
  arayüze **asla yazılmaz**. Form kaydedilince alan boşaltılır; "Windows kasasında kayıtlı" yazısı ve **Sil** düğmesi görünür.
- Boş bırakılırsa mevcut değer değişmez.
- Modülde `ctx.secret("tc")` ile okunur (kasada yoksa boş metin döner).

### Ayar değerlerini kullanmak

```python
def setup(ctx):
    cfg = ctx.settings()                 # {"digerCihaz": "ask", "otoPilot": False, "kontrolDakika": 3}  ('secret' alanları yok)
    sifre = ctx.secret("sifre")          # Windows kasasından
    ctx.on_settings_changed(callback)    # kullanıcı Kaydet'e basınca çağrılır (sıradan ya da async fonksiyon)
```

`ctx.settings()` her çağrıldığında dosyadan taze okur; arka plan görevinde döngü içinde çağırırsan kullanıcı ayarı
değiştirince yeniden başlatmana gerek kalmaz. Kayıtlı olmayan alanlar için şemadaki `default` döner.

Değerler `%APPDATA%\ALMS Ders İzleme\modules\<id>\config.json` dosyasındadır. Aynı klasörde modülün kendi verisini
(`ctx.folder`) tutabilirsin; ayarlarla karışmaması için `config.json` adını kullanma.

## Kendi arayüzünde (Genel sekmesi) ayarlara bağlanmak

İstersen kendi sayfandan da ayarları okuyabilir/yazabilirsin:

```
GET  /api/modules/<id>/settings  ->  {"schema": [...], "values": {...}, "secrets": {"tc": true, "sifre": false}}
POST /api/modules/<id>/settings  <-  {"values": {...}, "secrets": {"sifre": "yeni"}, "clearSecrets": ["tc"]}
```

İstek başlığına `X-App-Token: parent.TOKEN` eklemeyi unutma. Yanıtta gizli alanların değeri yoktur, sadece "kayıtlı mı" bilgisi gelir.
