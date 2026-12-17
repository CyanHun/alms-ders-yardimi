# Cyan Ders Yardımcısı

Kapadokya Üniversitesi uzaktan eğitim sistemindeki (ALMS / Perculus) ders kayıtlarını aynı anda birden çok bölmede oynatan, canlı derslere otomatik giren, izleme yüzdelerini takip eden ve ders materyallerini indirmeye yarayan araç. İki biçimde çalışır:

- **Masaüstü uygulaması (Windows):** [Releases](../../releases) sayfasından indirilir, otomatik güncellenir, modül eklenebilir.
- **VDS paneli:** kendi sunucunda 7/24 çalıştırmak için (Docker).

Sürüm notları: [CHANGELOG.md](CHANGELOG.md) · Modül yazmak: [docs/moduller](docs/moduller/README.md) · Lisans: [MIT](LICENSE)

## Nasıl çalışır?
1. **Çekirdek** (`almscore/`) ALMS'ye giriş yapar, dersleri, yüzdeleri ve canlı dersleri API'den okur; hangi dersin hangi bölmede açılacağına karar verir. VDS paneli ve masaüstü uygulaması aynı çekirdeği kullanır.
2. Bir dersi açmak için ALMS'den Perculus giriş linki ister (`api/virtualclass/join`) ve linki bir **Chromium** penceresinde açar.
3. Chromium pencereleri **Xvfb** sanal ekranında (1920x1080) 2x2 dizilir; **xdotool** pencereleri yerleştirir ve oynatır.
4. Perculus izlenen süreyi kendisi kaydeder; panel 3 dakikada bir `calculateprogress` ile yüzdeleri günceller.
5. **x11vnc + noVNC** sanal ekranı panele canlı aktarır.
6. Önde **nginx** (HTTPS) ve kendi giriş servisi (`auth/auth.py`) çalışır.

## Klasörler
| Yol | İçerik |
|---|---|
| `almscore/` | Ortak çekirdek: `client.py` (ALMS API), `lessons.py` (tamamlanma kuralları), `engine.py` (bölme motoru), `storage.py` (ayar/hesap dosyaları) |
| `panel/` | VDS paneli: web sunucusu (`server.py`), Chromium/Xvfb oynatıcısı (`vds_player.py`), arayüz (`static/index.html`), çerez eklentisi (`ext/`) |
| `desktop/` | Masaüstü uygulaması: `app.py` (başlatıcı), `app_server.py` (yerel API), `ui/` (arayüz), `playwright_player.py` (Edge oynatıcısı), `secure_storage.py` (Windows şifre kasası), `resources.py` (bölme önerisi), `demo.py` |
| `docs/` | Ölçüm notları (`perculus-sayim.md`: ALMS izlemeyi nasıl sayıyor) |
| `tests/` | Birim testleri (ağ ve tarayıcı gerektirmez): `python -m pytest tests` |
| `auth/` | Panelin giriş sayfası ve oturum çerezi (systemd servisi) |
| `nginx/` | Örnek nginx ayarı (`PANEL_ALAN_ADI`, `SUNUCU_IP` yer tutucularıyla) |

## Masaüstü uygulaması: hazır paket
GitHub **Releases** sayfasından ya tek dosyalık `ALMS-Ders-Izleme-<sürüm>.exe`'yi indirip çift tıkla, ya da `ALMS-Ders-Izleme-<sürüm>-windows.zip`'i bir klasöre çıkarıp içindeki `ALMS-Ders-Izleme.exe`'yi çalıştır (daha hızlı açılır). Ayrıntılar paketteki `KULLANIM.txt` içinde. Paketi kendin derlemek için: `python packaging/build.py` (PyInstaller ve Pillow gerekir).

Sorun olursa: `ALMS-Ders-Izleme.exe --tani` tarayıcı ve şifre kasasını kontrol eder.

## Masaüstü uygulaması (Windows, geliştirme sürümü)
```powershell
python -m venv venv
venv\Scripts\pip install -r desktop\requirements.txt
venv\Scripts\python -m desktop.app            # uygulama penceresi
venv\Scripts\python -m desktop.app --demo     # sahte verilerle (ALMS'ye bağlanmaz)
```
- Tarayıcı olarak bilgisayardaki **Edge** (yoksa Chrome) kullanılır; `playwright install` gerekmez.
- ALMS şifresi **Windows Kimlik Bilgisi Yöneticisi**'nde saklanır (dosyaya yazılmaz). Ayarlar ve kayıtlar: `%APPDATA%\ALMS Ders İzleme`.
- Yerel sunucu sadece `127.0.0.1`'i dinler ve her açılışta üretilen rastgele bir anahtarla korunur.

## Kurulum (Ubuntu VDS)
```bash
# 1) Panel imajı (deponun kökünden derlenir)
cp panel/.env.example panel/.env   # ALMS numarası ve şifresi (sonra panelden de değiştirilebilir)
docker build -f panel/Dockerfile -t almsp-panel:latest .
mkdir -p /opt/almsp-panel/config /opt/almsp-panel/profiles && chmod 700 /opt/almsp-panel/config
docker run -d --name almsp-panel --restart unless-stopped --shm-size 2g \
  -p 127.0.0.1:6081:6080 -p 127.0.0.1:8091:8090 \
  --env-file panel/.env \
  -v /opt/almsp-panel/config:/config \
  -v /opt/almsp-panel/profiles:/data/profiles \
  almsp-panel:latest

# 2) Giriş servisi (kullanıcılar htpasswd dosyasından, SHA-512)
mkdir -p /opt/almsp-auth && cp auth/auth.py /opt/almsp-auth/
htpasswd -B -c /opt/almsp-panel/.htpasswd kullanici   # ya da: openssl passwd -6
cp auth/almsp-auth.service /etc/systemd/system/ && systemctl enable --now almsp-auth

# 3) nginx + sertifika
#    nginx/almsp_panel.conf.example dosyasındaki PANEL_ALAN_ADI ve SUNUCU_IP'yi doldurup nginx'e ekleyin,
#    certbot certonly --webroot -w /www/wwwroot/acme -d PANEL_ALAN_ADI
```

## Kalıcı veriler (`/opt/almsp-panel/config`, depoya girmez)
- `almsp_credentials.json`: ALMS bilgileri (yalnızca root okuyabilir)
- `panel_settings.json`: otomasyon ayarları ve güvenlik payı
- `courses_cache.json`: son başarılı ders listesi
- `logs/panel.log*`: ayrıntılı kayıtlar, `logs/shots/`: canlı ders ekran görüntüleri

## Güvenlik
- `.env`, `config/`, `.htpasswd`, sertifikalar ve tarayıcı profilleri `.gitignore` ile dışarıda tutulur.
- Loglara ALMS şifresi, giriş anahtarı ve Perculus link parametreleri yazılmaz.
- Panel API'si sadece giriş yapmış oturumla erişilebilir; 15 dakikada 8 hatalı denemede IP bekletilir.

## Not
Bu araç ders kayıtlarını ekran başında olmadan oynatır. Kullanmadan önce okulunuzun devam ve kullanım kurallarını göz önünde bulundurun.
