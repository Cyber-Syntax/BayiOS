# Teklif Notu ve World Kampanya Eşiği Planı

Durum: **Faz 1 uygulandı** · Faz 2 plan (28 Kasım 2026)
Kapsam: `docs/todo.md` → "teklif sorunları" altındaki iki açık madde:

1. Teklif notunun detay ekranında görünmemesi (kolay iş; ilk faz).
2. World "125.000 TL ve üzeri çay makinesi hediyesi" kampanyasının yanlış uygulanması.

Kaynak gerçeği koddur; bu belge uygulama sırasını, davranış kurallarını ve kabul kriterlerini sabitler.

## 0. Sorunların kökü

### 0.1 Teklif notu

- Form not alanını kaydediyor: `offers/form.html` → `OfferInput.note` → `offers.note`.
- A4 çıktısı notu gösteriyor: `offers/print_detail.html`.
- Detay ekranı `offer.note` alanını hiç basmıyor: `offers/detail.html`.
- Veri zaten doğru yerde; değişiklik yalnız sunum katmanında. Bu yüzden ilk faz.

### 0.2 World kampanya eşiği

Kampanya: "World'e özel 125.000 TL ve üzeri alışverişlerde çay makinesi hediye".
Veride `min_basket_total = 125000.00`, `discount_type = info_only` ve bir `gift` ürün ilişkisi var.

Kök neden `src/bayios/domain/campaigns/resolution.py` içinde:

- `resolve_basket` ve `eligible_gift_campaigns` sepet tutarını
  `basket_total = Σ (regular_price × quantity)` olarak hesaplıyor.
  Yani **Oliz fiyatı ve bayi indirimi yok sayılıyor**; liste/normal fiyat esas alınıyor.
- Eşik kontrolü `basket_total < min_basket_total` ise reddediyor; yani eşik kapsayıcı
  (`>=`). Bu doğru ve korunacak: kampanya metni "125.000 TL ve üzeri" diyor, 125.000,00 TL
  de hediyeyi kazanır. Sorun karşılaştırma değil, karşılaştırılan tutar.
- Hediye satırı indirim çözümünden sonra ekleniyor; uygunluk tutarına hediye satırı
  dahil edilmemeli (hediye kendi eşiğini şişirmemeli).

Temsili örnek: normal 150.000 TL, Oliz 120.000 TL, bayi indirimi %10.
Müşterinin ödediği tutar 108.000 TL'dir; mevcut kod 150.000 TL'ye bakıp hediyeyi verir.
Doğru davranış: hediye yok.

İkinci kontrol (veri, kod değil): World kampanyasının `payment_conditions` banka listesi
kampanya metniyle uyumlu olmalı. Metin yalnız Yapı Kredi Bireysel Worldcard'ları kapsıyor;
Vakıfbank, Albaraka ve Anadolu Bank Worldcard'ları hariç tutuluyor. Koşul listesi bu
bankaları içeriyorsa hediye yanlış bankalarda çıkar; kampanya verisi düzeltilir.

## 1. Faz 1 — Teklif notu detayda (ilk iş)

### 1.1 Hedef

Teklif detayında not okunur biçimde görünsün; not boşsa bölüm hiç çıkmasın.
A4 davranışı değişmesin, yeni alan/migration gerekmesin.

### 1.2 Yerleşim

- `offers/detail.html`: üst istatistik şeridi (`.grid-stats`) ile "Finansal Özet"
  arasına koşullu bir panel:
  - Başlık: **Teklif Notu**
  - Gövde: `{{ offer.note }}`, satır sonları korunur.
- Not, müşteri/telefon meta satırına sıkıştırılmaz; uzun notlar panelde kalır.
- `src/bayios/web/static/css/app.css` içine küçük bir sınıf (örn. `.offer-note-text`)
  ve `white-space: pre-line` (veya `pre-wrap`) eklenir.
- Mobil kurallar (`docs/ui.md` §4): panel tek sütun ve mevcut panel iç boşluğuyla kalır; uzun not,
  URL veya bitişik metin satır kırar (`overflow-wrap: anywhere`), sayfa gövdesi yatay
  kaymaz. Not panelinde tablo/kart dönüşümü veya dokunma hedefi yoktur. 320/390/768px'de
  kontrol edilir.

### 1.3 Dokunulacak yerler

- `src/bayios/web/templates/offers/detail.html`
- `src/bayios/web/static/css/app.css`
- `tests/web/test_offer_pages.py`

### 1.4 Testler

- Notlu teklif oluştur → `GET /offers/{id}` yanıtı "Teklif Notu" başlığını ve not metnini içerir.
- Notsuz teklifte "Teklif Notu" bölümü yoktur.
- (Opsiyonel) Satır sonu içeren not HTML'de korunur.

### 1.5 Kabul kriteri

- Notlu teklifin detayında not görünür; not yoksa boş başlık/kutu yoktur; A4 aynı kalır.
- Mobilde (320/390/768px) not paneli yatay kaydırma üretmez; uzun metin satır kırar.

### 1.6 Faz sonrası smoke testi

- `uv run ruff check src tests`
- `uv run pytest tests/web/test_offer_pages.py -q` ve tam `uv run pytest -q`
- Manuel (`bash scripts/dev.sh`):
  - Notlu teklif oluştur → detayda not paneli görünür; notsuz teklifte panel yok.
  - 320 / 390 / 768px'de `/offers/{id}` yatay kaymaz; uzun not satır kırar.
  - `/offers/{id}/print` notu eskisi gibi gösterir; A4 düzeni bozulmaz.

### 1.7 Uygulama notu (28 Kasım 2026)

- `offers/detail.html`: not paneli üst istatistik şeridi ile Finansal Özet arasına eklendi;
  `offer.note` boşsa hiç render edilmiyor.
- `app.css`: `.offer-note-text` eklendi (`white-space: pre-line`, `overflow-wrap: anywhere`).
- `tests/web/test_offer_pages.py`: notlu teklifte panel + metin, notsuz teklifte panel yok
  testleri eklendi.
- Doğrulama: `tests/web/test_offer_pages.py` 19 passed; tam paket **417 passed, 9 skipped**;
  `ruff check src tests` temiz.
- Mobil smoke (390px, headless Chromium): `scrollWidth = 390`, yatay taşma yok; not paneli
  328px genişlikte, uzun URL satır kırıyor; `white-space: pre-line` ve
  `overflow-wrap: anywhere` uygulanıyor. A4 şablonu değişmedi.

## 2. Faz 2 — World kampanya eşiği

### 2.1 Kural (kullanıcı kararı, 28.11.2026)

**Uygunluk tutarı**, teklifin seçili ödeme tipinde müşterinin ödeyeceği nihai tutardır:

- Satır bazında şirket fiyatı → bayi indirimi → manuel birim fiyat (varsa) uygulanır.
  Şirket fiyatı: Oliz varsa Oliz, yoksa normal; kampanya fiyatı varsa o. Taban/maliyet
  kontrolleri fiyatı değiştirmez, yalnız uyarı üretir.
- `cash_total_override` / `card_total_override` girildiyse **o tutar** esastır
  (POS'a giren tutar odur).
- **Hediye satırları hariçtir**; hediye kendi eşiğine katkı yapmaz.
- Eşik **kapsayıcıdır** (`>=`): 125.000,00 TL kazanır; 124.999,99 TL kazanmaz.
- Ödeme koşulu (banka/kanal/taksit/kart ağı) ayrıca sağlanmalıdır; nakit teklifte
  kart koşullu kampanya zaten uygulanmaz.

Temsili örnekler (eşik 125.000 TL):

| Normal | Oliz | Bayi % | Ödenen | Hediye |
| --- | --- | --- | --- | --- |
| 150.000 | 120.000 | 10 | 108.000,00 | Yok |
| 150.000 | — | 0 | 150.000,00 | Var |
| 140.000 | — | 10 | 126.000,00 | Var |
| 125.000 | — | 0 | 125.000,00 | Var (eşik dahil) |
| 124.999,99 | — | 0 | 124.999,99 | Yok |
| 150.000 | — | 0 (manuel toplam 124.000) | 124.000,00 | Yok |

### 2.2 Tasarım

**Domain** — `src/bayios/domain/campaigns/resolution.py`:

- `eligible_gift_campaigns(..., payable_total: Decimal | None = None)` eklensin.
  - `payable_total` verilmezse eski davranış korunur (`Σ regular_total`); tek satır
    önizlemeleri ve mevcut çağrılar bozulmaz.
  - Verilirse eşik bu tutarla karşılaştırılır.
- `_campaign_reaches_basket` eşik kontrolü **değişmez**: `basket_total < min_basket_total`
  ise reddeder, yani `>=` kapsayıcıdır. Kampanya metni "ve üzeri" dediği için bu doğrudur;
  yalnız hediye için karşılaştırılan tutar `payable_total` olur.
- `resolve_basket` imzası değişmez; indirim kampanyalarının eşiği bu fazda mevcut
  (normal toplam) davranışında kalır (gerekçe §4).

**Application** — `src/bayios/application/offers/__init__.py`:

- `_prepare_items` içinde sıra:
  1. Satırlar ve indirim çözümü → hediye **olmadan** `prepared`.
  2. `payable_total = _totals(prepared, data, Decimal(0)).selected_total`
     (komisyon nakit/kart toplamını etkilemez; manuel toplam burada devreye girer).
  3. `_prepared_gifts(..., payable_total=payable_total)`.
  4. Hediye satırlarını `prepared` listesine ekle.
- `_prepared_gifts` yeni parametreyi `eligible_gift_campaigns`'a geçirir.
- Böylece teklif oluşturma, düzenleme, sepet önizlemesi (`preview_offer_basket`) ve
  taksit karşılaştırması (`preview_offer_comparison`) aynı kuralı kullanır.

**Değişmeyenler:**

- `offers` tablosu/şeması değişmez; migration yok.
- Hediye satırı fiyatı (`gift_price` boşsa normal − Oliz) korunur; bu satır teklif
  toplamlarına girer ama uygunluk hesabına girmez.
- Hediye satırı snapshot'ı, oliz hakedişi ve rezervasyon/stok akışı aynı kalır.

### 2.3 World kampanya verisi kontrolü

- `min_basket_total = 125000.00` kalmalı.
- `payment_conditions` banka listesi kampanya metniyle uyumlu olmalı. Mevcut kayıtta
  liste Albaraka, Anadolubank, Vakıfbank ve Yapı Kredi'yi içeriyor; metin yalnız Yapı Kredi
  Bireysel Worldcard'ları kapsıyor, diğer üçünü açıkça hariç tutuyor. Kampanya formundan
  banka seçimi düzeltilmeli (yalnız Yapı Kredi); bu kod değil veri düzeltmesidir.
- Hediye ürün ilişkisi (`gift`) ve `gift_price` boşluğu korunur.

### 2.4 Testler

**Domain** — `tests/domain/campaigns/test_campaign_resolution.py`:

- `eligible_gift_campaigns` `payable_total` eşiğin altında yok / eşit veya üstünde var.
- Eşik tam 125.000,00 iken var (kapsayıcı); 124.999,99 iken yok.
- `payable_total` verilmezse eski normal-toplam davranışı korunur.
- `resolve_basket` eşiğinin kapsayıcı davranışı korunur.

**Application** — `tests/application/offers/test_offer_gifts.py`:

- Normal toplam eşiğin üstünde ama bayi indirimi sonrası ödenen tutar altında → hediye yok.
- Bayi indirimi %0 ve ödenen tutar eşiğe eşit/üstünde → hediye var.
- `cash_total_override` eşiğin altında → hediye yok; eşit/üstünde → hediye var.
- Tam eşik (125.000,00) → hediye var; bir kuruş altı (124.999,99) → hediye yok.
- Mevcut hediye testleri (150.000 normal, %0, eşik 100.000) yeşil kalır.

**Web** — `tests/web/test_offer_pages.py`:

- Faz 1 not testi.
- (Opsiyonel) Sepet önizlemesinde eşik altı sepette hediye satırı/"Hediye" etiketi yok.

### 2.5 Kabul kriterleri

- Ödenen tutar 125.000,00 TL'nin altındaysa (ör. 124.999,99) hediye satırı eklenmez;
  "Hediye var" gösterilmez.
- Ödenen tutar 125.000,00 ve üstündeyse ve World banka/ödeme koşulu sağlanıyorsa hediye eklenir.
- Manuel toplam eşiğin altındaysa hediye yoktur.
- Nakit teklifte kart koşullu World kampanyası uygulanmaz.
- Detay, A4, sepet önizlemesi, karşılaştırma ve kayıt aynı sonucu verir.
- Mobilde (390px) hediye satırı ve kampanya adı yatay taşma üretmez (`docs/ui.md` §5.4).

### 2.6 Mevcut kayıtlar

- Teklifler snapshot'tır; geçmiş teklifler geriye dönük değiştirilmez.
- Yanlış hediye satırı olan **taslak** teklif düzenlenip kaydedilirse yeni kurala göre
  yeniden hesaplanır (satırlar silinip yeniden üretilir).
- Sunulmuş/kabul edilmiş teklifler tarihsel kayıttır; otomatik düzeltilmez.

### 2.7 Opsiyonel iyileştirme (bu fazda yok)

Sepet önizlemesinde eşiği kaçıran hediye kampanyası için
"Eşik: 125.000,00 TL · Uygun tutar: 124.950,00 TL" gibi bir açıklama gösterilebilir.
Bunun için domain'in reddedilen kampanyaları raporlaması gerekir; ayrı iş olarak ele alınır.

### 2.8 Faz sonrası smoke testi

- `uv run ruff check src tests`
- `uv run pytest tests/domain/campaigns/test_campaign_resolution.py tests/application/offers/test_offer_gifts.py tests/web/test_offer_pages.py -q`
  ve tam `uv run pytest -q`
- Manuel (`bash scripts/dev.sh`, temsili World kampanyası):
  - Kart teklifi + World bankası + ödenen 124.999,99 TL → form sepet önizlemesi, detay ve
    A4'te hediye satırı yok; "Hediye var" görünmez.
  - Ödenen 125.000,00 TL → hediye var (kapsayıcı eşik).
  - Ödenen 125.000,01 TL → hediye var.
  - Manuel toplam 124.000 TL → hediye yok; 125.000 TL → hediye var.
  - Nakit teklif → hediye yok (kart koşullu kampanya).
  - World dışı banka (veri düzeltmesi sonrası) → hediye yok; Yapı Kredi → hediye var.
  - Detay, A4 ve sepet önizlemesi aynı sonucu verir.
  - 390px mobilde hediye satırı ve kampanya adı taşmaz (`docs/ui.md` §5.4).

## 3. Uygulama sırası

1. Faz 1: `offers/detail.html` not paneli + CSS + web testi; §1.6 smoke testi — **uygulandı**.
2. Faz 2 domain: `payable_total` parametresi + domain testleri (eşik kapsayıcı kalır).
3. Faz 2 application: `_prepare_items` sırası, `_prepared_gifts` + application testleri.
4. Web/şablon kontrolü: detay, A4, sepet önizlemesi, karşılaştırma; ardından §2.8 smoke testi.
5. `uv run ruff check src tests` + hedefli testler + tam `uv run pytest`.

## 4. Riskler ve açık kararlar

- **Eşik kapsayıcı (`>=`):** Kampanya metni "125.000 TL ve üzeri" diyor; 125.000,00 TL
  hediye kazanır, 124.999,99 TL kazanmaz. Todo'daki "125.000,1" ifadesi bu kararla
  düzeltildi; mevcut `>=` davranışı korunur.
- **İndirim kampanyası + eşik:** Fiyat indirimi kendi tutarını etkilediği için döngü
  oluşur; bu fazda kapsam dışı. Mevcut veride eşiği kullanan tek kampanya World
  (gift/info_only). Yeni bir indirim kampanyası eşik alırsa ayrı karar gerekir.
- **"Oliz Toplam" etiketi:** Saklanan `oliz_total` yalnız Oliz fiyatı olan satırları
  toplar; kullanıcının "oliz sepet" tanımı normal fiyatlı satırları da kapsar.
  Bayi indirimi zaten satır bazında bu kurala uyar (Oliz varsa Oliz, yoksa normal).
  Detayda ayrı bir "İndirim Tabanı" satırı istenirse küçük bir UI işidir; saklanan
  `oliz_total` tarihsel nedenle değiştirilmez.
- **Banka koşulu verisi:** World metni bazı bankaları hariç tutuyor; koşul listesi
  metinle uyuşmuyorsa kod değil kampanya verisi düzeltilir.
- **Hediye satırı fiyatı:** `gift_price` boşsa normal − Oliz (örnek 800 TL) kuralı
  PRD ile uyumludur; bu plan kapsamında değiştirilmez.

## 5. Genel kabul kriterleri

- Teklif detayında not görünür; not yoksa bölüm yoktur.
- World hediyesi, ödenen nihai tutar 125.000,00 TL'nin altındaysa hiçbir ekranda
  (form önizleme, detay, A4) görünmez.
- Ödenen tutar 125.000,00 ve üzerindeyse ve ödeme koşulu sağlanıyorsa hediye görünür.
- `ruff check` temiz; hedefli testler ve tam `uv run pytest` yeşil.
