# Modüller

Uygulamaya sonradan eklenen modüllerin kaynak kodu. Her klasör bir modüldür; `.zip` paketini üretmek için:

```powershell
python packaging/modul_paketle.py moduller/gsb-pulse      # -> moduller/gsb-pulse-1.0.0.zip
```

Kullanıcı `.zip`'i uygulamada **Modüller → Modül ekle** ile ekler. Nasıl modül yazılır, `module.json` biçimi, sol menüde sekme,
logo ve Ayarlar sekmesi: [docs/moduller](../docs/moduller/README.md).

| Modül | Açıklama |
|---|---|
| [gsb-pulse](gsb-pulse) | KYK/GSB yurt Wi-Fi'ı için bağlantı, canlı kota takibi, günlük bütçe ve otomatik pilot |
