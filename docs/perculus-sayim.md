# Perculus / ALMS izleme sayımı (ölçüm notları)

17.12.2026'da tamamlanmış iki ders (TBT 4. ve 9. Hafta) üzerinde ölçüldü. Tarayıcı: Playwright + Edge, gizli (headless), ses kapalı.

## Perculus ne gönderiyor?
Kayıt oynarken **30 saniyede bir**, duraklatınca **hemen**:

```
POST https://kapadokya.perculus.com/iapi/log/replay-watch
{"segments":[{"from":0,"to":213}],"recording_duration":7328,"replay_speed":1}
```

- `segments`: bu oturumda kaydın izlenen aralıkları (saniye). Her istekte büyüyerek yeniden gönderilir.
- Websocket kullanılmıyor. Duraklatıldıktan sonra ve sayfadan çıkarken başka istek yok.
- Yeni (temiz) tarayıcıyla açılan kayıt 0. saniyeden başlar. Kalıcı profilde (VDS) Perculus kaldığı yerden devam eder.

## ALMS ne sayıyor?
`calculateprogress` sonrası `enrollment.replaySeconds`:

| Oturum | Kesintisiz izleme | ALMS'nin eklediği |
|---|---|---|
| VDS yan konteyner | 25 sn | 0 |
| 9. Hafta | 213 sn | 0 |
| 4. Hafta | 368 sn | 310 |
| 4. Hafta | 526 sn | 310 |
| 4. ve 9. Hafta (aynı anda, tek Edge) | ~665 sn | 620 (her biri) |

**Kural:** her oturumda **310 saniyelik tam bloklar** sayılır, yarım kalan son blok kaybolur. Aynı aralığı tekrar izlemek de sayılır (4. Hafta'da iki oturumun birleşimi 526 sn iken ALMS 620 saydı). Ölçümden 1–3 dakika sonra tekrar bakıldığında değer değişmedi, yani gecikmeli ekleme yok.

`replayProgress` yüzdesi = `replaySeconds / kayıt süresi` (örn. 620 / 7329 = %8).

## Tasarıma etkisi
- Bölmeleri gereksiz kapatmamak/yeniden başlatmamak: her kapatma ortalama ~2,5 dk kaybettirir.
- Kapatmadan önce oynatıcı duraklatılır (son veri gider), ama yarım blok yine de sayılmaz.
- `PlaywrightPlayer.state()` → `sessionSeconds`, `unsavedSeconds`: arayüz "şimdi kapatırsan X sn sayılmaz" diyebilir.
- Takılma algılama (`STALL_MIN = 12`) blok aralığından (5 dk 10 sn) uzun olmalı; öyle.

## Açık sorular
- `replay_speed` (1x/1,5x/2x) sayımı nasıl etkiliyor? Denenmedi.
- Canlı derste (`/iapi/log/...` canlı karşılığı) sayım nasıl? 18.12.2026 canlı ders testinde VDS loglarından bakılacak.
