# MangaTranslate Studio 1.0

İlk çalışan webtoon çeviri MVP'si. FastAPI arka ucu, tek sayfalık web arayüzü, Tesseract OCR ve OpenAI çeviri API'si kullanır.

## Özellikler
- En fazla 10 PNG/JPG/WEBP görsel yükleme
- OCR ile metin bölgelerini bulma
- Metinleri Türkçeye çevirme
- OCR kutularını maskeleyip OpenCV inpainting ile temizleme
- Türkçe font ile yaklaşık aynı alana metin yerleştirme
- PNG ve ZIP indirme

## Render'da yayınlama
1. Bu klasörü GitHub deposuna yükle.
2. Render'da **New → Blueprint** seçip depoyu bağla.
3. `OPENAI_API_KEY` için kendi API anahtarını Render Environment bölümüne ekle.
4. Deploy tamamlanınca Render'ın verdiği HTTPS adresinden siteyi aç.

`OPENAI_API_KEY` asla HTML/JavaScript içine yazılmamalıdır.

## Yerel çalıştırma
Docker önerilir:
```bash
docker build -t mangatranslate .
docker run --rm -p 8000:8000 -e OPENAI_API_KEY="YOUR_KEY" mangatranslate
```
Sonra http://localhost:8000 adresini aç.

## Önemli MVP sınırları
- OCR dili varsayılan olarak İngilizce/Japonca/Korece/Basitleştirilmiş Çince'dir. İhtiyaca göre `OCR_LANG` değiştirilebilir.
- Tesseract, manga içindeki el yazısı, dikey metin, efekt yazısı veya süslü fontları her zaman doğru okuyamaz.
- Bu sürüm OCR kutularını temizler; karmaşık çizimlerin üstündeki yazılarda arka planı kusursuz geri oluşturamaz.
- Font eşleştirme gerçek font tanıma değildir; DejaVu Sans kullanır. Metin kutusu yaklaşık korunur, balon geometrisi henüz algılanmaz.
- Üretim ortamında kullanıcı oturumu, hız limiti, dosya saklama politikası, kötüye kullanım koruması ve maliyet limiti eklenmelidir.
- Yalnızca kullanım/çeviri hakkına sahip olduğunuz görselleri yükleyin.
