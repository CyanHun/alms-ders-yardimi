# GSB Pulse modülü

KYK / GSB yurt Wi-Fi'ı (`wifi.gsb.gov.tr`) için Cyan Ders Yardımcısı modülü.

## 1.2.0 · Modem radarı

Modemleri tara ile GSBWIFI erişim noktalarını puana göre karşılaştırabilirsin. Windows konum izni gerekebilir.
Ayarlar üzerinden otomatik seçimi açarsan üç dakikada bir kontrol edilir. Sinyal %55 altına indiğinde en az 15 puan daha iyi bir modem varsa bağlantı değişebilir.
Tam sürümü aç düğmesi orijinal Windows uygulamasını GitHub üzerinden indirir. Hesap ayarları paylaşılmaz.

## 1.1.0 · Haftalık kullanım raporu

Son yedi günün genel ve sosyal kota ölçümlerini ayrı ayrı görebilir ve CSV olarak indirebilirsin. Rapor sadece aynı gün içinde gözlenen düşüşleri toplar. Kota artışı ve paket değişikliği tüketim olarak sayılmaz. Tek ölçümlü günlerde kullanım bilinmez. Rapor çevrimdışı sürelerde eksik kalabilir.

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
