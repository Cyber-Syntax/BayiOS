# Ayarlar > Yedekleme Sekmesi ve Tüm Modüller JSON Dışa Aktarma Planı

Durum: **Planlandı (2026-11-29)** · Kapsam: Ayarlar'a yedekleme sekmesi, tüm modüller için JSON dışa aktarma, tek tıkla Excel paketi, 10.000 satır sınırının kaldırılması.

İlgili belgeler: [backup-plan.md](./backup-plan.md) (operasyonel analiz), [prd.md](../prd.md), [plan.md](../plan.md), [ui.md](../ui.md), [DATA_IMPORT.md](../DATA_IMPORT.md), [OPERATIONS.md](../OPERATIONS.md).

---

## 1. Amaç

Ayarlar altında **Yedekleme** sekmesi açmak ve kullanıcının iki ayrı paket indirebilmesini sağlamak:

1. **JSON paketi** — tüm modüllerin verisini makine tarafından okunabilir, sürüm izlenebilir JSON olarak indirir. Günlük kullanımda tercih edilen paket budur.
2. **Excel paketi** — aynı kapsamı mevcut Excel şemalarıyla indirir. Yalnızca çalışanın Excel ihtiyacı doğduğunda kullanılır.

Ayrıca dışa aktarıcılardaki **10.000 satırlık sessiz kırpılmayı** kaldırmak (Cubic bulgusu) ve yedek paketlerine **manifest** eklemek.

### 1.1 Kapsam dışı (v1)

- Tüm modülleri tek işlemde **içe aktarma** (restore sihirbazı). Her modül kendi ekranından içe aktarılmaya devam eder; toplu içe aktarma alpha sonrası ayrı faz.
- Uygulama içinden **veritabanı dump'ı indirme veya geri yükleme**.
- Yedek geçmişi tablosu / son yedek durumu takibi.
- Fiyat geçmişi, stok hareketleri, import batch'leri, rezervasyon olayları gibi **append-only geçmiş tablolarının** dışa aktarımı (v1 yedek kapsamı cari durumdur, tüm denetim geçmişi değildir).

---

## 2. Kararlar

| No | Karar | Gerekçe |
| --- | --- | --- |
| D1 | Tüm modüller için JSON dışa aktarma yazılacak; ürünler de dahil | Kullanıcı JSON'u ana yedek formatı olarak kullanacak |
| D2 | Ürün JSON'u mevcut `catalog.json` şemasıyla (schema_version 1.0) uyumlu olacak, ek alanlarla genişletilecek | Import zaten var; dışa aktarma kolay; round-trip anlamlı olsun |
| D3 | İki buton: **JSON indir** ve **Excel indir**. Birleşik "tümü" ZIP'i yok | ZIP boyutu ve indirme süresi; JSON küçük, Excel büyük |
| D4 | Excel paketi ayrı, JSON paketi ayrı ZIP olarak üretilecek | Kullanıcı genelde JSON indirecek; Excel isteğe bağlı |
| D5 | v1'de toplu içe aktarma yok; alpha sonrası değerlendirilecek | Restore/merge kuralları ve test matrisi büyük |
| D6 | DB bölümü yalnızca bilgilendirme; dump/restore UI'da yok | Canlı DB'yi ezme riski, auth yok, imajda `pg_dump` yok |
| D7 | Yedek geçmişi tablosu v1'de yok | Manifest yeterli; operasyonel yedek zaten PowerShell scriptinde |
| D8 | 10.000 satır sınırı kaldırılacak; dışa aktarıcılar sayfalayarak tamamını çekecek | Cubic bulgusu; sessiz eksik yedek kabul edilemez |
| D9 | Sayfa boyutu 1.000; toplam limit yok | 3.400 ürün için hızlı; gelecekteki büyüme için güvenli |
| D10 | inner dosya adları da zaman damgalı olacak | FR-EXP-01 ile tutarlılık |

---

## 3. Mevcut durum

### 3.1 Ayarlar

Üç sekme var: Bankalar, Kategoriler, Rezervasyon. Sekme markup'ı üç şablonda kopyalanmış durumda:

- [banks.html](../../src/bayios/web/templates/settings/banks.html)
- [categories.html](../../src/bayios/web/templates/settings/categories.html)
- [reservation.html](../../src/bayios/web/templates/settings/reservation.html)

Rotalar: [settings.py](../../src/bayios/web/pages/settings.py). `/settings` şu an `/settings/banks`'a yönlendiriyor.

### 3.2 Dışa aktarma envanteri

| Modül | Excel bugün | JSON bugün | JSON kaynağı |
| --- | --- | --- | --- |
| Ürünler | ✅ `export_products_xlsx` | ❌ | — (yalnızca `catalog.json` **import**) |
| Stok | ✅ `export_stock_xlsx` | ❌ | — |
| Kampanyalar | ✅ `export_campaigns_xlsx` | ✅ `export_campaigns_json` | [json_io.py](../../src/bayios/application/campaigns/json_io.py) |
| Teklifler | ✅ `export_offers_xlsx` | ✅ `export_offers_json` | [json_io.py](../../src/bayios/application/offers/json_io.py) |
| Rezervasyonlar | ✅ `export_reservations_xlsx` | ✅ `export_reservations_json` | [json_io.py](../../src/bayios/application/reservations/json_io.py) |
| Komisyon oranları | ✅ | ❌ | — |
| Taksit limitleri | ✅ | ❌ | — |
| Bankalar | ✅ | ❌ | — |
| Kategoriler | ✅ | ❌ | — |
| Rezervasyon ayarları | ❌ | ❌ | — |

Dosya adı kuralı: `bayios-<modül>-<GGAAYYYY>-<SSDDSS>.<uzantı>` ([downloads.py](../../src/bayios/web/downloads.py), PRD FR-EXP-01).

### 3.3 10.000 sınırı

Aşağıdaki dışa aktarıcılar tek sorguda `limit=10_000` kullanıyor; fazlası **sessizce** düşüyor:

- `_product_export_rows` ([products/__init__.py:632](../../src/bayios/application/products/__init__.py#L632)) — CSV ve XLSX aynı fonksiyonu kullanıyor.
- `export_stock_xlsx` ([inventory/io.py](../../src/bayios/application/inventory/io.py)) — `get_stock_overview(limit=10_000)`.
- `export_campaigns_json` ([campaigns/json_io.py](../../src/bayios/application/campaigns/json_io.py)) — `campaigns.list(limit=10_000)`.
- `export_offers_xlsx` / `export_offers_json` — `offers.list(limit=10_000)`.
- `export_reservations_xlsx` / `export_reservations_json` — `list_reservations(limit=10_000)`.
- `export_commission_rates_xlsx` / `export_commission_limits_xlsx` — `list_periods()` varsayılanı **24 dönem**; 2 yıldan eski dönemler düşer.

Cubic yorumu **geçerlidir**. Kök neden tek sayfalık sorgu; çözüm sayfalama. Aynı kök neden diğer dışa aktarıcılarda da olduğu için düzeltme yalnız ürünlerle sınırlı tutulmayacak.

---

## 4. Ekran: Ayarlar > Yedekleme

**Rota:** `/settings/backup` · **Sekme:** Bankalar · Kategoriler · Rezervasyon · **Yedekleme**

**Başlık:** `Ayarlar` + alt metin `Yedekleme`.

### 4.1 Veri paketleri kartı

| Öğe | İçerik |
| --- | --- |
| Açıklama | "Tüm verilerinizi JSON veya Excel olarak indirin. İndirme anlık üretilir; sunucuda dosya bırakılmaz." |
| Birincil buton | **JSON paketini indir (.zip)** |
| İkincil buton | **Excel paketini indir (.zip)** |
| İçerik tablosu | Modül, JSON dosyası, Excel dosyası, kapsam notu |
| Uyarı | "Bu dosyalar alış maliyeti, komisyon oranı ve bayi taban fiyatı içerir. Paylaşmadan önce gizli ticari veriyi ayıklayın." (PRD §3.4) |

Butonlar tam genişlikte alt alta mobilde; 1366 px'te yan yana.

### 4.2 Veritabanı yedeği kartı

Buton yok. Metin:

- Tam veritabanı yedeği `pg_dump -Fc` ile alınır; günlük 19:30 görevine ve restore tatbikatına [OPERATIONS.md](../OPERATIONS.md#5-backup) üzerinden ulaşılır.
- "Uygulama içinden geri yükleme yapılmaz: canlı veritabanını ezer, migration sürümüne bağlıdır ve MVP'de kimlik doğrulama yoktur."
- Bu sekmedeki JSON/Excel paketleri **mantıksal yedek**tir; felaket kurtarma için DB dump'ı kullanılır.

### 4.3 Boş/hata durumları

- Veri yoksa indirme yine çalışır; dosyalar geçerli ama boş listelerle üretilir.
- Üretim sırasında hata olursa yarım ZIP indirilmez; sayfaya `?msg=error:<Türkçe mesaj>` ile dönülür ve kırmızı uyarı gösterilir.
- İndirme yanıtı `Cache-Control: no-store` taşır.

---

## 5. JSON kapsamı ve şemaları

Her dosya kendi kökünde `schema_version` ve `exported_at` taşır. Para alanları **string** olarak, iki ondalıkla yazılır (`"38099.00"`); float yasak. Tarihler ISO-8601 UTC.

### 5.1 `urunler.json` — catalog.json uyumlu + genişletilmiş

Mevcut `catalog.json` importu `schema_version: "1.0"`, `products[]` ve şu alanları okuyor: `id`, `product_name`, `category`, `price`, `discounted_price`, `currency`, `kind`, `source_url`, `scraped_at`, `features`, `specifications`.

Dışa aktarma bu şemayı korur, ayrıca yedek için şu alanları ekler:

```json
{
  "schema_version": "1.0",
  "exported_at": "2026-11-29T16:06:01Z",
  "source": "bayios",
  "scraped_at": "2026-11-20T08:00:00Z",
  "products": [
    {
      "id": "07325 A",
      "product_name": "07325 A",
      "category": "Buzdolabı",
      "price": "38099.00",
      "discounted_price": "33099.00",
      "currency": "TRY",
      "kind": "product",
      "source_url": "https://example.invalid/p/07325-a",
      "scraped_at": "2026-11-20T08:00:00Z",
      "features": [{"title": "Örnek", "text": "Temsilî değer", "note": ""}],
      "specifications": [{"group": "Genel", "name": "Hacim", "value": "480 L"}],
      "cost_price": "35000.00",
      "physical_stock": 4,
      "cash_floor_price": "37000.00",
      "card_floor_price": "39000.00",
      "is_archived": false
    }
  ]
}
```

**Import eşlemesi (küçük ek):** `_catalog_rows` ([imports/__init__.py](../../src/bayios/application/imports/__init__.py)) şu an `Fiziksel Stok`, `Alış Fiyatı`, `Nakit Taban Fiyatı`, `Kredi Kartı Taban Fiyatı` alanlarını boş bırakıyor. Satır ayrıştırıcısı bu anahtarları zaten okuduğu için yalnızca JSON'dan bu dört değeri aktarmak yeterli; commit tarafında değişiklik gerekmez.

**Sınırlar:**

- `is_archived` importta **uygulanmaz** (FR-PROD-20: içe aktarma arşiv durumunu değiştirmez). JSON'da bilgi olarak kalır.
- Ürün fiyat geçmişi, stok hareketleri, import batch'leri ve external ID alias geçmişi bu dosyada yok.
- JSON import stoğu geri yazarsa `stock_movements` kaydı üretir; her import idempotent değildir, bu beklenen davranıştır.

### 5.2 `stok.json`

```json
{
  "schema_version": "1.0",
  "exported_at": "2026-11-29T16:06:01Z",
  "stock": [
    {
      "product_id": "07325 A",
      "product_name": "07325 A",
      "category": "Buzdolabı",
      "physical": 4,
      "open_reservation": 1,
      "available": 3,
      "status": "in_stock"
    }
  ]
}
```

`status` ham kod (`in_stock`, `out_of_stock`, `negative`) + istenirse `status_label` Türkçe etiket.

### 5.3 Kampanya / teklif / rezervasyon

Mevcut şemalar **aynen** kullanılır; yeni alan eklenmez, dosya adı ve paketleme değişir:

- `kampanyalar.json` — `schema_version`, `scraped_at`, `campaigns[]`
- `teklifler.json` — `schema_version`, `exported_at`, `offers[]`
- `rezervasyonlar.json` — `schema_version`, `exported_at`, `reservations[]`

Filtresiz çağrılır; tüm kayıtlar alınır.

### 5.4 `komisyonlar.json`

Excel'de iki dosya (oranlar, limitler) olan veri JSON'da tek dosyada toplanır:

```json
{
  "schema_version": "1.0",
  "exported_at": "2026-11-29T16:06:01Z",
  "periods": [{"period_key": "2026-11", "status": "open", "valid_from": "2026-11-01"}],
  "rates": [
    {
      "period": "2026-11",
      "channel": "pos",
      "bank_id": "00000000-0000-0000-0000-000000000000",
      "bank": "Örnek Banka",
      "product_group": "diger",
      "amount_tier": null,
      "installment_count": 3,
      "commission_percent": "2.50"
    }
  ],
  "limits": []
}
```

Ham enum kodları + okunabilirlik için banka/kategori adları. Oran ve limit etiketleri Excel ile aynı kaynaktan gelir.

### 5.5 `bankalar.json`, `kategoriler.json`, `ayarlar.json`

```json
{"schema_version": "1.0", "exported_at": "...", "banks": [{"id": "...", "name": "Örnek Banka", "card_networks": ["World"], "is_active": true}]}
{"schema_version": "1.0", "exported_at": "...", "categories": [{"id": "...", "name": "Buzdolabı", "commission_group": "diger"}]}
{"schema_version": "1.0", "exported_at": "...", "reservation_reminder_months": 13}
```

### 5.6 `manifest.json`

Her iki ZIP'te de bulunur:

```json
{
  "schema_version": "1.0",
  "kind": "bayios-backup",
  "format": "json",
  "created_at": "2026-11-29T16:06:01Z",
  "created_at_local": "2026-11-29T19:06:01+03:00",
  "app_version": "0.1.0",
  "files": [
    {"module": "products", "path": "json/bayios-urunler-29112026-190601.json", "records": 3400}
  ],
  "totals": {"products": 3400, "stock": 3400, "campaigns": 14, "offers": 63, "reservations": 120,
             "commission_periods": 6, "commission_rates": 210, "commission_limits": 48,
             "banks": 9, "categories": 22},
  "consistency": "Modüller ayrı ayrı okunur; tek anlık görüntü değildir. Nokta-zaman yedeği için pg_dump kullanın."
}
```

`records` sayıları repo toplamlarından gelir; dışa aktarılan dosyadaki kayıt sayısıyla eşleşmelidir. Eşleşmezse istek hata verir (sessiz eksik yedek yok).

---

## 6. Excel paketi

Mevcut dışa aktarıcılar kullanılır; içerik değişmez, yalnızca ZIP'lenir ve sayfalama düzeltmesinden faydalanır.

| Dosya | Kaynak |
| --- | --- |
| `bayios-urunler-*.xlsx` | `export_products_xlsx` |
| `bayios-stok-*.xlsx` | `export_stock_xlsx` |
| `bayios-kampanyalar-*.xlsx` | `export_campaigns_xlsx` |
| `bayios-teklifler-*.xlsx` | `export_offers_xlsx` |
| `bayios-rezervasyonlar-*.xlsx` | `export_reservations_xlsx` |
| `bayios-komisyon-oranlari-*.xlsx` | `export_commission_rates_xlsx` |
| `bayios-taksit-limitleri-*.xlsx` | `export_commission_limits_xlsx` |
| `bayios-bankalar-*.xlsx` | `export_banks_xlsx` |
| `bayios-kategoriler-*.xlsx` | `export_categories_xlsx` |

Komisyon dışa aktarıcıları tüm dönemleri kapsamalı: `list_periods(limit=1000)` (24 varsayılanı yalnız UI listeleri için kalır).

---

## 7. ZIP yapısı ve adlandırma

**JSON:** `bayios-yedek-json-29112026-190601.zip`

```
manifest.json
json/bayios-urunler-29112026-190601.json
json/bayios-stok-29112026-190601.json
json/bayios-kampanyalar-29112026-190601.json
json/bayios-teklifler-29112026-190601.json
json/bayios-rezervasyonlar-29112026-190601.json
json/bayios-komisyonlar-29112026-190601.json
json/bayios-bankalar-29112026-190601.json
json/bayios-kategoriler-29112026-190601.json
json/bayios-ayarlar-29112026-190601.json
```

**Excel:** `bayios-yedek-excel-29112026-190601.zip`

```
manifest.json
excel/bayios-urunler-29112026-190601.xlsx
... (9 dosya)
```

Aynı istek içinde tüm inner dosyalar **tek** `now` değeriyle adlandırılır; ZIP adıyla birebir aynı zaman damgasını taşır. ZIP `ZIP_DEFLATED` ile sıkıştırılır.

---

## 8. 10.000 satır sınırının kaldırılması (Cubic bulgusu)

### 8.1 Kök neden

`_product_export_rows` tek bir `search(limit=10_000, offset=0)` çağrısı yapıyor. CSV ve XLSX aynı fonksiyonu kullandığı için ikisi de 10.000'den sonra ürünü sessizce atlıyor. Aynı desen stok, kampanya, teklif, rezervasyon ve komisyon dönemlerinde de var.

### 8.2 Düzeltme

Yeni `src/bayios/application/exporting.py`:

```python
DEFAULT_PAGE_SIZE = 1000

def iter_all_pages(fetch, *, page_size: int | None = None):
    offset = 0
    size = page_size or DEFAULT_PAGE_SIZE
    while True:
        rows, total = fetch(offset, size)
        if not rows:
            return
        yield from rows
        offset += len(rows)
        if offset >= total:
            return
```

- Dışa aktarıcılar bu yardımcıyı kullanır; sayfa boyutu testlerde monkeypatch edilebilir.
- Sıralama deterministik olmalı: `products.search` sıralamasına `Product.id` tiebreaker eklenir; kampanya/teklif/rezervasyon sorgularında da PK tiebreaker doğrulanır. Aksi halde sayfa sınırında tekrar/atlama olabilir.
- Komisyon dönemleri için sayfalama yerine `list_periods(limit=1000)` yeterli (aylık dönemde 83 yıl).
- Bellek: satırlar yine liste olarak toplanır; 3.400 ürün için sorun yok. 100.000+ satır gerekirse streaming/tempfile ayrı faz.

### 8.3 Cubic yanıtı

Düzeltme sonrası ilgili thread'de (İngilizce):

> Valid finding. Both CSV and XLSX exports share `_product_export_rows`, which fetched a single page capped at 10,000 rows. Exports now page through `search()` until `total` is reached (1,000-row pages). The same root cause existed in stock, campaign, offer, reservation and commission exports, so those were fixed too. Added pagination tests (page size 2 over 5 rows) and an export test over the old cap.

Ardından thread **resolve** edilir.

### 8.4 Test

- `iter_all_pages`: 0, 1, tam sayfa, 5 satır / 2'lik sayfa, `total` tutarsızken sonsuz döngü yok.
- Ürün exportu: `DEFAULT_PAGE_SIZE=2` monkeypatch + 5 ürün → CSV/XLSX 5 satır.
- Stok/teklif/rezervasyon/kampanya exportları için aynı desen (FakeUnitOfWork).
- Komisyon: 30 dönemli senaryoda 30 dönem de dosyada.

---

## 9. Rotalar ve katmanlar

| Rota | Metot | Davranış |
| --- | --- | --- |
| `/settings/backup` | GET | Sekme sayfası; `active_nav=settings` |
| `/settings/backup/export/json.zip` | GET | JSON paketi; `application/zip`; `bayios-yedek-json-<ts>.zip` |
| `/settings/backup/export/excel.zip` | GET | Excel paketi; `application/zip`; `bayios-yedek-excel-<ts>.zip` |

- İstek parametresi yok; yedek her zaman **tüm** veriyi kapsar (filtre yok).
- Hata: `except (ValidationError, ValueError, Exception)` → log + `/settings/backup?msg=...` yönlendirmesi. Download endpoint'inden HTML hata dönmek yerine sayfaya dönmek mevcut Ayarlar deseniyle uyumlu.
- `Cache-Control: no-store`, `Content-Disposition: attachment`. Mevcut `attachment_headers` kullanılır.
- Application katmanı `zipfile` kullanır; FastAPI bağımlılığı yok.

**Yeni application modülü:** `src/bayios/application/backup/__init__.py`

- `BackupFormat` (json/excel), `BackupFile`, `BackupArchive`
- `build_backup_archive(uow, *, fmt, now) -> BackupArchive`
- `_manifest(...)` — dosya listesi, kayıt sayıları, tutarlılık notu
- Tüm dışa aktarıcılar burada tek yerden çağrılır; her modülün kendi `io`/JSON fonksiyonu korunur.

---

## 10. Dosya değişiklikleri

### Yeni

| Dosya | Amaç |
| --- | --- |
| `src/bayios/application/exporting.py` | `iter_all_pages` sayfalama yardımcısı |
| `src/bayios/application/backup/__init__.py` | Paket üretimi, manifest, modül kataloğu |
| `src/bayios/web/templates/settings/backup.html` | Yedekleme sekmesi |
| `src/bayios/web/templates/settings/_tabs.html` | Ortak sekme markup'ı |
| `tests/application/test_export_pagination.py` | Sayfalama testleri |
| `tests/application/backup/test_backup_archive.py` | ZIP/manifest testleri |
| `tests/application/products/test_json_export.py` | Ürün JSON + round-trip testleri |

### Değişecek

| Dosya | Değişiklik |
| --- | --- |
| [products/__init__.py](../../src/bayios/application/products/__init__.py) | `_product_export_rows` sayfalama; `export_products_json`; deterministik sıralama |
| [inventory/io.py](../../src/bayios/application/inventory/io.py) | `export_stock_xlsx` sayfalama; `export_stock_json` |
| [campaigns/json_io.py](../../src/bayios/application/campaigns/json_io.py) | Sayfalama |
| [offers/io.py](../../src/bayios/application/offers/io.py), [offers/json_io.py](../../src/bayios/application/offers/json_io.py) | Sayfalama |
| [reservations/io.py](../../src/bayios/application/reservations/io.py), [reservations/json_io.py](../../src/bayios/application/reservations/json_io.py) | Sayfalama |
| [commissions/io.py](../../src/bayios/application/commissions/io.py) | Tüm dönemler; `export_commissions_json` |
| [settings/io.py](../../src/bayios/application/settings/io.py) | `export_banks_json`, `export_categories_json` |
| [imports/__init__.py](../../src/bayios/application/imports/__init__.py) | `_catalog_rows` dört ek alanı okur |
| [settings.py](../../src/bayios/web/pages/settings.py) | İki indirme rotası + sayfa |
| [banks.html](../../src/bayios/web/templates/settings/banks.html), [categories.html](../../src/bayios/web/templates/settings/categories.html), [reservation.html](../../src/bayios/web/templates/settings/reservation.html) | Ortak `_tabs.html` kullanımı + Yedekleme sekmesi |
| [test_settings_pages.py](../../tests/web/test_settings_pages.py) | Yeni sayfa/indirme testleri |
| [prd.md](../prd.md), [plan.md](../plan.md), [ui.md](../ui.md), [DATA_IMPORT.md](../DATA_IMPORT.md), [OPERATIONS.md](../OPERATIONS.md) | Sözleşme ve runbook güncellemesi |

**Migration yok.** Yeni tablo/kolon eklenmiyor.

---

## 11. Test planı

### 11.1 Application

- `iter_all_pages`: sınır durumları; fetch'in döndürdüğü `total` ile gerçek satır sayısı uyumsuzsa döngü sonlanır.
- Ürün CSV/XLSX: 5 ürün, `page_size=2` → 5 satır; eski 10.000 cap'i aşılıyormuş gibi davranan fake repo ile tam veri.
- Ürün JSON: tüm alanlar, `null` fiyat, arşivli ürün dahil, Decimal string, Türkçe karakterler.
- Ürün JSON round-trip: `export → preview → commit`; maliyet/stok/taban fiyatlar geri gelir; `is_archived` değişmez.
- Stok/komisyon/banka/kategori JSON: şema, boş liste, etiketler.
- Kampanya/teklif/rezervasyon JSON: mevcut testler + sayfalama.
- ZIP: dosya sayısı, manifest, inner adlar, timestamp, boş DB, hata fırlatınca arşiv üretilmemesi.

### 11.2 Web

- `GET /settings/backup` → 200, "Yedekleme" sekmesi `aria-current="page"`, iki buton, DB metni.
- `GET /settings/backup/export/json.zip` → 200, `application/zip`, `bayios-yedek-json-...zip`; içerik `zipfile` ile açılır.
- Aynısı Excel için; `openpyxl` ile bir dosya açılır.
- Hata senaryosu: dışa aktarıcı `ValidationError` fırlatır → 303 + `msg=error:`.
- Sekme testleri: dört sekme de sayfada; Bankalar/Kategoriler/Rezervasyon sayfalarında Yedekleme linki var.

### 11.3 Integration (PostgreSQL, opsiyonel)

- Birkaç kayıtlı gerçek DB'de manifest sayıları DB sayılarıyla eşit.
- 1.001 ürünle ürün exportu (bulk insert) → 1.001 satır; sayfalama gerçek DB'de doğrulanır.

### 11.4 Manuel

- `bash scripts/dev.sh`; `/settings/backup` 375 px ve 1366 px.
- JSON ZIP indir, `unzip -l`, `jq` ile manifest ve iki JSON dosyası; tarih/para biçimi.
- Excel ZIP indir, bir xlsx'i aç; satır sayısı manifest ile aynı.
- Hata durumu: dışa aktarıcıyı geçici bozarak yarım dosya inmediğini doğrula.
- `uv run ruff check src tests`, `uv run pytest -q`.

---

## 12. Doküman güncellemeleri

- **PRD:** yeni `FR-BACKUP-01..05` (sekme, JSON paketi, Excel paketi, manifest, DB bilgilendirmesi); §3.1'e mantıksal yedek maddesi; §5.12'ye ZIP adları; §12.3'e "UI mantıksal yedek, DB dump değil" notu.
- **plan.md:** Ayarlar bölümüne yedekleme akışı ve çıkış kriteri.
- **ui.md:** Ayarlar sekmeleri (4 sekme), yedekleme sayfası yerleşimi, mobil davranış.
- **DATA_IMPORT.md:** JSON dışa aktarma şemaları, ürün JSON round-trip sınırları, arşiv durumunun taşınmaması.
- **OPERATIONS.md:** "Ayarlar > Yedekleme" ile "pg_dump" ayrımı; UI'dan restore yapılmadığı.

---

## 13. Fazlar ve efor

| Faz | İş | Tahmin |
| --- | --- | --- |
| 0 | Sayfalama yardımcısı + tüm dışa aktarıcılar + Cubic yanıtı | 0,5 gün |
| 1 | Ürün/stok/komisyon/banka/kategori JSON dışa aktarıcıları + ürün JSON import eşlemesi | 1–1,5 gün |
| 2 | `application/backup` + manifest + ZIP üretimi | 0,5 gün |
| 3 | Sekme, sayfa, rotalar, ortak tab partial, CSS kontrolü | 0,5 gün |
| 4 | Testler, doküman, 375/1366 doğrulama | 1 gün |
| | **Toplam** | **~3,5–4 gün** |

---

## 14. Riskler

| Risk | Etki | Azaltma |
| --- | --- | --- |
| ZIP bellekte üretiliyor; Excel paketi büyük olabilir | Yüksek bellek, yavaş yanıt | Excel ayrı buton; 50 MB üzeri ölçülürse tempfile + streaming'e geç |
| Modüller arası tutarlılık yok | Yedekler arasında zaman farkı | Manifest'te açık not; nokta-zaman için pg_dump |
| Sayfalama sırasında eşzamanlı yazma | Tekrar/atlanan satır | Deterministik sıralama + PK tiebreaker; yedek anı kabulü |
| Ürün JSON importunun stoğu geri yazması | Beklenmeyen stok hareketi | Kullanıcıya import önizlemesinde gösterilir; dokümanda not |
| Auth yok | LAN'daki herkes maliyet/komisyon indirebilir | Sayfada uyarı; DB dump UI'a taşınmıyor; LAN-only sınırı |
| 24 dönem varsayılanı | Eski komisyon dönemleri eksik | Exportta `limit=1000`; test |
| Geçmiş tablolarının yokluğu | Tam denetim geri yüklenemez | Kapsam dışı olarak belgele; DB dump tam yedek |

---

## 15. Kabul kriterleri

1. Ayarlar'da **Yedekleme** sekmesi var; banka/kategori/rezervasyon sayfalarından erişilebilir; 375 px ve 1366 px'te taşma yok.
2. **JSON paketini indir** tek tıkla `bayios-yedek-json-<ts>.zip` üretir; 9 veri dosyası + manifest içerir.
3. **Excel paketini indir** tek tıkla `bayios-yedek-excel-<ts>.zip` üretir; 9 xlsx + manifest içerir.
4. Birleşik "tümü" butonu yok.
5. 10.000'den fazla satırda hiçbir dışa aktarma sessizce kırpmaz; manifest sayıları dosyalarla eşleşir.
6. Ürün JSON'u mevcut `catalog.json` importuyla okunabilir; maliyet/stok/taban fiyatlar geri gelir; arşiv durumu değişmez.
7. DB kartında indirme/restore butonu yok; OPERATIONS runbook'una yönlendirir.
8. `ruff check` ve tüm testler yeşil; yeni testler sayfalama, JSON şemaları, ZIP/manifest ve web rotalarını kapsar.
9. Cubic thread'i yanıtlanıp resolve edilir.

---

## 16. Açık sorular

1. JSON paketinde `ayarlar.json` (rezervasyon hatırlatma süresi) yer alsın mı? — Plan: evet, tek alanlık da olsa tamlık için.
2. Modül başına ayrı JSON indirme linkleri (ör. bankalar sayfasında "JSON indir") gerekli mi? — Plan v1: hayır; yalnızca Yedekleme sekmesi. Talep gelirse Phase 2.
3. Komisyon JSON'u tek dosya mı, Excel gibi iki dosya mı? — Plan: tek `komisyonlar.json` (periods + rates + limits).
4. ZIP içindeki dosyalar zaman damgalı mı, sabit adlı mı? — Plan: zaman damgalı (FR-EXP-01).
5. Excel paketi 50 MB'ı aşarsa streaming/tempfile'a geçilsin mi? — Ölçüm sonrası karar; v1'de bellek içi.
