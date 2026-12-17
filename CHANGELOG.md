# Sürüm notları

## v1.01.1 — 17.12.2026
- Düzeltme: ALMS'nin "canlı derslerim" listesi yaklaşan dersleri de döndürüyor; panel ertesi günkü derse akşamdan
  girip "girildi" diye işaretliyordu (ders saatinde yeniden girilmeyecekti). Artık listedeki derse sadece ders saati
  geldiyse (2 dk erken) girilir.
- Ham veri logundan imzalı/geçici linkler (avatar) çıkarıldı.

## v1.01 — 17.12.2026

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
