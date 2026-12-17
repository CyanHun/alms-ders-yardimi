# Paket biçimi

Bir modül, kendi klasöründe duran dosyalardan oluşur ve `.zip` olarak dağıtılır.

```
gsb-pulse/
├── module.json      kimlik, sürüm, açıklama, izinler, ayar şeması   (zorunlu)
├── __init__.py      setup(ctx) fonksiyonu                            (zorunlu; boş olabilir)
├── portal.py        istediğin kadar ek .py dosyası (göreli import ile: from .portal import X)
├── NOTICE.md        kaynak/lisans bildirimi                          (isteğe bağlı)
└── ui/
    ├── index.html   modülün sayfası (sol menüde görünür)             (isteğe bağlı)
    └── icon.svg     menü logosu                                      (isteğe bağlı)
```

`.zip` içinde dosyalar ya doğrudan kökte ya da **tek bir üst klasörün** içinde olabilir. `module.json` ve `__init__.py`
aynı yerde bulunmalıdır.

## module.json

```json
{
  "id": "gsb-pulse",
  "title": "GSB Pulse",
  "version": "1.0.0",
  "author": "Ad Soyad",
  "description": "Ne işe yaradığını anlatan kısa metin.",
  "icon": "icon.svg",
  "accent": "#34d399",
  "license": "MIT",
  "credits": "Esinlenilen proje: ...",
  "homepage": "https://github.com/...",
  "permissions": ["wifi.gsb.gov.tr portalına bağlanır", "Şifreni Windows kasasında saklar"],
  "settings": [ ... ]
}
```

| Alan | Zorunlu | Açıklama |
|---|---|---|
| `id` | evet | Küçük harf, rakam ve tire; 2-40 karakter; harf ya da rakamla başlar. Klasör adıyla aynı olur. Uygulamayla gelen bir modülün kimliği kullanılamaz. |
| `title` | hayır | Sol menüde ve Modüller sayfasında görünen ad (en fazla 60 karakter). Yoksa `id`. |
| `version` | hayır | `1.0.0` biçiminde (en çok 4 sayı). Yoksa `0.1.0`. Aynı `id` ile daha yeni paket eklenirse eskisinin yerine geçer. |
| `author`, `description` | hayır | Modüller sayfasında gösterilir (açıklama en fazla 600 karakter). |
| `icon` | hayır | Menü logosu: kısa bir emoji/karakter (`"📡"`) **ya da** `ui/` klasöründeki bir resim dosyası (`"icon.svg"`; `.svg .png .webp .jpg`). Ayrıntı: [sekme-logo-ayarlar.md](sekme-logo-ayarlar.md). |
| `accent` | hayır | Modülün vurgu rengi (`#rrggbb`): menüde seçiliyken ve başlıkta parlar. |
| `license`, `credits` | hayır | Lisans adı ve kaynak/teşekkür notu. Başka bir projeden esinlendiysen mutlaka yaz. |
| `homepage` | hayır | `https://` ile başlayan adres. |
| `permissions` | hayır | Modülün neye eriştiğini kullanıcıya anlatan liste (en çok 12 madde). Kurulum onayında gösterilir. **Bilgilendirme amaçlıdır, bir kısıtlama değildir**; dürüst yaz. |
| `settings` | hayır | Ayar şeması. Varsa modül sayfasında otomatik bir **Ayarlar** sekmesi çıkar. Bkz. [sekme-logo-ayarlar.md](sekme-logo-ayarlar.md). |

## Paketleme

```powershell
python packaging/modul_paketle.py moduller/gsb-pulse
# -> moduller/gsb-pulse-1.0.0.zip   (kurmadan önce aynı doğrulamadan geçirir)
```

Elle de yapabilirsin: klasörün içeriğini `.zip` yap (`__pycache__` hariç).

## Doğrulama kuralları

Uygulama `.zip`'i eklerken **kod çalıştırmadan** şunları denetler; biri tutmazsa paket reddedilir ve nedeni söylenir:

- Dosya `.zip` olmalı; en fazla 20 MB, açılmış hâli en fazla 60 MB, en çok 400 dosya.
- Dosya yollarında `..`, mutlak yol ya da sürücü harfi olamaz (zip-slip koruması).
- `module.json` geçerli JSON olmalı; `id` kuralı ve `version` biçimi sağlanmalı.
- `__init__.py` bulunmalı.
- `settings` şeması geçerli olmalı (alan türleri, `key` biçimi, `min ≤ max`, `select` için seçenekler).
- Paket çalıştırılabilir dosya içeriyorsa (`.exe .dll .pyd .bat .ps1 ...`) kurulum onayında **uyarı** gösterilir.

## Kurulum yeri ve güncelleme

Paket `%APPDATA%\ALMS Ders İzleme\extensions\<id>\` klasörüne açılır; modülün kendi verisi
`%APPDATA%\ALMS Ders İzleme\modules\<id>\` altında tutulur (ayarlar `config.json`, `ctx.folder` içindeki dosyaların hepsi).
Yeni sürümü aynı yoldan eklemen yeterli: eski dosyaların yerine geçer, ayarların ve verilerin korunur.
Kurulum, güncelleme ve silme sonrası değişikliğin işlemesi için **uygulama yeniden açılmalıdır**.

## Kısıtlar

- Modül kodu uygulamanın içindeki Python ile çalışır; yalnızca **uygulamayla paketlenmiş kütüphaneler** (standart
  kütüphane, `aiohttp`, `keyring`, `psutil`, `playwright`...) kullanılabilir. Harici paket gerekiyorsa uygulamanın
  `packaging/alms.spec` dosyasına eklenmesi gerekir; bunun için bir sorun/çekme isteği aç.
- Modül hatası uygulamayı durdurmaz: modül "Hata" olarak işaretlenir, ayrıntı **Kayıtlar** sayfasında görünür.
