# Teklif Toplamları ve Düğün POS Değeri Planı

Durum: **Uygulandı** (28 Kasım 2026)
Kapsam: (1) teklif detayındaki toplamların düzeni (UI), (2) %'li kampanya (düğün) için POS'a girilecek değeri hesaplama.

Bu belge `docs/todo.md` "teklif sorunları" bölümünü somutlaştırır. Kaynak gerçeği koddur.

## 0. Kullanıcı kararları (28 Kasım 2026)

- **Teklif Satırları** toplamları tablonun ALTINDA ayrı bir şerit olarak gösterilir (Kâr/Komisyon Özeti'ndeki `.profit-total` gibi); sağdaki "Satır Toplamı" sütunu kaldırılır.
- **Kâr/Komisyon** alt toplamında komisyon hem ORAN (%) hem TUTAR (TL) olarak gösterilir.
- **POS değeri:** teklif formunda her satıra "Hedef Nihai Fiyat" alanı; sistem o satır için POS'a girilecek değeri gösterir.
- **POS indirim oranı:** sabit % olarak uygulanır; her satırda "POS Kampanya Oranı (%)" alanı, kampanyalı ürünlerde varsayılan %10 (düğün), elle değiştirilebilir (örn. sd 3341 → %15).
- **Kapsam:** önce yalnız %'li (düğün) kampanya; yüzdeli+sabit (hibrit) durum sonraya bırakılır.

## 1. Faz 1 — Teklif detayı toplam düzeni (UI)

Eşleşen kayıtlar: `docs/todo.md` madde 18; `docs/campaign-refactor-plan.md` İş 2.

### 1.1 Teklif Satırları tablosu (`offers/detail.html`)

Mevcut: "Teklif Satırları" tablosunda sağda "Satır Toplamı" sütunu var; alt toplam yok.

Hedef:

- Sağdaki "Satır Toplamı" sütununu KALDIR (her satırın `line_total_cash / line_total_card` sütunu).
- Tablonun ALTINA, "Kâr/Komisyon Özeti"ndeki `.profit-total` şeridiyle aynı stilde bir toplam şeridi ekle:
  - **Toplam Adet** (Σ `quantity`)
  - **Normal Toplam** (`offer.regular_total`)
  - **Oliz Toplam** (`offer.oliz_total`)
  - **Taban Toplam** (Σ `base_price_used × quantity`)
  - **Nakit Toplam** (`offer.cash_total`)
  - **Kart Toplam** (`offer.card_total`)

Dokunulacak yerler:

- `src/bayios/web/pages/offers.py` → `_offer_display_totals`: `base_total` (Σ `base_price_used×qty`) ve `total_quantity` (Σ `quantity`) ekle.
- `src/bayios/web/templates/offers/detail.html`: "Teklif Satırları" bölümünde sütun kaldır + alt şerit ekle.
- `src/bayios/web/static/css/app.css`: `.profit-total` sınıfını Teklif Satırları için de kullan (gerekirse ortak bir sınıf adı).

### 1.2 Kâr/Komisyon Özeti alt toplamı (`offers/detail.html`)

Mevcut: `.profit-total` yalnız Toplam Gelir, Toplam Maliyet, Toplam Kâr, Marj.

Hedef — alt toplama şunları EKLE:

- **Toplam Satış** (Σ satış fiyatı × adet; seçili nakit/kart'a göre)
- **Uygulanan Komisyon** — ORAN (%) ve TUTAR (TL) birlikte
- **Komisyon Sonrası** (Σ `net_after_commission`)
- **Toplam Kampanya Hakedişi** (Σ `campaign_share`)
- **Toplam Oliz Hakedişi** (Σ `oliz_share`)

Dokunulacak yerler:

- `src/bayios/application/offers/__init__.py` → `OfferProfitSummary` + `build_offer_profit_summary`:
  - `total_sale_price`, `total_net_after_commission`, `total_campaign_share`, `total_oliz_share`, `total_commission_amount`, `commission_percent` ekle.
  - `total_commission_amount = total_sale_price − total_net_after_commission`.
  - `commission_percent`: tüm satırlar aynı orandaysa o oran; karma grupta `None` → şablon "değişken" gösterir.
- `src/bayios/web/templates/offers/detail.html`: `.profit-total` satırlarını genişlet.

Not (karma grup): oranın sepet genelinde tek olması, ayrı todo maddesi 17 ("karma ürün grubu komisyonu") çözülene kadar geçerli; o madde ayrı işlenir.

### 1.3 Testler

- `tests/application/offers/test_offers_application.py` (veya yeni test): `build_offer_profit_summary` yeni alan değerleri (nakit/kart; kampanya/Oliz payı; komisyon tutarı/oranı).
- `tests/web/test_offer_pages.py`: detail sayfasında alt şerit etiketleri/değerleri; "Satır Toplamı" sütununun kalktığı.
- `ruff check` + hedefli testler + tam `uv run pytest`.

## 2. Faz 2 — %'li (düğün) kampanya için POS değeri (bkz. §6: sabit tutar + toplam POS)

Eşleşen kayıt: `docs/todo.md` madde 25-31 (basit %'li durum).

### 2.1 Amaç

Çalışan müşteriyle bir nihai fiyat anlaştığında (örn. 5.000 TL), POS'a girilecek "indirimsiz" değeri sistem hesaplasın ve göstersin. POS, kampanyanın % indirimini uygulayınca müşteri tam hedeflenen fiyatı öder.

### 2.2 Hedef davranış (UI)

- Teklif formunda (`offers/form.html`) kampanyalı her satıra iki alan:
  - **Hedef Nihai Fiyat** (TL, opsiyonel): müşteriyle anlaşılan fiyat.
  - **POS Kampanya Oranı (%)**: varsayılan %10 (düğün); elle değiştirilebilir (örn. sd 3341 → %15).
- Sistem o satır için **POS Değeri**'ni gösterir: `pos_değeri = hedef / (1 - oran/100)`.
- Değer 2 ondalığa `ROUND_HALF_UP` yuvarlanır (Money kuralı).
- POS değeri teklife kalıcı kaydedilmez (yalnızca yardımcı/hesaplayıcı) — gerekiyorsa ayrıca karar verilir.

### 2.3 İndirim oranı (ÇÖZÜLDÜ)

- Mekanik = sabit % (H2): POS girilen değere oranı uygular.
- Düğün nominal oranı %10; ancak bazı ürünlerde POS fiilen daha yüksek oran verir (örn. sd 3341 → %15).
- Bu yüzden oran kampanya verisinden otomatik değil, satır başına **elle düzeltilebilir** ve varsayılanı %10'dur.
- `POS değeri = hedef / (1 - oran/100)`. Örnek: hedef 5.000 @ %10 → 5.555,56; @ %15 → 5.882,35 (çalışanın elle girdiği 5.885 × 0,85 = 5.002,25 ile tutarlı; doğru değer 5.882,35'tir).

### 2.4 Dokunulacak yerler

- Domain: `src/bayios/domain/offers/` içine saf `pos_value_for_target(target, percent)` yardımcısı (Money kuralı, ROUND_HALF_UP).
- Form: `offers/form.html` + Alpine (`offerBuilder`) her satıra "Hedef Nihai Fiyat" ve "POS Kampanya Oranı (%)" alanları; değişince "POS Değeri" canlı hesaplanır. Varsayılan oran %10; ürün kampanyasızsa alan gizlenir.
- Gerekirse `web/pages/offers.py` preview endpoint'ine POS değeri (sunucu tarafı doğrulama).

### 2.5 Testler

- Saf ters hesap birim testleri (hedef → POS değeri; yuvarlama; %10 ve %15).
- Form davranışı için web testi (hedef girilince ve oran değişince gösterilen POS değeri; varsayılan %10).

## 3. Uygulama sırası

1. Faz 1.1 Teklif Satırları alt şeridi.
2. Faz 1.2 Kâr/Komisyon alt toplamı.
3. Faz 1.3 testler + `ruff check` + `pytest`.
4. Faz 2 uygulama (oran mantığı çözüldü: sabit %, varsayılan %10, satır başına düzenlenebilir).
5. Faz 2 testler + `ruff check` + `pytest`.

## 4. Kabul kriterleri

- Teklif detayında "Teklif Satırları" sağdaki satır toplamı sütunu yok; tablonun altında Toplam Adet/Normal/Oliz/Taban/Nakit/Kart şeridi var.
- Kâr/Komisyon altında Toplam Satış, Komisyon (oran+tutar), Komisyon Sonrası, Toplam Kampanya Hakedişi, Toplam Oliz Hakedişi görünür.
- %'li kampanyada hedef nihai fiyat girilince doğru POS değeri gösterilir (örn. 5.000 @ %15 → 5.882,35).
- Kampanyalı veya Olizli satırda POS alanları görünür; oran kampanyadan (varsayılan %10) veya sabit tutar Oliz/kampanyadan otomatik dolar, elle değiştirilebilir.

## 5. Uygulama notu (28 Kasım 2026)

- **Faz 1.1:** `offers/detail.html` "Teklif Satırları"ndaki "Satır Toplamı" sütunu kaldırıldı; tablo altına `.profit-total` şeridi eklendi (Toplam Adet, Normal, Oliz, Taban, Nakit, Kart). `_offer_display_totals` artık `base_total` ve `total_quantity` üretiyor.
- **Faz 1.2:** `.profit-total` alt toplamına Toplam Satış, Uygulanan Komisyon (oran + tutar), Komisyon Sonrası, Toplam Kampanya Hakedişi, Toplam Oliz Hakedişi eklendi. `OfferProfitSummary` ve `build_offer_profit_summary` yeni alanları üretiyor; Oliz toplamı `ns.has_oliz` ile koşullu.
- **Faz 2:** `domain/offers.pos_value_for_target` eklendi: `hedef * 100 / (100 - oran)`, `ROUND_HALF_UP`. Teklif formunda her kampanyalı satıra "Hedef Nihai Fiyat" + "POS Kampanya Oranı (%)" (varsayılan %10) alanları eklendi; "POS Değeri" Alpine (`posValue`) ile canlı hesaplanır. POS değeri kalıcı kaydedilmez.
- **Testler:** `tests/domain/offers/test_offers.py` (ters hesap + doğrulama), `tests/application/offers/test_offers_application.py` (özet toplamları), `tests/web/test_offer_pages.py` (form alanları + detay alt şeridi). `uv run ruff check src tests` ve `uv run pytest` temiz (415 passed, 9 skipped).

## 6. Ek — Sabit tutar ve toplam POS (28 Kasım 2026)

Faz 2 genişletmesi. §2.2/§2.3 içindeki yalnız-yüzde davranışını genelleştirir.

### 6.1 Satır başı alanlar

- **Hedef Nihai Fiyat (TL)**
- **POS Kampanya Oranı (%)** — varsayılan: kampanyanın yüzde değeri (düğün %10); elle değiştirilebilir (sd 3341 → %15).
- **POS Sabit İndirim (TL)** — otomatik: Oliz = normal − oliz; sabit kampanya = kampanya tutarı; yüzde kampanya = 0; elle değiştirilebilir.
- **POS Değeri (Birim)** = `(hedef + sabit) / (1 − oran/100)`
- **POS Toplamı** = POS birim × adet

Görünürlük: satırda kampanya veya Oliz varsa gösterilir; ikisi de yoksa gizlenir.

### 6.2 Toplam POS hesaplayıcısı

Sepet toplamlarının altında ayrı panel:

- **Toplam Hedef Fiyat (TL)**
- **Toplam POS Oranı (%)** (boş = 0)
- **Toplam POS Sabit İndirim (TL)** (boş = 0)
- **Toplam POS Değeri** = `(toplam hedef + toplam sabit) / (1 − oran/100)`

Örnek: 35.000 hedef + 2.000 sabit, oran boş → **37.000,00 TL** (POS 2.000 sabit indirim uygular).
Örnek: 35.000 hedef + 2.000 sabit @ %10 → **41.111,11 TL**.

### 6.3 Domain ve testler

- `pos_value_for_target(target, percent, fixed=0)` → `(target + fixed) * 100 / (100 − percent)`, `ROUND_HALF_UP`.
- Testler: hedef 35.000 + sabit 2.000 → 37.000; + %10 → 41.111,11; negatif sabit reddedilir. Form testi: "POS Sabit İndirim", "POS Toplamı", "Toplam POS Değeri".
