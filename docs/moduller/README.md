# Cyan Ders Yardımcısı: modüller

Modüller uygulamaya yeni bölümler ekler. Sol menüde kendi adı ve logosuyla bir sekme açar, istersen **Ayarlar** sekmesi de
sunar. Mantık Visual Studio Code eklentilerine benzer: kurulur, açılıp kapatılır, silinir; her modülün sürümü, yazarı,
izinleri ve açıklaması **Modüller** sayfasında görünür.

## Kullanıcılar için

1. Modülün `.zip` paketini indir (örneğin [`gsb-pulse`](../../moduller/gsb-pulse/README.md)).
2. Uygulamada sol menüden **Modüller → Modül ekle** de ve `.zip`'i seç.
3. Uygulama paketi **kod çalıştırmadan** inceler; modülün adı, yazarı ve izinleri bir onay penceresinde görünür. **Kur**'a bas.
4. Uygulamayı kapatıp yeniden aç. Modül sol menüde görünür.
5. Modülün sayfasındaki **Ayarlar** sekmesinden (varsa) ayarlarını yap.

Kapatmak için **Modüller → modülü seç → Devre dışı bırak**, kaldırmak için **Sil**. Silince modülün dosyaları, kaydettiği veriler ve
Windows kasasındaki gizli bilgileri (şifre gibi) de silinir.

> **Güvenlik:** Modüller uygulamayla **aynı yetkiyle çalışır**: ALMS oturumunu ve bilgisayarındaki dosyaları kullanabilirler.
> Sadece güvendiğin kişi ya da kaynaklardan modül ekle. Ayrıntılar: [guvenlik.md](guvenlik.md).

## Modül yazanlar için

| Belge | İçerik |
|---|---|
| [paket-bicimi.md](paket-bicimi.md) | Klasör yapısı, `module.json` alanları, paketleme, doğrulama kuralları |
| [sekme-logo-ayarlar.md](sekme-logo-ayarlar.md) | Sol menüde sekme, logo ve renk; otomatik **Ayarlar** sekmesi; gizli alanlar |
| [gelistirici-api.md](gelistirici-api.md) | `setup(ctx)`: API uçları, ayarlar, arka plan görevi, modül sayfası |
| [guvenlik.md](guvenlik.md) | İzinler, kurallar, topluluk modüllerinin onay süreci |

En kısa yol: [`docs/ornek-modul`](../ornek-modul) klasörünü kopyala, `module.json` içindeki bilgileri değiştir,
`python packaging/modul_paketle.py <klasörün>` ile `.zip` üret.

Gerçek bir örnek: [`moduller/gsb-pulse`](../../moduller/gsb-pulse) (KYK/GSB yurt Wi-Fi'ı için bağlantı, kota takibi ve
otomatik pilot; kendi logosu, ayar sekmesi, arka plan görevi ve Windows kasası kullanır).

## Katkı: modülünü yayınlatmak

İleride topluluk modülleri depoya bir çekme isteği (pull request) ile gönderilecek, incelenip onaylanınca
**Modüller → Keşfet** listesine eklenecek. Şimdilik modülünü `.zip` olarak doğrudan paylaşabilirsin.

## Mağazaya modül önerme

[Modül önerisi açın](https://github.com/CyanHun/alms-ders-yardimi/issues/new?template=modul.yml). Herkese açık kaynak kodunu, sürümü, lisansı, izinleri ve örnek verilerle alınmış görüntüleri ekleyin. Başvuru kod çalıştırmaz ve otomatik yayın yapmaz.

Kendi paketiniz için **Modüller → Modül ekle** yolunu kullanın. Yalnızca güvendiğiniz kodu çalıştırın. ZIP paketleri uygulamanın yetkileriyle çalışır. Kurulumdan sonra sağ üstten **Yeniden başlat** seçeneğini kullanın.

### Sol menü ve önizlemeler

Sayfası olan modüller varsayılan olarak sol menüye eklenir. İsteğe bağlı olarak `module.json` içinde `"sidebar": false` ile kısayolu kapatabilirsiniz. Modül yine Kurulu listesinden açılabilir. Önizlemeler için `"screenshots": ["ana.png", "ayarlar.webp"]` ekleyin. Görüntüler doğrudan `ui/` altında olmalı. En fazla dört PNG, JPEG veya WebP dosyası kabul edilir. Her biri en çok 600.000 bayt olabilir.

### Yayın sorumlusu için inceleme

1. Sabit bir sürümü inceleyin. Ağ isteklerini, dosya erişimini, izin beyanını, arka plan görevlerini ve dağıtım lisansını kontrol edin. Demo hesapla test edin.
2. Kaynakları `moduller/<id>/` altına alın. Onaylanan simgeyi ve kişisel bilgi içermeyen görüntüleri `desktop/ui/catalog/` içine ekleyin. SVG içeriğini de inceleyin.
3. Temiz bir LF çalışma kopyasında, yalnızca dağıtılacak dosyaların bulunduğu klasör için `desktop.modules.trust.fingerprint` ile SHA-256 parmak izini hesaplayın. `approved.json` içine mevcut kayıtları örnek alarak geliştirici, kaynak bağlantısı, sürüm, özellikler, izinler, görseller ve parmak izini ekleyin.
4. `python -m pytest tests/test_gallery.py` ile dosyaların onay kaydıyla eşleştiğini sınayın. Yayın iş akışı sadece listelenmiş modülleri paketler. Değişen sürümün incelenmesi ve yeni kayıtla yayımlanması gerekir. Resmî paket etiketi kurulum kanalından bağımsız olarak dosya eşleşmesini belirtir.
