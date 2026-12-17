# Kaynak bildirimi

Bu modül, **GSB Pulse** projesinden (https://github.com/UruxUs/gsb-pulse) esinlenilerek Cyan Ders Yardımcısı için
yeniden yazılmıştır. Portal protokolü bilgisi (giriş akışı, sayfa etiketleri, "maksimum cihaz" formu, oturum sonlandırma)
o projenin açık kaynak kodundan öğrenilmiştir. Kod `aiohttp` ve Python standart kütüphanesiyle baştan yazılmıştır;
özgün proje Windows/Android/Linux için ayrı bir uygulamadır ve bu modülde bulunmayan DNS yönetimi, Cloudflare WARP,
modem radarı ve Android sürümü gibi özellikler içerir. Ayrıntılı bilgi için özgün projeye bak.

Özgün proje MIT lisanslıdır; lisans metni aşağıdadır:

```
MIT License

Copyright (c) 2026 UruxUs

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Bu modülün kendi kodu, Cyan Ders Yardımcısı deposunun lisansıyla (MIT) dağıtılır.
