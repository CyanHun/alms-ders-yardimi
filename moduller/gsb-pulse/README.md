# GSB Pulse modülü

KYK / GSB yurt Wi-Fi'ı (`wifi.gsb.gov.tr`) için Cyan Ders Yardımcısı modülü.

## Ne yapar?
- **Tek tıkla bağlan / oturumu kapat:** portalın kendi giriş akışıyla, akşam yoğunluğunda yeniden deneyerek.
- **Canlı kota:** genel ve sosyal medya kotası, kullanılan/kalan, kalan süre, **günlük bütçe**, **bugün harcanan**, kota geçmişi grafiği.
- **Başka cihaz bağlıysa:** "Bana sor / Otomatik çıkar / Dokunma" seçeneği; "Bana sor" modunda onay penceresi çıkar.
- **Otomatik pilot:** GSB Wi-Fi'dayken oturum düşerse kayıtlı bilgilerle yeniden girer. Başka cihazı **asla** çıkarmaz;
  oturumu kendin kapatırsan duraklar. Şifre yanlışsa ya da CAPTCHA çıkarsa durur.
- **Kota uyarısı:** kalan kota belirlediğin yüzdenin altına inince uyarır.

## Kurulum
1. `gsb-pulse-1.0.0.zip` dosyasını indir (ya da `python packaging/modul_paketle.py moduller/gsb-pulse` ile üret).
2. Uygulamada **Modüller → Modül ekle**, onay penceresinde **Kur**.
3. Uygulamayı kapatıp yeniden aç. Sol menüde **GSB Pulse** çıkar.
4. Modül sayfasında **Ayarlar** sekmesine T.C. kimlik no ve portal şifreni gir (Windows Kimlik Bilgisi Yöneticisi'nde saklanır).

## Gizlilik ve güvenlik
- Sadece `https://wifi.gsb.gov.tr` adresine bağlanır; başka adrese yönlendirme durdurulur.
- TLS sertifikası **her zaman doğrulanır**; doğrulanamazsa şifren gönderilmez.
- CAPTCHA aşılmaz: çıkarsa tarayıcıdan giriş yapman istenir.
- T.C. kimlik no ve şifre dosyaya ve loga yazılmaz.

## Özgün proje hakkında
Bu modül [UruxUs/gsb-pulse](https://github.com/UruxUs/gsb-pulse) (MIT) projesinden esinlenilerek ve protokol bilgisi oradan
öğrenilerek yeniden yazıldı; Windows, Android ve Linux için tam uygulamayı, DNS/WARP yönetimini ve modem radarını orada bulabilirsin.
Ayrıntı ve lisans metni: [NOTICE.md](NOTICE.md).

> **Not:** Modül gerçek portala karşı henüz sahada denenmedi; ayrıştırıcı ve giriş akışı sahte bir yerel portala karşı test edildi
> (`tests/test_gsb_pulse.py`). Portal arayüzü değişirse sayfa etiketleri güncellenmelidir; bir sorun görürsen **Kayıtlar** sayfasındaki
> `gsb-pulse` satırlarıyla birlikte bildir.
