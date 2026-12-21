EL NINO | TORBALI AŞIM SAYACI — GITHUB PAGES KURULUMU
====================================================

1) GitHub'da yeni bir Public (Genel) depo oluştur (örn: el-nino-sayac).
2) Bu ZIP içindeki tüm dosyaları depoya yükle:
   - index.html
   - data.json
   - update.py
   - el-nino.jpg
   - og-image.jpg (WhatsApp / X paylaşım kartı)
   - .github/workflows/update.yml
3) Depo içinde Settings -> Pages bölümüne gir:
   - Source: Deploy from a branch
   - Branch: main / (root) seç ve Save de.
4) Settings -> Actions -> General -> Workflow permissions bölümünde
   "Read and write permissions" seçeneğini işaretle ve Save de.
5) Actions sekmesinden "EL NINO Aşım Sayacı Güncelle" iş akışını
   ilk kez elle çalıştır ("Run workflow"). Sonrasında her 30 dakikada bir
   otomatik çalışıp data.json dosyasını günceller.

Not: TJK zaman zaman otomatik istekleri (HTTP 429) geçici olarak
engelleyebilir. Bu durumda update.py mevcut data.json verisini bozmaz.
