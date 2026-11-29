# Teklif Sorunları Planı — Not, World Eşiği ve Türkçe Para Girişi

Durum: **Faz 1 uygulandı** (28.11.2026) · **Faz 2 uygulandı** (29.11.2026) · **Faz 3 uygulandı** (29.11.2026)
Kapsam: `docs/todo.md` → "teklif sorunları" altındaki üç madde:

1. Teklif notunun detay ekranında görünmemesi (kolay iş; ilk faz).
2. World "125.000 TL ve üzeri çay makinesi hediyesi" kampanyasının yanlış uygulanması.
3. `4.914,98` gibi Türkçe para girişinin teklif formunda reddedilmesi.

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
Vakıfbank, Albaraka ve Anadolu Bank Worldcard'ları hariç tutuluyor. Liste bu bankaları içeriyordu;
**28 Kasım 2026'da yalnız Yapı Kredi'ye indirildi (kullanıcı).**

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
- `payment_conditions` banka listesi kampanya metniyle uyumlu olmalı. Liste Albaraka,
  Anadolubank, Vakıfbank ve Yapı Kredi'yi içeriyordu; metin yalnız Yapı Kredi Bireysel
  Worldcard'ları kapsıyor. **28.11.2026 itibarıyla yalnız Yapı Kredi'ye indirildi**
  (kullanıcı güncellemesi); 29.11.2026 doğrulamasında güncel sürümde tek banka Yapı Kredi.
  Bu bir veri düzeltmesidir, kod değişikliği değil.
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

### 2.9 Uygulama notu (29 Kasım 2026)

- `eligible_gift_campaigns(..., payable_total=...)` eklendi; verilmezse eski normal
  toplam davranışı korunur.
- `_prepare_items`: indirim çözümü → hediye olmadan `_totals(...).selected_total` →
  `_prepared_gifts(..., payable_total=...)`. Hediye satırları toplama girmeden önce
  hesaplanır.
- Eşik kapsayıcı `>=` kalır; tam 125.000,00 TL hediye kazanır.
- World verisi doğrulandı: güncel sürümde `min_basket_total = 125000.00`, ödeme koşulu
  yalnız Yapı Kredi.
- Testler: domain + hediye/application **20 passed** (payable total, Oliz, bayi indirimi,
  manuel toplam, kapsayıcı eşik, sepet önizlemesi); tam paket **452 passed, 9 skipped**;
  `ruff check` temiz.

## 3. Faz 3 — Türkçe para girişi

### 3.1 Sorun ve kök neden

- Teklif formunda nakit/kart birim fiyatına veya manuel toplama `4.914,98` yazılınca
  kayıt **"Fiyat değeri geçersiz."** hatası veriyor. Türkçe para biçiminde `.` binlik,
  `,` kuruş ayracıdır.
- Sunucu: `src/bayios/web/pages/offers.py` → eski `_decimal_value` yalnız `,` → `.`
  değiştiriyordu; `4.914,98` → `4.914.98` → `InvalidOperation`.
- İstemci: `offers/form.html` → `parseMoney` ve `applyManualTotals` içindeki kopya
  `parse` aynı basit değişimi yapıyor; `Number("4.914.98")` → `NaN`. Satır toplamı,
  sepet toplamı, manuel dağıtım ve POS değeri kayıttan önce bozuluyor.
- Ürün ve kampanya formları ile Excel/JSON içe aktarma Türkçe biçimi zaten destekliyor
  (`application/tabular.parse_decimal`, `application/imports._normalize_decimal`);
  teklif formu ve komisyon yüzdesi geride kalmış. Davranış formdan forma değişiyor.
- PRD para kuralları `Decimal` ve yuvarlamayı tanımlıyordu ama **giriş biçimini**
  tanımlamıyordu. Bu planla PRD (`FR-OFFER-27` + §4.7) ve UI §5.2 güncellendi.

### 3.2 Kural

Kabul edilen biçimler (yalnız teklif formu para alanları):

- `4.914,98` → `4914.98` (Türkçe: binlik `.`, kuruş `,`)
- `4.914` → `4914` (binlik)
- `4914,98` → `4914.98`
- `4914` → `4914` (düz tam sayı)

Reddedilenler:

- `4 914,98` (boşluklu binlik)
- `4914.98` (nokta ondalık; Türk parasında kullanılmaz)
- `4.914,98 TL`, `₺4.914,98` (para birimi eki)
- `4.91` (eksik binlik grubu), `4.914.98` / `4,91,4` (bozuk/çoklu ayraç)
- `4.914,980` (2'den fazla ondalık)
- `abc`, yalnız ayraç, negatif tutar
- Boş alan = `None` (opsiyonel alanlar)

Kurallar:

- Giriş `Decimal`e çevrilir; `float` kullanılmaz.
- Para alanları 2 ondalık; hesaplarda `ROUND_HALF_UP`.
- Para alanları `type=text` + `inputmode=decimal`; `type=number` para alanlarında kullanılmaz.
- İstemci JS yalnız canlı önizleme içindir; kayıt sunucudaki `Decimal` parser ile doğrulanır.
- Dosya içe aktarma ayrı kalır: `38.099 TL` ve nokta ondalıklı biçim orada geçerli olmaya devam eder.

### 3.3 Tasarım

**Teklif formu parser'ı** — `src/bayios/application/money_input.py` (yeni):

- `parse_money_input(value: str | None, *, label: str = "Tutar") -> Decimal | None`
- Katı biçim: `^(\d{1,3}(?:\.\d{3})*|\d+)(?:,(\d{1,2}))?$`. Boşluk, `TL/TRY/₺`,
  nokta ondalık ve 2'den fazla ondalık reddedilir; hata `ValueError` (Türkçe mesaj).
- `format_money_input(value: Decimal | None) -> str`: `4.914,98` (None → `""`).
- `offers` para alanları `_money_value` ile parse edilir; yüzdeler `_percent_value`
  olarak ayrıldı. `_render_form` ve `_detail_initial_items` kayıtlı değerleri
  `format_money_input` ile Türkçe biçimde forma basar. Aksi halde düzenleme `4914.98`
  gönderip reddedilirdi.
- `application/tabular.parse_decimal` ve `imports._normalize_decimal` **değişmez**;
  dosya içe aktarma `38.099 TL` ve nokta ondalığını kabul etmeye devam eder.

**Teklif sunucusu** — `src/bayios/web/pages/offers.py`:

- `unit_price_cash`, `unit_price_card`, `cash_total_override`, `card_total_override`
  `_money_value` (katı parser) ile okunur.
- Bayi indirimi yüzdeleri `type=number` gelir; `_percent_value` (nokta ondalık kabul)
  ile okunmaya devam eder. Para parser'ı yüzde alanlarına uygulanmaz.
- Hata mesajı mevcut Türkçe `Fiyat değeri geçersiz.` olarak kalır; geçersiz girişte form
  kullanıcının yazdığı ham değerle yeniden render edilir.

**Teklif istemcisi** — `src/bayios/web/templates/offers/form.html`:

- `parseMoney` katı Türkçe biçim içindir; `4.914,98`, `4.914`, `4914,98`.
  `applyManualTotals` içindeki kopya `parse` kaldırılır.
- `parseNumber` yalnız sunucudan gelen canonical önizleme değerleri (`regular_price`,
  `oliz_price`, `preview.price`) ve yüzde alanları için ayrı tutulur; ikisi karıştırılmaz.
- `formatMoney` `tr-TR` kalır; para inputları `type=text` + `inputmode=decimal` olur.
- Placeholder'lar `örn: 4.914,98` biçimine güncellenir (en az bir para alanında).
- POS hedef/sabit indirim alanları `parseMoney`; POS yüzde alanı `parseNumber` kullanır.

**PRD/UI**:

- `docs/prd.md` §4.7 para kurallarına giriş biçimi eklendi.
- `docs/prd.md` `FR-OFFER-27` eklendi.
- `docs/ui.md` §5.2: para alanları `type=text` + `inputmode=decimal`, Türkçe biçim
  kabul edilir.

### 3.4 Testler

**Parser** — `tests/application/test_money_input.py`:

- Kabul: `4.914,98`, `4.914`, `4914,98`, `4914`, `1.234.567,89` → beklenen `Decimal`.
- Ret: `4 914,98`, `4914.98`, `4.914,98 TL`, `₺4.914,98`, `4.91`, `4.914.98`,
  `4.914,980`, `abc`, yalnız ayraç → `ValueError`.
- Boş/None → `None`.
- `format_money_input(Decimal("4914.98")) == "4.914,98"`; `None` → `""`.
- Dönüş tipi `Decimal` (float değil).

**Web** — `tests/web/test_offer_pages.py`:

- `unit_price_cash="4.914,98"` + `unit_price_card="4.914,98"` → 303; detayda
  `4.914,98 TL`; satır `unit_price_cash == Decimal("4914.98")`.
- `cash_total_override="4.914,98"` → 303; manuel toplam `Decimal("4914.98")`.
- Geçersiz `unit_price_cash="4914.98"` ve `"4 914,98"` → 400;
  `Fiyat değeri geçersiz.`.
- `4.914` → `4914.00` (binlik).
- Düzenleme formu kayıtlı değeri `4.914,98` olarak basar ( `4914.98` değil).
- Bayi indirimi `10.5` (`type=number`) hâlâ kabul edilir.

**Regresyon**:

- `tests/application/test_tabular.py` ve `tests/application/imports/*` yeşil
  (`38.099 TL` ve nokta ondalık içe aktarmada korunur).
- `tests/web/test_products_and_imports.py` ve `tests/web/test_campaigns.py` yeşil.

**JS/headless** (committed test değil, smoke):

- 390px ve masaüstünde forma `4.914,98` yaz; satır toplamı, sepet toplamı, manuel
  dağıtım ve POS değeri doğru; kaydet → detay/A4 `4.914,98 TL`.
- `4914.98` yazıldığında canlı önizleme değer üretmez; kayıt `Fiyat değeri geçersiz.`
  ile reddedilir, ham değer formda korunur.

### 3.5 Kabul kriterleri

- Teklif formunda nakit/kart birim fiyatına ve manuel toplama `4.914,98` yazılabilir;
  kayıt başarılı olur.
- Kaydedilen değer `Decimal("4914.98")`; detay/A4 `4.914,98 TL` gösterir.
- Yalnız `4.914,98`, `4.914`, `4914,98` ve `4914` kabul edilir.
- `4 914,98`, `4914.98`, `4.914,98 TL`, `₺4.914,98` ve 2'den fazla ondalık reddedilir.
- Düzenleme formu kayıtlı para değerlerini `4.914,98` biçiminde gösterir.
- Geçersiz giriş Türkçe alan hatası verir; geçerli girişte `float` yok.
- Bayi indirimi yüzdeleri (`type=number`, nokta ondalık) etkilenmez.
- Ürün/kampanya/import formları regresyona uğramaz.
- Mobilde (390px) para alanları ve toplamlar taşmaz (`docs/ui.md` §4/§5.2).

### 3.6 Faz sonrası smoke testi

- `uv run ruff check src tests`
- `uv run pytest tests/application/test_money_input.py tests/web/test_offer_pages.py -q`
- tam `uv run pytest -q`
- Headless/manual: §3.4'teki 390px + masaüstü senaryoları; A4; geçersiz giriş.

### 3.7 Uygulama notu (29 Kasım 2026)

- `application/money_input.py`: katı `parse_money_input` + `format_money_input`.
- `offers.py`: `_money_value` (birim fiyat/manuel toplam) ve `_percent_value` ayrımı;
  düzenleme formu değerleri `format_money_input` ile Türkçe basılıyor.
- `offers/form.html`: `parseMoney` (katı kullanıcı girişi), `parseNumber` (sunucu
  canonical önizleme + yüzde) ve `formatMoneyInput`; manuel dağıtım/yeniden hesaplama
  inputlara Türkçe yazıyor.
- PRD `FR-OFFER-27` + §4.7, UI §5.2 güncellendi.
- Testler: parser **22 passed**, teklif web **26 passed**; tam paket **446 passed,
  9 skipped**; `ruff check` temiz.
- Headless 390px: `4.914,98` → canlı toplam `4.914,98 TL`; `4914.98` ve `4 914,98`
  JS'te `null`; manuel toplam `5.000,00` satıra dağıtılıyor; yatay taşma yok.

## 4. Uygulama sırası

1. Faz 1: `offers/detail.html` not paneli + CSS + web testi; §1.6 smoke testi — **uygulandı**.
2. Faz 2 domain: `payable_total` parametresi + domain testleri (eşik kapsayıcı kalır) — **uygulandı**.
3. Faz 2 application: `_prepare_items` sırası, `_prepared_gifts` + application testleri — **uygulandı**.
4. Web/şablon kontrolü: detay, A4, sepet önizlemesi, karşılaştırma; §2.8 smoke karşılığı
   application/preview testleriyle doğrulandı — **uygulandı**.
5. Faz 3 parser: `application/money_input.py` (katı parse + `format_money_input`),
   `offers.py` `_money_value`/`_percent_value` ayrımı, form değeri formatlama + parser
   testleri — **uygulandı**.
6. Faz 3 istemci: `offers/form.html` `parseMoney`/`parseNumber` ayrımı, input/placeholder
   düzeni; `offers.py` hata eşlemesi + web testleri; §3.6 smoke testi — **uygulandı**.
7. `uv run ruff check src tests` + hedefli testler + tam `uv run pytest` — **geçti**.

## 5. Riskler ve açık kararlar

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
- **Banka koşulu verisi:** World metni bazı bankaları hariç tutuyor; liste 28.11.2026'da
  yalnız Yapı Kredi'ye indirildi, 29.11.2026'da doğrulandı. Regresyon olursa kod değil
  kampanya verisi düzeltilir.
- **Hediye satırı fiyatı:** `gift_price` boşsa normal − Oliz (örnek 800 TL) kuralı
  PRD ile uyumludur; bu plan kapsamında değiştirilmez.
- **Katı biçim:** Türkçe bağlamda `,` ondalık, `.` binliktir. `4.914,98`, `4.914`,
  `4914,98`, `4914` kabul; `4 914,98`, `4914.98`, `TL/₺`, `4.91`, `4.914,980` ret.
  Bu kural PRD/UI'ye yazıldı.
- **Ondalık fazlası:** 2'den fazla ondalık (`4.914,989`) yuvarlanmaz, reddedilir; kullanıcı
  kuruş hassasiyetinde girmelidir.
- **Düzenleme görünümü:** Kayıtlı para değerleri formda `format_money_input` ile
  `4.914,98` biçiminde basılır; aksi halde düzenleme `4914.98` gönderip reddedilirdi.
- **Yüzde alanları:** `type=number` kalır; nokta ondalık (`10.5`) kabul edilir, Türkçe
  virgüllü yüzde bu fazın kapsamı dışındadır.
- **Form vs içe aktarma:** Katı parser yalnız teklif formu içindir; `tabular.parse_decimal`
  ve `imports._normalize_decimal` değişmez. `38.099 TL` ve nokta ondalık dosya
  aktarımında geçerli kalır; iki davranış bilinçli olarak ayrıdır.
- **JS ayrımı:** `parseMoney` katı kullanıcı girişi, `parseNumber` sunucudan gelen
  canonical önizleme/yüzde değerleri içindir. İkisinin karışması canlı toplamları bozar;
  headless smoke ile doğrulanır.

## 6. Genel kabul kriterleri

- Teklif detayında not görünür; not yoksa bölüm yoktur.
- World hediyesi, ödenen nihai tutar 125.000,00 TL'nin altındaysa hiçbir ekranda
  (form önizleme, detay, A4) görünmez.
- Ödenen tutar 125.000,00 ve üzerindeyse ve ödeme koşulu sağlanıyorsa hediye görünür.
- Teklif para alanları `4.914,98`, `4.914`, `4914,98` ve `4914` biçimlerini kabul
  eder; kayıt başarılı olur ve detay/A4 `4.914,98 TL` gösterir.
- `4 914,98`, `4914.98`, `TL/₺` sonekli ve 2'den fazla ondalıklı giriş Türkçe alan
  hatasıyla reddedilir; geçerli girişte `float` yoktur.
- Düzenleme formu kayıtlı para değerlerini Türkçe biçimde gösterir.
- `ruff check` temiz; hedefli testler ve tam `uv run pytest` yeşil.
