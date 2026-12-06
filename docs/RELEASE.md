# BayiOS — Release ve Doğrulama Rehberi (v0.1 MVP)

Bu belge, MVP'nin üretim Windows 11 makinesine kurulması, gerçek veriyle go-live, çalışanlarla pilot ve pilot sonrası değerlendirme adımlarını sıralar. Operasyonel komutlar için [OPERATIONS.md](./OPERATIONS.md)'ye, iş kuralları için [PRD](./prd.md)'ye bakın.

Kapsam: Milestone 0–5 (katalog+import, rezervasyon+A5, sayım, kampanya, teklif+komisyon) ve v1 stabilizasyonu. **Hızlı Teslim / Code 128 v1 kapsamı dışıdır**; v2 adayıdır ve navigasyonda yer almaz. Auth yok → kesinlikle LAN-only.

---

## A. Güncel doğrulama durumu (6 Aralık 2026)

- [x] Yerel test suite (PostgreSQL URL'si olmadan): `uv run pytest -q` → 661 geçti, 28 PostgreSQL entegrasyon testi atlandı.
- [x] Tam test suite (ayrı test veritabanına `BAYIOS_TEST_DATABASE_URL` verilerek): 689 geçti; 28 PostgreSQL entegrasyon testi dev PostgreSQL sunucusunda çalıştı. Uygulamanın `bayios` veritabanı kullanılmadı.
- [x] Lint: `uv run ruff check src tests` geçti.
- [x] Alembic head: `0030`.
- Entegrasyon testleri şemayı sıfırlar; `BAYIOS_TEST_DATABASE_URL` adı `_test` ile biten ayrı bir veritabanını göstermelidir. Uygulamanın `bayios` veritabanını test hedefi olarak kullanma.
- [ ] Hedef Windows/Podman ortamında LAN erişimi, gerçek yazıcı, yedekleme ve scratch veritabanına geri yükleme tatbikatını doğrula.
- [ ] Bu bölümdeki eski manuel import/smoke/restore kayıtları bu doğrulama çalışmasında yeniden uygulanmadı; go-live kapısı olarak tekrar doğrulanmalıdır.

## B. Go-live (Windows 11 + Podman)

1. **Podman kurulum/doğrulama:** `podman --version` ve `podman info` çalışıyor olmalı (Podman Desktop veya Podman Machine). Windows'ta `podman compose` Docker Desktop'ın `docker-compose.exe`'sini çağırırsa [OPERATIONS §1.1](OPERATIONS.md#11-windowsta-podman-compose-kurulumu-zorunlu) uygulanır: `uv tool install --python 3.12 podman-compose` ve tüm komutlarda `podman-compose`.
2. **Secret:** `.env.production.example` → `.env` kopyala; `POSTGRES_PASSWORD`'ü uzun rastgele bir değerle değiştir. Şifre `DATABASE_URL` içine doğrudan gömüldüğü için yalnızca URL güvenli karakterler kullan (`A–Z a–z 0–9 - _ . ~`); `@ : / ? # % +` ve boşluk gibi karakterler bağlantı dizesini bozar ve `/health` veritabanı kontrolünü başarısız yapar.
3. **Build + deploy:** Windows'ta `scripts/update-bayios.ps1` kullan (git pull + backup + migration + force-recreate + rollback). İlk kurulumda elle:
   ```
   podman-compose build
   podman-compose up -d postgres
   podman-compose run --rm app alembic upgrade head
   podman-compose up -d --force-recreate --no-deps app
   ```
   `--force-recreate` olmadan build sonrası eski container çalışmaya devam eder.
4. **Sağlık:** `podman-compose ps` ve `/health` → `status=ok, database=ok, migrations=ok` (current=0030) ve `build.sha` güncel commit ile aynı.
5. **Güvenlik (zorunlu):**
   - Host firewall yalnızca bayi LAN subnet'inden `BAYIOS_PORT`'a izin.
   - Modemde port forwarding YOK; public URL bind YOK.
   - Guest Wi-Fi ağından izole; guest cihazlar erişemez.
   - `podman-compose config` çıktısında `postgres`'te `ports` olmadığını doğrula (DB LAN'a kapalı).
6. **İlk backup + restore tatbikatı (gerçek veri YÜKLENMEDEN önce):**
   - `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup-bayios.ps1` → dump oluştuğunu doğrula.
   - `bash scripts/restore.sh <dump>` → scratch DB'ye yükle ve sayımı doğrula.
   - Görev Zamanlayıcı ile günlük backup tetiklemesini kur (OPERATIONS.md §5); `scripts/install-bayios-tasks.ps1` kullanılabilir.
7. **Gerçek veri import:**
   - `/imports/products` → `arcelik-06-09-2026.csv` yükle; önizlemede sorunlu satırlar en üstte, sayaçlar doğru.
   - Kanonik `.xlsx` dosyasını teyit et (`bayios-urunler*.xlsx` / `Bayi_Stok_Fiyat_Ornek.xlsx`); gerekirse onu da import et.
   - Commit sonrası `/products` üzerinden örnek ürünlerin fiyat/stok doğruluğunu kontrol et.
8. **Başlangıç ayarları (patron kararlarıyla):**
   - Komisyonlar: Bugünü kapsayan komisyon dönemini oluştur; POS/Ödero/Chippin oranlarını ve taksit limitlerini girip dönemi aktifleştir.
   - Kampanyalar: aktif kampanyaları tanımla.
   - Bayi indirimi varsayılanı: `/campaigns` → "Bayi İndirimi Varsayılanı" (%10 öneri; patron yönlendirmesiyle değiştir).
   - Ürünlerde bayi nakit/kart taban fiyatları ve maliyetler gerekliyse gir.
9. **LAN smoke (gerçek cihaz):**
   - Desktop + mobil tarayıcıdan LAN IP'si ile eriş; `/health` ve temel write/read (ürün arama, bir rezervasyon, bir teklif) doğrula.
   - A5 çıktıların yazıcıdan okunabilir olduğunu doğrula.

## C. Pilot (~1 hafta)

1. Çalışanları brief et; kritik akışları (ürün arama, rezervasyon, teklif, sayım) gerçek işte kullandır.
2. Günlük backup'ın çalıştığını ve disk alanını izle; `/health`'i izle.
3. Feedback topla → GitHub Issues olarak aç (öncelik/etiket ile). Kritik/veri bütünlüğü sorunları hemen; kozmetik/UX sorunları backlog.
4. Veri bütünlüğü/kritik hata durumunda restore prosedürünü hazır tut (OPERATIONS.md §6).

## D. Pilot sonrası kapatma

1. **Go/no-go:** Çalışan feedback'i + hata/veri bütünlüğü kayıtlarına göre karar ver.
2. **Sonraki release kapsamını belirle** (önerilen sıra):
   - **Hızlı Teslim / Code 128** (v2 adayı; v1'e alınmadı).
   - Locust 5.000 ürün / 4 client p95 performans kapısı.
   - İnternete açılmadan ÖNCE kullanıcı hesabı + rol + kayıt sahipliği (PRD §2.2).
3. OPERATIONS.md'yi ve bu belgeyi pilot sonucuna göre güncelle; operasyon kaydına go-live/pilot tarihlerini işle.
