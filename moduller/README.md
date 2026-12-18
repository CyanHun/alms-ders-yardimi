# Modüller

Uygulamaya sonradan eklenen modüllerin kaynak kodu. Her klasör bir modüldür; `.zip` paketini üretmek için:

```powershell
python packaging/modul_paketle.py moduller/gsb-pulse      # -> moduller/gsb-pulse-1.1.0.zip
```

Modüller → Mağaza üzerinden kurulumdan sonra Cyan’ı tamamen kapatıp yeniden açın. Sistem tepsisine küçültme açıksa simgeye sağ tıklayıp Çık’ı seçin.

Kullanıcı `.zip`'i uygulamada **Modüller → Modül ekle** ile ekler. Nasıl modül yazılır, `module.json` biçimi, sol menüde sekme,
logo ve Ayarlar sekmesi: [docs/moduller](../docs/moduller/README.md).

| Modül | Açıklama |
|---|---|
| [Cyan Takvim](cyan-takvim) | ALMS programı ve kişisel sınav, ders ve ödevler. Hatırlatmalar için Cyan ve Windows bildirimleri açık olmalı. |
| [Notmatik](notmatik) | Geçme puanı, final barajı ve kredi ağırlıklı ortalama. Sonuçlar 100 üzerindendir. |
| [KYK Yemek](kyk-yemek) | İl ve tarih seçimiyle [KYK Yemek](https://kykyemek.org/) menüleri. Son kayıtlar çevrimdışı kullanılabilir. |
| [gsb-pulse](gsb-pulse) | KYK/GSB yurt Wi-Fi'ı için bağlantı, canlı kota takibi, günlük bütçe ve otomatik pilot |
