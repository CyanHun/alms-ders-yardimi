# Modüllerde güvenlik

## Kullanıcı için

- Bir modül uygulamayla **aynı yetkiyle çalışır**: ALMS oturumunu görebilir, bilgisayarındaki dosyalara erişebilir, internete
  istek gönderebilir. Modül sana ancak yazarına güvendiğin kadar güvenlidir.
- Kurulum onayındaki **izinler** listesi modülün yazarının beyanıdır; uygulama bunları **denetlemez ve kısıtlamaz**.
  Listede olmayan bir şey yapmayacağını garanti etmez.
- Uygulama paketi eklerken **kodu çalıştırmaz**; yalnızca boyut/yol/biçim denetimi yapar ve bilgileri gösterir.
  Çalıştırılabilir dosya (`.exe .dll .bat .ps1 ...`) içeren paketlerde ek uyarı çıkar.
- Emin değilsen modülü **Devre dışı bırak** ya da **Sil**. Silince dosyaları, verileri ve Windows kasasına kaydettiği
  gizli bilgiler de silinir. Modülü silmeden sadece bir gizli bilgiyi kaldırmak istersen modülün Ayarlar sekmesindeki **Sil** düğmesini kullan.
- Yerel sunucu yalnızca `127.0.0.1`'i dinler ve her açılışta üretilen rastgele bir anahtarla korunur; modülün API uçları da aynı anahtarı ister.

## Modül yazarı için kurallar

1. **Gizli bilgi dosyaya yazılmaz.** Şifre, token, kimlik no gibi veriler için `secret` türünde ayar kullan
   ([sekme-logo-ayarlar.md](sekme-logo-ayarlar.md)); loga ve arayüze yazma. Arayüzde maskele (`123••••••01` gibi).
2. **Sadece gerektiği adrese bağlan** ve `permissions` listesinde hangi adrese bağlandığını söyle. TLS doğrulamasını kapatma;
   sertifika doğrulanamazsa kimlik bilgisi gönderme.
3. **Yönlendirmelere güvenme.** Kimlik bilgisi içeren bir isteğin yönlendirdiği adresin beklediğin sunucu olduğunu denetle.
4. **CAPTCHA, doğrulama ya da kota/sınırlama mekanizmalarını aşmaya çalışma.** Modül kullanıcının kendi hesabı ve kendi
   cihazı adına, hizmetin kendi arayüzünün yapabildiği işleri yapmalıdır.
5. **Kullanıcıya sormadan geri alınamaz iş yapma** (başka bir oturumu sonlandırmak, veri silmek gibi). GSB Pulse bunu
   "Bana sor / Otomatik çıkar / Dokunma" seçeneğiyle ve onay penceresiyle çözer; otomatik pilot hiçbir zaman başka cihazı çıkarmaz.
6. **`ui/` klasörüne gizli bilgi koyma**; statik dosyalar anahtarsız sunulur.
7. Başka bir projeden kod ya da protokol bilgisi aldıysan lisansına uy; `license` ve `credits` alanlarını doldur, paketin içine
   `NOTICE.md` koy (GSB Pulse örneğine bak).
8. Modül hata verdiğinde uygulamayı bozma: istisnaları yakala, `ctx.log` ile yaz, kullanıcıya anlaşılır mesaj göster.

## Topluluk modülleri: onay süreci (planlanan)

Amaç, herkesin modül yazabildiği ama kullanıcıların güvenle seçebildiği bir liste:

1. Yazar modülünü bu depoya **çekme isteği (pull request)** ile `moduller/<id>/` klasörü olarak gönderir.
2. Bakımcı kodu satır satır okur: gizli bilgi kullanımı, ağ adresleri, `permissions` dürüstlüğü, lisans uyumu.
3. Onaylanırsa modül, her sürümde elle doğrulanmış bir `.zip` olarak **Releases** sayfasına ve uygulamadaki
   **Modüller → Keşfet** listesine eklenir. Güncellemeler de aynı incelemeden geçer.
4. Onaylanmamış modüller yine de elle `.zip` ile eklenebilir; sorumluluk kullanıcıdadır.

Bir modülde güvenlik sorunu fark edersen lütfen depoda gizli bir güvenlik bildirimi (Security → Report a vulnerability) aç.
