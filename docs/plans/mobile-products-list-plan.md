# Ürünler Mobil Kullanılabilirlik Planı

Durum: **Uygulandı** (29.11.2026)
Kapsam: Ürünler listesi mobil düzeni. Masaüstü (≥600 px) davranışı değişmez.

## 0. Sorun

- Hızlı filtreler (durum, kategori, son fiyat, stok, sayfa boyutu) telefonda filtre çubuğunu üç satıra çıkarıyor; arama alanı ve ürün kartları aşağı itiliyor.
- 375 px'te sayfa başlığı sarıyor: "Yeni Ürün" ve "⋯" başlığın alt satırına düşüyor (425 px'te tek satır). `app.css` içindeki `@media (max-width: 380px)` kuralı `.catalog-page-header` için `flex-wrap: wrap` veriyor.
- Ürün kartında kategori rozeti ve stok rozeti ayrı satırlarda; kart gereğinden yüksek.

## 1. Masaüstü ve tablet (≥600 px)

- Mevcut filtre satırı, sayfa boyutu seçicisi ve sıralama başlığı aynen korunur.
- Filtreler yalnız dar ekranda katlanır; davranış 600–1023 px'te değişmez.

## 2. Telefon (<600 px): filtreler üç noktalı menüde

- Filtre satırı varsayılan kapalıdır; yalnız arama kutusu + "Ara" görünür.
- Başlıktaki "⋯" (Diğer işlemler) menüsünün ilk maddesi **Filtreler** olur; tıklanınca filtre paneli açılır/kapanır ve menü kapanır.
- Filtre paneli aynı araç çubuğunda, aramanın altında açılır; "Temizle" panelin içindedir.
- Filtreler etkinken "⋯" düğmesinde küçük bir nokta görünür (HTMX sonrası `list-context.js` günceller).
- "Filtreler" maddesi ≥600 px'te gizlenir (oralarda filtre satırı zaten açıktır).

## 3. 375 px başlık düzeni

- `.catalog-page-header` her zaman tek satırdır: solda "Ürünler" + ürün sayısı, hemen sağında "Yeni Ürün" ve "⋯".
- ≤380 px kuralı yalnız diğer liste sayfalarını sarar; ürünler başlığı sarmaz.
- Başlık alanı gerekirse üç nokta ile kısalır; eylemler 40 px yüksekliğinde kalır.

## 4. Ürün kartı (<1024 px)

- Stok rozeti kategori rozetinin hemen yanına taşınır; ayrı "Fiziksel Stok" kart satırı kaldırılır.
- Kategorisi olmayan üründe "—" gizlenir, stok rozeti görünür kalır.
- Kart iç boşluğu 14→12 px, satır aralığı 10→8 px, eylem üstü boşluk 12→8 px; dokunma hedefleri 44 px'in altına inmez.
- Masaüstü tablosunda stok sütunu ve rozet aynen kalır.

## 5. Diğer listeler (29.11.2026)

Aynı desen altı listeye uygulandı; ürünlere özel kart/rozet düzenlemeleri diğerlerinde yoktur.

- **Ortak:** ≤380 px'te liste başlığı sarmaz; birincil eylem + ⋯ başlığın sağında kalır. <600 px'te `.catalog-toolbar .filter-row` kapalıdır; ⋯ menüsündeki **Filtreler** maddesi açar/kapatır ve menüyü kapatır. Filtre etkinken ⋯ üzerinde nokta, filtre panelinde "Temizle" görünür; başlık toplamı ve dışa aktarma/A5 bağlantıları `list-context.js` ile güncellenir.
- **Teklifler:** durum + tarih filtreleri; dışa aktarma bağlantıları.
- **Rezervasyonlar:** durum + tarih filtreleri; telefon başlığı **"Rezerveler"** (≥600 px "Rezervasyonlar"); A5/Excel/JSON bağlantıları.
- **Kampanyalar:** tip/durum + tarih girişleri ("Başlangıç"/"Bitiş" yer tutuculu, Flatpickr sarmalı); Excel/JSON/A5 bağlantıları, başlık toplamı.
- **Stok / Sayım:** kategori + stok durumu + açık rezervasyon; Excel/A5 bağlantıları.
- **Komisyonlar:** filtre çubuğu yok; yalnız başlık eylemleri düzeltildi.

Kabul: 320/360/375/390/425/599/600/768/1024/1366/1440/1920 px'de yatay kaydırma yok; her sekmede ⋯ menüsü ve filtre paneli çalışır; ≥600 px'te filtre satırı açıktır.

## 6. Kabul kontrolleri

- 375, 390, 425, 599, 768, 1440 px: yatay kaydırma yok (`scrollWidth === innerWidth`).
- 375/390/425: "Yeni Ürün" ve "⋯" başlığın sağında, tek satırda.
- <600: filtre satırı kapalı; "⋯ → Filtreler" açıp kapatır; filtre uygulanınca sonuçlar ve URL güncellenir, ⋯ noktası görünür.
- ≥600: filtre satırı görünür ve eski davranış korunur.
- Kartlarda stok rozeti kategori rozetinin yanında; ayrı stok satırı yok; kart yüksekliği belirgin biçimde azalır.
- `uv run pytest -q` ve `ruff check src tests` temiz.
