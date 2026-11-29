# BayiOS — P1–P5 planı (rezervasyon, Excel şablonu, A5 çıktılar, iade/iptal geri alma, hatırlatma ayarı)

**Tarih:** 29 Kasım 2026  
**Kapsam:** P1 rezervasyon silme, P2 Excel içe aktarma şablonu, P3 tüm çıktılar A5, P4 teslim iadesi + iptal geri alma, P5 rezervasyon hatırlatma süresi ayarı  
**İlkeler:** iş kuralları `application/` ve `domain/` içinde; router ince kalır; stok hareketi append-only; kullanıcı metinleri Türkçe; migration yalnızca P5 için.

---

## 0. Özet

| # | Sorun | Kök neden | Önerilen kapsam | Migration |
|---|---|---|---|---|
| P1 | Rezervasyon sil butonu yok; tüm satırlar silinince kayıt listeden kayboluyor | Silme use-case'i/route'u yok. Satırlar silinince başlık DB'de kalıyor; filtreler satır şartı aradığı için görünmüyor | Çift onaylı hard delete; **teslim edilmiş miktarı olan kayıt asla silinmez** | Yok |
| P2 | Excel şablonu doldurulup içe aktarılınca hata | Teklif şablonu tek sayfalı; flat modda `is_gift` anahtarı item sözlüğüne konmuyor ve `item["is_gift"]` `KeyError` veriyor. `Hediye Ürün` başlığı da `OFFER_HEADERS` içinde yok | Şablon round-trip düzeltmesi + regresyon testleri | Yok |
| P3 | Çıktılar A4, rezervasyon listesinde ürünler yok, başlık gri değil | Ayrı print CSS'leri; liste çıktısında `Ürünler` kolonu yok | **Tüm çıktılar A5**, kompakt/tasarruflu, tablo başlıkları aynı gri; rezervasyon listesine ürünler | Yok |
| P4 | Kapalı rezervasyon geri çağrılamıyor; teslim edilen iade edilemiyor; iptal geri alınamıyor | `DELIVERED`/`CANCELLED` terminal; teslim miktarı geri alınamıyor; iptal miktarı geri alınamıyor | Teslim iadesi `return_in` ile stok artırır; **iptal geri alma stok hareketi üretmez**, ürünü yeniden rezerve eder | Yok |
| P5 | Hatırlatma 13 ay kodda sabit | `REMINDER_MONTHS = 13`; ayar tablosu/ekranı yok | Ayarlar'a "Rezervasyon" sekmesi; varsayılan hatırlatma süresi (ay) | **0026** |

---

## 1. P1 — Rezervasyon silme

### 1.1 Mevcut davranış ve kök neden

- `POST /reservations/{id}/delete` yok; yalnızca satır silme var: [reservations.py](../../src/bayios/web/pages/reservations.py).
- `remove_reservation_item` yalnızca teslim/iptal miktarı olmayan satırı siler: [application/reservations/__init__.py](../../src/bayios/application/reservations/__init__.py).
- Son satır silindiğinde `reservations` başlığı DB'de kalır. `list_reservations(status="open|delivered|cancelled")` sorguları satır varlığına bağlı olduğu için kayıt listeden düşer; `status=""` (Tümü) seçilince "Boş" rezervasyon olarak görünür. Kullanıcının "tüm satırları silince rezervasyonu siliyor" dediği şey budur; gerçek silme değildir.
- Başlık silinince DB cascade zaten temizler: `reservation_items`, `reservation_item_events`, `reservation_reminders` (migration 0004, `ON DELETE CASCADE`).

### 1.2 Silme politikası (karar verildi)

**Silinebilir:**
- Hiç satırı olmayan boş rezervasyonlar.
- Yalnızca açık satırları olan rezervasyonlar.
- Yalnızca iptal edilmiş miktarları olan rezervasyonlar (stok hareketi üretmemişlerdir).

**Asla silinemez:**
- Herhangi bir satırında `delivered_quantity > 0` olan rezervasyon.

Gerekçe: teslim, `delivery_out` stok hareketi üretmiştir. Rezervasyonu silmek hareketi geri almaz; `stock_movements.reference_id` sahipsiz kalır ve geçmiş izlenemez olur. Teslim edilmiş kayıtlar için ileride yalnızca ayrı bir **DB bakım/cleanup** aracı düşünülebilir; normal UI'da yer almaz. Kullanıcıya Türkçe mesaj:

> Teslim edilmiş ürünü olan rezervasyon silinemez. Önce iade alın.

### 1.3 Uygulama adımları

1. **Port:** [ports/reservations.py](../../src/bayios/application/ports/reservations.py) içine `delete(reservation: Reservation) -> None` ekle.
2. **Repository:** [repositories/reservations.py](../../src/bayios/adapters/db/repositories/reservations.py) içinde `session.delete(reservation)` + `flush()`. İlişki tanımı olmadığı için satır/event/reminder temizliği PostgreSQL cascade'e bırakılır; integration testte doğrulanır.
3. **Use-case:** [application/reservations/__init__.py](../../src/bayios/application/reservations/__init__.py) içine `delete_reservation(uow, reservation_id)`:
   - `_require_reservation`
   - `lines = get_items(...)`
   - `any(line.delivered_quantity > 0)` ise `ValidationError`
   - `uow.reservations.delete(reservation)`
   - `uow.commit()`
4. **Route:** [web/pages/reservations.py](../../src/bayios/web/pages/reservations.py) içine `POST /reservations/{reservation_id}/delete`:
   - `confirm` form alanı zorunlu.
   - Başarıda `/reservations?msg=deleted`.
   - Hata halinde detay sayfasına `?msg=error:...`.
5. **UI:**
   - [detail.html](../../src/bayios/web/templates/reservations/detail.html) sayfa eylemlerine "Rezervasyonu Sil" (danger) ekle; teklif silmedeki gibi iki aşamalı `confirm()` kullan: [offers/detail.html](../../src/bayios/web/templates/offers/detail.html).
   - Liste satırına isteğe bağlı küçük "Sil" eylemi; çift onay aynı.
   - `list.html` ve `detail.html` mesaj haritalarına `deleted` ekle.
6. **Fake:** [tests/fakes.py](../../tests/fakes.py) `FakeReservationRepository.delete`; başlık + item + event + reminder temizliği.
7. **Testler:**
   - Application: açık rezervasyon silinir; boş rezervasyon silinir; iptal-only silinir; teslim edilmiş satır varsa `ValidationError`; olmayan id `NotFoundError`.
   - Web: POST -> 303 + `msg=deleted`; teslimli kayıtta hata mesajı; detayda sil butonu görünür.
   - Integration: cascade sonrası `reservations/reservation_items/reservation_item_events/reservation_reminders` satırları yok; `stock_movements` değişmez.
8. **Doküman:** `docs/prd.md` §5.7'ye yeni FR-RES maddesi; `docs/plan.md` Milestone 2 düzenleme akışı; `docs/ui.md` rezervasyon detay eylemleri.

### 1.4 Not: mevcut boş kayıtlar

Buton eklendikten sonra "Tümü" filtresinde görünen eski boş rezervasyonlar tek tek silinebilir. Otomatik backfill/cleanup **yapılmaz**; kullanıcı kararı gerekir.

---

## 2. P2 — Excel içe aktarma şablonu

### 2.1 Kök neden (doğrulandı)

Teklif şablonu tek sayfalı bir "Teklifler" sayfası üretiyor: [offers/io.py](../../src/bayios/application/offers/io.py). Doldurulmuş şablon `preview_offer_import` çağrısında şurada patlıyor:

- [imports/offers.py](../../src/bayios/application/imports/offers.py) satır 300-308: flat modda item sözlüğüne `is_gift` **konmuyor**.
- Aynı dosya satır 533: `item["is_gift"]` -> `KeyError: 'is_gift'`.
- Ayrıca `OFFER_HEADERS` (satır 47-88) içinde `Hediye Ürün` alias'ı yok; şablonun bu kolonu "Tanınmayan kolon" uyarısı üretiyor.

İki sayfalı teklif dosyalarında `is_gift` `ITEM_HEADERS`'tan geldiği için hata görünmüyor; hata yalnızca **şablonun kendi tek sayfalı biçiminde** ortaya çıkıyor. Bu yüzden "şablon bozuk" algısı oluşuyor.

### 2.2 Uygulama adımları

1. `OFFER_HEADERS` içine ekle:
   ```python
   "is_gift": ("Hediye Ürün", "Hediye Urun", "is_gift"),
   ```
2. Flat item sözlüğüne ekle:
   ```python
   "is_gift": row_value(raw, offer_layout, "is_gift"),
   ```
3. Savunmacı davranış: `parse_bool(item["is_gift"], ...)` yerine `item.get("is_gift")` kullan.
4. Şablonun `Hediye Ürün` kolonu "Evet" ise satır atlanır; "Hayır"/boş ise normal satır işlenir. Mevcut iki sayfalı akış korunur.
5. **Regresyon testleri:**
   - `offer_import_template()` ile üretilen workbook'a bir nakit teklif satırı ekle; `preview_offer_import` hata vermeden `create` satırı döndürsün.
   - `Hediye Ürün = Evet` satırı teklif kalemi olarak eklenmesin.
   - İki sayfalı (`Teklifler` + `Teklif Satırları`) dosya hâlâ çalışsın.
   - `tests/web/test_excel_import_export.py` mevcut testi yalnızca `PK` başlangıcını kontrol ediyor; gerçek round-trip testi eklenmeli.
6. **Tüm şablonlar için ortak smoke testi:** ürün, rezervasyon, teklif, kampanya, komisyon oran/limit şablonlarını üret, birer örnek satır ekle, ilgili `preview_*` fonksiyonunu çağır.

### 2.3 Kapsam dışı ama not

Rezervasyon importunda uyarı birikmesi hatası var: döngü içinde `warnings = (*warnings, ...)` global tuple'ı büyütüyor; her mevcut kayıtta uyarılar çoğalıyor. P2'nin parçası değil; ayrı küçük bir düzeltme olarak not edilmeli.

---

## 3. P3 — Tüm çıktılar A5 ve tasarruflu

### 3.1 Karar

- **Rezervasyon listesi ve detayı A5** olacak.
- **Mevcut tüm yazdırma şablonları A5** olacak: rezervasyon listesi/detayı, teklif detayı, kampanya listesi/detayı; stok sayım listesi zaten A5.
- Tüm A5 çıktılarda tablo başlık satırı aynı gri (`#E5E7EB`), kenar boşluğu 6 mm, kompakt 6.2-7 pt, ince çizgiler, gereksiz dolgu/çerçeve yok.
- Rezervasyon listesine `Ürünler` kolonu eklenecek; detayda ürünler zaten var.

### 3.2 Uygulama adımları

1. **Ortak A5 CSS:** [print-a5.css](../../src/bayios/web/static/css/print-a5.css) genelleştirilecek:
   - `@page { size: A5 portrait; margin: 6mm; }`
   - `.print-copy`, `.a5-sheet`, `table.data-table`, `table.a5-table` için ortak kompakt kurallar.
   - Başlık: `thead th { background: #e5e7eb; print-color-adjust: exact; -webkit-print-color-adjust: exact; }`.
   - `thead { display: table-header-group; }`, `tr { break-inside: avoid; }`.
   - `.card/.panel` gölge/çerçeve/padding sıfır; siyah-beyaz.
2. **Şablonlar:** aşağıdaki dosyalara `{% block head_extra %}` ile `print-a5.css` ekle (base'deki A4 `print.css`'ten sonra yüklenir):
   - [reservations/print_list.html](../../src/bayios/web/templates/reservations/print_list.html)
   - [reservations/print_detail.html](../../src/bayios/web/templates/reservations/print_detail.html)
   - [offers/print_detail.html](../../src/bayios/web/templates/offers/print_detail.html)
   - [campaigns/print_list.html](../../src/bayios/web/templates/campaigns/print_list.html)
   - [campaigns/print_detail.html](../../src/bayios/web/templates/campaigns/print_detail.html)
   - [stock/print.html](../../src/bayios/web/templates/stock/print.html) zaten yüklüyor; ortak CSS ile uyumlu kalacak.
3. **Başlık/toolbar:** "A4 ..." metinleri "A5 ..." olacak. Sayfa üstündeki ekran eylem çubuğu `.no-print` kalacak.
4. **Rezervasyon listesi kolonları:** `# | Rezervasyon | Müşteri | Ürünler | Tarih | Hatırlatma | Durum | Açık/Toplam`.
   - `Ürünler` = `row.products_summary`; uzun adlar kırılacak, ellipsis yok.
   - Ürün adları ve durum etiketi aynı hücrede; A5'te 6.2-6.8 pt.
5. **Rezervasyon detayı:** ürün tablosu, teslim/kalan/durum kolonları; iki kopya (depo + bayi) arada sayfa sonu. A5'te imza satırları korunacak.
6. **Teklif/kampanya:** A5'te ürün, miktar, fiyat, kampanya, ödeme bilgileri okunaklı kalacak; kampanya detayındaki çoklu tablolar için `break-inside` ve başlık tekrarı.
7. **Tarayıcı üstbilgisi/altbilgisi:**
   - Uygulama tarafından CSS/JS ile **garantili** kapatılamaz. Chromium'da `@page { margin: 0; }` denendi; üstbilgi/altbilgi yine basılıyor. Bu, tarayıcının "Üstbilgi ve altbilgi" yazdırma seçeneğidir.
   - Her yazdırma sayfasına ekran-only (`no-print`) Türkçe ipucu:
     > Yazdırma penceresinde "Üstbilgi ve altbilgi" seçeneğini kapatın; aksi halde tarayıcı adres ve tarih basar.
   - `docs/ui.md` §6.11'e aynı not; kullanıcı Chrome ayarını bir kez kapatınca kalıcı olur.
   - "Tamamen otomatik, kullanıcı ayarı gerektirmeyen" çözüm ancak sunucu tarafı PDF üretimi olur; bu MVP kapsamı dışı.
8. **Testler:**
   - Her print route 200; `print-a5.css` linki; "A4" başlığı yok; rezervasyon listesinde `Ürünler` ve ürün özeti var.
   - Headless Chromium `Page.printToPDF` ile A5 sayfa boyutu; `pdftotext` ile ürün adı; `pdftoppm` + piksel örneği ile başlık `#E5E7EB`.
   - Manuel: Chrome yazdırma önizlemesinde üstbilgi/altbilgi kapalıyken temiz çıktı; her şablon için tek/çok sayfa kontrolü.
9. **Doküman:** `docs/prd.md` §5.10 (A4/A5), `docs/plan.md` Milestone 2/5 print maddeleri, `docs/ui.md` §6.11.

### 3.3 "Satırlar gri" yorumu

Bu plan "satırlar"ı **tablo başlık satırı** (ve varsa kategori/bölüm satırı) olarak yorumluyor; tüm gövde satırlarını gri yapmak toner tasarrufuna aykırı olur. Başlık `#E5E7EB`; gövde beyaz. Eğer amaçlanan zebra (bir gri bir beyaz) ise ayrıca eklenir; varsayılan değil.

---

## 4. P4 — Teslim iadesi ve iptal geri alma

### 4.1 Mevcut durum

- `ReservationItem.deliver` teslim edilen miktarı artırır ve stoktan düşer; `cancel` iptal miktarını artırır: [domain/reservations/__init__.py](../../src/bayios/domain/reservations/__init__.py).
- `DELIVERED` ve `CANCELLED` terminaldir; `transition_item` bunları reddeder.
- `delivered_quantity` ve `cancelled_quantity` geri alınamıyor.
- Stok modeli `return_in` hareket tipini zaten destekliyor: [inventory.py](../../src/bayios/adapters/db/models/inventory.py).

### 4.2 İş kuralı

#### A) Teslim iadesi (stok hareketi var)

- Miktar: `0 < iade <= delivered_quantity`.
- Fiziksel stok: `+iade` (yeni `return_in` hareketi; `quantity_before/after` ve `idempotency_key` ile).
- Satır: `delivered_quantity -= iade`.
- Durum yeniden hesaplanır:
  - `open_quantity > 0` -> `RESERVED`
  - `open_quantity == 0` ve `delivered_quantity > 0` -> `DELIVERED`
  - `open_quantity == 0` ve `delivered_quantity == 0` -> `CANCELLED`
- Event: eski durum -> yeni durum, `quantity_delta=+iade`, not "İade alındı" + kullanıcı notu.
- Kısmi iade: diğer satırlar etkilenmez. Tam iade: rezervasyon açık hale gelir.

#### B) İptal geri alma (stok hareketi yok)

- İptal edilmiş miktarın **tamamı** geri alınır; satır yeniden rezerve edilir.
- `cancelled_quantity = 0`; stok değişmez, `return_in`/stok hareketi **oluşmaz**.
- `open_quantity = quantity - delivered_quantity - 0`; iptal miktarı > 0 olduğu için işlem sonrası açık miktar > 0 olur -> `RESERVED`.
- Event: `quantity_delta=+eski_iptal`, not "İptal geri alındı; ürün yeniden rezerve edildi."
- Kısmi iptal geri alma (ör. 3 iptalden 1'ini geri alma) ilk sürümde yok; kullanıcı ihtiyacı "iptal edilen ürünü tekrar rezerve etme" olduğu için tamamı geri alınır.
- Idempotency: ikinci kez çağrıldığında `cancelled_quantity == 0` olduğu için işlem yok; ayrı anahtar/migration gerekmez.

**Sınırlar:**
- Ürün kaydı silinmişse (`product_id IS NULL`) teslim iadesinde stok hedefi yok; açık hata: "Ürün kaydı silinmiş; iade stoğa eklenemez."
- Teslim edilmemiş satırda iade yoktur; iptal edilmemiş satırda iptal geri alma yoktur.
- İade ve iptal geri alma, geçmiş kaydı silmez; yeni event ekler (append-only).

### 4.3 Domain

[domain/reservations/__init__.py](../../src/bayios/domain/reservations/__init__.py) içine iki metot:

```python
def return_delivered(self, quantity: int) -> ReservationItem:
    if quantity <= 0:
        raise ValueError("İade miktarı sıfırdan büyük olmalıdır.")
    if quantity > self.delivered_quantity:
        raise ValueError("İade miktarı teslim edilen miktarı aşamaz.")
    delivered = self.delivered_quantity - quantity
    open_quantity = self.quantity - delivered - self.cancelled_quantity
    if open_quantity > 0:
        status = ReservationStatus.RESERVED
    elif delivered > 0:
        status = ReservationStatus.DELIVERED
    else:
        status = ReservationStatus.CANCELLED
    return replace(self, delivered_quantity=delivered, status=status)

def restore_cancelled(self) -> ReservationItem:
    if self.cancelled_quantity <= 0:
        raise ValueError("Geri alınacak iptal miktarı yok.")
    cancelled = 0
    open_quantity = self.quantity - self.delivered_quantity - cancelled
    status = (
        ReservationStatus.RESERVED
        if open_quantity > 0
        else ReservationStatus.CANCELLED
    )
    return replace(self, cancelled_quantity=cancelled, status=status)
```

Terminal kontrolü **yok**; iade/geri alma terminal kaydı açmak için vardır. `deliver`, `cancel`, `change_quantity` mevcut kurallarını korur.

### 4.4 Application

[application/reservations/__init__.py](../../src/bayios/application/reservations/__init__.py) içine:

- `return_reservation_items(uow, reservation_id, returns, idempotency_prefix, note, actor)`
  - Tek `with uow:` ve tek commit; satırlar id sırasına göre kilitlenir.
  - Her satır: `lock_item` -> rezervasyon kontrolü -> `find_stock_movement(key)` varsa atla -> `lock_product` -> `return_delivered` -> stok +qty -> `StockMovement(return_in)` -> event.
  - Sonra `_sync_reminder_status`.
- `restore_cancelled_items(uow, reservation_id, item_ids, note, actor)`
  - Tek transaction; her satır `lock_item`, `restore_cancelled()`, event; stok hareketi yok.
  - `cancelled_quantity == 0` ise satır atlanır (idempotent).
- Tek satırlık route'lar aynı fonksiyonları tek elemanlı liste ile çağırır.

**Hatırlatma tarihi (karar verildi):** `reminder_due_at` **korunur**. Resolved -> pending döner; eski rezervasyon iadeyle açıldıysa hemen "gecikmiş" görünebilir; çalışan isterse erteler. Sessizce 13 ay ileri atılmaz.

### 4.5 Web/UI

1. **Teslim iadesi route:** `POST /reservations/{reservation_id}/return`
   - `request.form()` ile `item_id[]`, `quantity[]`, `idempotency_key`.
   - En az bir satır, geçerli adet; hata -> `msg=error:...`; başarı -> `?msg=returned`.
2. **İptal geri alma route:** `POST /reservations/{reservation_id}/items/{item_id}/restore`
   - Tek satır; `cancelled_quantity` tamamı geri alınır; başarı -> `?msg=cancelled_restored`.
3. **Detay ekranı** [detail.html](../../src/bayios/web/templates/reservations/detail.html):
   - `x-data`'ya `showReturn` ekle.
   - Sayfa eylemlerine **"İade Al"** butonu; yalnızca `delivered_quantity > 0` satır varsa görünür. Modal: ürün, teslim edilen, iade adedi (varsayılan = teslim edilen), checkbox; "Tümünü seç"/"Temizle"; "İade Al".
   - İptal edilmiş satırlarda **"İptali Geri Al"** butonu (tek tık, onaylı); `cancelled_quantity > 0` olduğunda görünür. Terminal satırda da görünür.
   - Flash mesajları: `returned` -> "İade alındı; fiziksel stok güncellendi ve rezervasyon yeniden açıldı."; `cancelled_restored` -> "İptal geri alındı; ürün yeniden rezerve edildi."
4. **Liste/durum:** İade veya iptal geri alma sonrası rezervasyon "Açık" filtresinde görünür. Çıktılar güncel miktarları gösterir.

### 4.6 Testler

- **Domain:**
  - Kısmi iade: 2 teslimden 1 iade -> delivered 1, open 1, RESERVED.
  - Tam iade: delivered 0, open = quantity, RESERVED.
  - Teslim edilenden fazla iade / 0 / negatif reddedilir; teslim edilmemiş satırda iade reddedilir.
  - İptal geri alma: cancelled 0, open = quantity - delivered, RESERVED; iptal yoksa hata.
  - Karma (delivered + cancelled) satırda her iki işlem sonrası durum doğru.
- **Application:**
  - Teslim iadesi: stok +qty, `return_in` hareketi, event, hatırlatma resolved -> pending.
  - Aynı idempotency key ikinci kez stok artırmaz.
  - İptal geri alma: stok hareketi yok, event var, ikinci çağrı no-op.
  - Çok satırlı iade tek transaction; bir satır hatası hepsini geri alır.
  - `product_id IS NULL` hatası.
- **Web:** modal/route; kısmi ve tam iade; iptal geri alma butonu; kapalı rezervasyonun "Açık" filtresine dönmesi; hata mesajları; çift submit.
- **Integration (PostgreSQL):** gerçek transaction, row lock, idempotency unique constraint, rollback; iptal geri almada stok hareketi oluşmadığı.
- **Regresyon:** teslim (deliver) ve iptal (cancel) akışları değişmez; stok hareketi append-only.

---

## 5. P5 — Ayarlar: rezervasyon hatırlatma süresi

### 5.1 Karar

- Ayarlar'a **"Rezervasyon"** sekmesi eklenecek.
- Alan: **"Varsayılan hatırlatma süresi (ay)"**; varsayılan **13**, aralık **1–60**.
- Yalnızca **yeni rezervasyonlar** ve **tarih değişikliğiyle yeniden hesaplanan** hatırlatmalar için geçerlidir. Mevcut rezervasyonların `reminder_due_at` değeri değişmez; backfill yapılmaz.
- Erteleme (snooze) varsayılanı **1 ay** olarak kalır; istenirse ileride ayrı alan olur.
- Değişiklik `updated_at` + `updated_by_name/device` ile saklanır. Ayrı history tablosu ilk sürümde yok (finansal olmayan tek ayar).

### 5.2 Veri modeli / migration 0026

Yeni singleton tablo `reservation_settings`:

| Kolon | Tip | Not |
|---|---|---|
| `id` | UUID PK | |
| `setting_key` | text | unique, default `'default'` |
| `reminder_months` | integer | default 13, check 1–60 |
| `updated_at` | timestamptz | default now |
| `updated_by_name` | text | nullable |
| `updated_by_device` | text | nullable |

- Model: [models/reservations.py](../../src/bayios/adapters/db/models/reservations.py) içine `ReservationSetting`.
- Migration: `alembic/versions/0026_reservation_settings.py`; head 0025 -> 0026.
- Repository: [repositories/reservations.py](../../src/bayios/adapters/db/repositories/reservations.py) + port [ports/reservations.py](../../src/bayios/application/ports/reservations.py):
  - `get_settings()`
  - `get_settings_for_update()`
  - `add_settings(setting)`
- Fake: [tests/fakes.py](../../tests/fakes.py) `FakeReservationRepository` içinde setting saklama.

### 5.3 Domain/application

- [domain/reservations/__init__.py](../../src/bayios/domain/reservations/__init__.py):
  - `DEFAULT_REMINDER_MONTHS = 13` (mevcut `REMINDER_MONTHS` korunur veya yeniden adlandırılır).
  - `initial_reminder_due(reservation_date, months=REMINDER_MONTHS)` parametre alır.
  - `validate_reminder_months(months)` -> 1–60, aksi halde Türkçe `ValueError`.
- [application/reservations/__init__.py](../../src/bayios/application/reservations/__init__.py):
  - `get_reservation_settings(uow) -> ReservationSettingsView`; kayıt yoksa 13 döner.
  - `update_reservation_settings(uow, months, actor)`; `ValidationError` Türkçe.
  - `create_reservation`: `months = get_reservation_settings(uow).reminder_months` (aynı `with uow` içinde), `initial_reminder_due(moment, months)`.
  - `update_reservation`: tarih değişip `reminder_status == pending` ise aynı ayarı kullan.
  - JSON import: `_parse_one`'a `reminder_months` parametresi geçir; `reminder_due_at` boşsa `initial_reminder_due(reservation_date, months)`.
  - Excel import, teklif->rezervasyon dönüşümü `create_reservation` üzerinden otomatik ayarı kullanır.
- Mevcut `REMINDER_MONTHS` sabitine doğrudan bağımlı testler varsayılan 13 ile çalışmaya devam eder.

### 5.4 Web/UI

1. [web/pages/settings.py](../../src/bayios/web/pages/settings.py):
   - `GET /settings/reservation` -> `settings/reservation.html`.
   - `POST /settings/reservation` -> `update_reservation_settings`; `ActorDep`; başarıda `?msg=updated`; hatada `?msg=error:...`.
2. Yeni [settings/reservation.html](../../src/bayios/web/templates/settings/reservation.html):
   - Ayarlar başlığı + sekmeler (Bankalar / Kategoriler / Rezervasyon).
   - Form: `number` input `min=1 max=60`, mevcut değer, "Yeni rezervasyonlar için geçerlidir; mevcut kayıtlar değişmez." açıklaması.
   - Son güncelleme bilgisi.
3. Mevcut [settings/banks.html](../../src/bayios/web/templates/settings/banks.html) ve [settings/categories.html](../../src/bayios/web/templates/settings/categories.html) sekmelerine "Rezervasyon" linki ekle.
4. `/settings` yönlendirmesi `/settings/banks` olarak kalabilir; istenirse `/settings/reservation` varsayılan olur.

### 5.5 Testler

- **Domain:** `initial_reminder_due(date, 1/12/13/36)` doğru ay ekler; 0/61/negatif reddedilir.
- **Application:**
  - Ayar yokken 13; 12 yapıldıktan sonra yeni rezervasyon +12 ay.
  - Tarih düzenlemesi pending hatırlatmayı yeni ayarla günceller; resolved/snoozed olanı değiştirmez.
  - Mevcut rezervasyonun due date'i değişmez.
  - JSON import'ta boş reminder yeni ayarı kullanır.
  - Geçersiz değer `ValidationError`; kayıt oluşmaz.
- **Web:** GET/POST; sekme görünür; başarı/hata mesajı; 1–60 dışı reddedilir.
- **Integration:** migration 0026, singleton upsert, check constraint.

### 5.6 Doküman

- `docs/prd.md` §4.5/§5.7: hatırlatma süresi ayarlanabilir; varsayılan 13.
- `docs/plan.md` Milestone 2: 13 ay sabiti yerine ayar.
- `docs/ui.md` §6.9 Ayarlar: yeni sekme.
- `GLOSSARY.md` gerekmiyorsa dokunulmaz.

---

## 6. Ortak doğrulama ve kabul kriterleri

### 6.1 Komutlar

```bash
uv run pytest tests/domain/reservations tests/application/reservations tests/web/test_reservations.py -q
uv run pytest tests/web/test_excel_import_export.py tests/application/imports -q
uv run pytest tests/web/test_settings.py tests/application/settings -q
uv run pytest tests/integration -q   # BAYIOS_TEST_DATABASE_URL ile
uv run ruff check src tests
uv run pytest -q
```

### 6.2 Kabul kriterleri

- **P1:** Açık/boş/iptal-only rezervasyon çift onayla silinir; teslimli kayıt silinmez ve Türkçe hata verir; cascade sonrası yetim satır kalmaz.
- **P2:** `offer_import_template()` ile üretilen dosya doldurulup içe aktarılınca 500/KeyError yok; `Ürünler` ve `Hediye Ürün` doğru okunur; diğer şablonların round-trip smoke testleri geçer.
- **P3:** Tüm yazdırma şablonları A5; rezervasyon listesinde ürünler var; başlık satırı `#E5E7EB`; kompakt/tasarruflu; tarayıcı üstbilgisi için ekran ipucu var; manuel Chrome kontrolü temiz.
- **P4:** Teslim iadesi stok `return_in` ile artar ve rezervasyon açılır; iptal geri alma stok hareketi üretmeden ürünü yeniden rezerve eder; 10121 örneği çalışır; aynı istek iki kez stok artırmaz.
- **P5:** Ayarlar > Rezervasyon sekmesinden 1–60 ay ayarlanır; yeni rezervasyonlar ayarı kullanır; mevcut kayıtlar değişmez.

---

## 7. Kararlar ve kalan sorular

**Verilen kararlar:**
1. Teslim edilmiş rezervasyon normal UI'dan silinmez; ileride ayrı DB temizliği düşünülebilir.
2. Detay dahil tüm çıktılar A5, tasarruflu, başlık satırı gri, stok A5 gibi kompakt.
3. Teslim iadesi stok hareketiyle; iptal geri alma stok hareketi olmadan, ürünü yeniden rezerve eder.
4. İade/geri alma sonrası eski hatırlatma tarihi korunur.
5. Ayarlar'a "Rezervasyon" sekmesi; varsayılan hatırlatma süresi ayarlanabilir.

**Uygulama notları:**
- P3'te "tüm çıktılar" teklif ve kampanya çıktılarını da kapsayacak şekilde uygulandı; tüm yazdırma şablonları ortak `print-a5.css` kullanıyor.
- P5'te yalnız ilk hatırlatma süresi ayarlanabilir; erteleme varsayılanı 1 ay olarak sabit kaldı.
- P4'te iptal geri alma kalan iptal miktarının tamamı için uygulandı; kısmi iptal geri alma sonraya bırakıldı.

---

## 8. Önerilen uygulama sırası

1. **P2** — en küçük, bağımsız, kullanıcıyı hemen unblock eder. (1-2 saat)
2. **P1** — küçük; P4'ün silme politikasını netleştirir. (2-3 saat)
3. **P3** — tüm print şablonları A5; görsel doğrulama gerektirir. (3-5 saat)
4. **P4** — domain + application + UI + integration testleri. (1-2 gün)
5. **P5** — migration 0026 + ayar ekranı + rezervasyon hesaplarına bağlama. (yarım gün)

Her adım ayrı commit. P4 migration gerektirmez; P5 `0026_reservation_settings` ekler. P1/P4 aynı dosyalara dokunduğu için P1 önce bitirilmeli; P5, P4'ten bağımsız ama aynı reservation modelini kullandığı için en sona bırakılabilir.
