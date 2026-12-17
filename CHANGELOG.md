# Sürüm notları

## Masaüstü 0.8.0 — 18.12.2026
- Modüller: sol menüde modülün kendi logosu ve rengi; modül sayfasında **Genel / Ayarlar** sekmeleri; `module.json` ayar şemasından
  otomatik Ayarlar formu; gizli alanlar (şifre vb.) Windows kasasında; arka plan görevi (`ctx.add_background`). Belgeler: `docs/moduller/`.
- **GSB Pulse modülü** (`moduller/gsb-pulse`): KYK/GSB yurt Wi-Fi'ı için bağlan, canlı kota, günlük bütçe, başka cihazı çıkarma, otomatik pilot,
  kota geçmişi. UruxUs/gsb-pulse (MIT) projesinden esinlenilerek yeniden yazıldı.
- Düzeltme: "Ders pencerelerini göster" açık derslerin tarayıcısında uygulanmıyordu; artık dersleri yeniden açmayı önerip hemen uyguluyor.
- Düzeltme: kaldırırken tüm kayıtlı hesapların şifresi kasadan silinir; modül silinince modülün gizli bilgileri de silinir.
- Aşama dalları `main`'e birleştirildi; MIT lisansı eklendi.

## Masaüstü 0.7.0 — 18.12.2026 (Cyan Ders Yardımcısı)
- Çoklu hesap: hesap ekle, hesaplar arasında geç, kaldır. Hesap değişince açık dersler kapanır, indirmeler iptal edilir.
- Modüller sayfası: kur, aç/kapat, sil; sürüm, yazar, izinler. `.zip` paketi eklemeden önce kod çalıştırılmadan incelenir.
- Yeni tasarım: Cyan logosu, galaksi arka planı (yan menü dahil), 6 tema (Nebula ve Cyan Gece yeni arka planlarla).
- Ayarlar: "Ders yüzdesi payı" (açıklamalı, önerilen 0), "Varsayılan ayarlara dön"; ödev dosyaları varsayılan dahil.
- Uygulama adı: Cyan Ders Yardımcısı. Güncelleyici GitHub'dan (`CyanHun/alms-ders-yardimi`) otomatik sürüm alır.
- Kaldırmada tüm kayıtlı hesapların şifresi Windows kasasından silinir.

## Masaüstü 0.6.0 (yayınlanmadı)
- Kurulum programı (`...Kurulum-X.Y.Z.exe`), otomatik güncelleyici (SHA-256 doğrulamalı) ve modül altyapısı.
- Cyan tasarımı, temalar, Kayıtlar menünün en altında.

## Masaüstü 0.5.0 — 17.12.2026

### Aşama 5: paket
- Windows programı: `ALMS-Ders-Izleme.exe` + `_internal/` (Python gerektirmez), zip olarak dağıtılır.
  Tarayıcı paketlenmez, bilgisayardaki Edge (yoksa Chrome) kullanılır. Simge ve sürüm bilgisi eklendi.
- `python packaging/build.py`: simge, sürüm bilgisi, PyInstaller ve zip tek komutta.
- Tek kopya kilidi: program ikinci kez açılırsa uyarı verip kapanır.
- `--tani` tanılama: tarayıcı ve şifre kasası kontrolü (paketlenmiş .exe'de Edge açıldı, WinVault erişildi).
- Konsolsuz pakette log hatası düzeltildi.
- Materyaller: bir ders açılınca haftalar kapalı gelir; kullanıcının açtıkları liste yenilenince açık kalır.
- Pakete `KULLANIM.txt` (kurulum ve kullanım) eklendi.
- Tek dosyalık `.exe` de üretilir (`ALMS_ONEFILE=1`): sadece exe indirip çift tıklamak yeterli; açılış ~7 sn.
- 67 birim testi.

## Masaüstü 0.4.0 (yayınlanmadı)

### Aşama 4: materyal indirme
- Materyaller sayfası: ders seç, dosyaları haftalara göre gör, seçerek indir; uygulama kendi kendine bir şey indirmez.
- Klasör düzeni: `<ana klasör>/<Ders>/[<Hafta>/]<dosya>`; "Haftalara ayır" açılıp kapatılabilir.
- Ana klasör: varsayılan uygulamanın klasöründeki `İndirilenler`; "Windows İndirilenler" ya da Windows'un "Klasör seç" penceresiyle herhangi bir yer.
- Aynı boyutta dosya varsa atlanır; aynı adda farklı dosya `ad (2).uzantı` olur; yarım dosya kalmaz (`.part`); Windows'a uygun dosya adları.
- Aynı anda 3 indirme, ilerleme çubuğu, hata gösterimi, "Klasörde göster".
- İsteğe bağlı: ödev (Assignment) dosyaları.
- "Tüm dersler" sekmesi: dersler ve haftalar katlanabilir başlıklar (▸/▾), "Hepsini aç/kapat".
- "Tüm derslerin tüm materyallerini indir": önce dosya sayısı/boyutu ile onay, zaten inmiş olanlar atlanır.
- Seçili ders sekmesine tekrar basınca seçim kalkar ve liste kapanır.
- ALMS: `contentpagemenu` ile hafta adları; dosya: giriş anahtarıyla imzalı depolama linki alınıp indirilir (17.12.2026 doğrulandı).
- 65 birim testi.

## Masaüstü 0.3.0 (yayınlanmadı)

### Aşama 3: masaüstü uygulaması
- `python -m desktop.app`: kendi penceresinde (pywebview/WebView2) açılan uygulama; `--demo`, `--tarayici`.
- Yeni arayüz: giriş, Özet (sayılar, sıradaki canlı ders geri sayımı, ders bazında ilerleme), Bölmeler (sayaç,
  bu oturum, ALMS'nin henüz saymadığı süre, hedef çizgisi, kapatırken kayıp uyarısı), Dersler (filtre, arama, bölmede aç),
  Ayarlar (1–8 bölme + bilgisayara göre öneri, 7/24, canlı ders, pencereleri göster, pay), Kayıtlar, Hesap.
- ALMS şifresi Windows Kimlik Bilgisi Yöneticisi'nde; çıkış yapınca kasadan silinir.
- Yerel API: sadece 127.0.0.1, her açılışta rastgele anahtar, Host denetimi.
- Motor: bölme sayısı çalışırken değişebilir (kalıcı); hesap yokken döngü bekler; kapanışta oynatıcı düzgün kapanır.
- Girişten sonra 7/24 mod bölmeleri hemen doldurur.
- 58 birim testi.

## Masaüstü 0.2.0 (yayınlanmadı)

### Aşama 2: masaüstü oynatıcısı
- `desktop/playwright_player.py`: Playwright ile bilgisayardaki Edge/Chrome. Tek tarayıcı, her bölme ayrı bağlam; varsayılan gizli (headless).
- Kayıt kendiliğinden başlar; buton "Oynat" derse basılır, "Duraklat" derse dokunulmaz. Çerez bildirimi otomatik kabul edilir.
- Kapatırken önce duraklatılır (Perculus son veriyi gönderir), sonra bağlam kapanır; motor beklemez.
- `state()`: sayaç, oynuyor mu, bu oturumda oynanan ve ALMS'nin henüz saymadığı süre.
- `desktop/resources.py`: boş RAM ve çekirdek sayısına göre kaç ders izlenebileceği önerisi.
- `docs/perculus-sayim.md`: Perculus'un `replay-watch` isteği ve ALMS'nin 310 sn'lik blok sayımı (5 ölçümle doğrulandı).
- Doğrulama: tek Edge'de 2 ders 11 dk gizli oynadı, ALMS ikisine de 620 sn ekledi.
- 47 birim testi.

## Çekirdek ayrıştırıldı (yayınlanmadı)

### Aşama 1: ortak çekirdek
- Panel kodu `almscore/` çekirdeğine ayrıldı: ALMS istemcisi, ders kuralları, bölme motoru, depolama.
- Tarayıcı katmanı `Player` arayüzünün arkasına alındı; VDS'te Chromium/Xvfb (`panel/vds_player.py`), masaüstünde Playwright gelecek.
- Bölme sayısı sabit 4 değil; oynatıcı kaç bölme sunuyorsa (masaüstünde 1–8).
- Okul adresleri `SchoolConfig` ile ayrıldı (varsayılan KÜN).
- 40 birim testi (`tests/`), ağ ve tarayıcı olmadan.
- Davranış değişmedi: sunucuda yan konteynerde v1.01 ile karşılaştırıldı, 26 dersin tüm alanları, özet ve hesap aynı.
- Docker imajı artık deponun kökünden derlenir: `docker build -f panel/Dockerfile .`
- Küçük düzeltme: token iki kez reddedilirse istek sessizce boş dönmek yerine hata verir.

## VDS paneli v1.01.1 — 17.12.2026
- Düzeltme: ALMS'nin "canlı derslerim" listesi yaklaşan dersleri de döndürüyor; panel ertesi günkü derse akşamdan
  girip "girildi" diye işaretliyordu. Artık listedeki derse sadece ders saati geldiyse (2 dk erken) girilir.
- Ham veri logundan imzalı/geçici linkler (avatar) çıkarıldı.
- Not: Bu düzeltme çekirdeğe (`almscore/`) da taşındı; VDS'e henüz yeni çekirdekli sürüm (v1.02) kurulmadı.

## VDS paneli v1.01 — 17.12.2026

VDS'te çalışan ilk kararlı sürüm.

### İzleme
- ALMS (KÜN) dersleri hesaptan otomatik çekilir, ders listesi koda gömülü değil.
- 4 bölmede (2x2) aynı anda tekrar izleme; bölmeler 7/24 kendiliğinden dolar.
- Tamamlanma ALMS'nin kurallarıyla hesaplanır:
  - "Canlı veya Tekrar İzleme Oranı": canlı ve tekrardan yüksek olan, dersin kriteriyle karşılaştırılır.
  - "Canlı veya Arşiv Katılım": yüzde aranmaz, katılım yeterli.
- Hedef = ders kriteri + ayarlanabilir güvenlik payı.
- İzleme sırası: önce ALMS'de geçmeyenler (içlerinde önce katılım dersleri), sonra pay altındakiler.
- Takılma algılama: 12 dk tekrar oranı artmazsa bölme kapanır; hiç artmayan ders 6 saat sıra dışı.
- Henüz yapılmamış (gelecek) dersler tekrar izlemeye girmez.

### Canlı ders
- ALMS canlı ders listesi ve ders saatine göre iki yoldan otomatik giriş (08:58 gibi 2 dk önce başlar).
- Başarısız giriş her dakika yeniden denenir.
- Canlı bölme ders saati bitmeden kapanmaz; ders listeden düştükten 10 dk sonra kapanır.
- Bölmeler doluysa en az öncelikli dersin bölmesi kullanılır.

### Panel
- Kendi giriş sayfası (çerezli oturum, beni hatırla, çıkış), Basic Auth yok.
- ALMS hesabı panelden değiştirilebilir (önce giriş denenir), hesabın adı görünür.
- Telefona uygun görünüm, açık bölmenin butonu yeşil.
- Ayrıntılı kalıcı log (5 MB x 10 dönen dosya), panelde log görüntüleyici, canlı derste otomatik ekran görüntüsü.
- Chromium çerez bildirimi eklentiyle otomatik kabul edilir.

### Bilinen eksikler
- Bölme kapatılırken Perculus'un son birkaç dakikalık izleme verisi kaybolabilir (tarayıcı birden kapanıyor).
- Canlı ders otomatik girişi gerçek bir canlı derste henüz denenmedi.
