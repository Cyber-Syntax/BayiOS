# todo.md

## güvenlik

- [ ] feat: basit paylaşılan şifreli erişim koruması (MVP auth) — plan: [auth-mvp-plan.md](./auth-mvp-plan.md)

- [ ] feat: teklif detayları excel ile iç/dış aktar
- [ ] feat: rezervasyon detaylarını excel ile iç/dış aktar
- [ ] feat: database backup otomatikleştirmek
- [ ] feat: hızlı tüm komisyon, ürün vb. bilgilerin hepsini tek bir kerette excel ile dışarı almak, tüm excel dosyalarını. Ayarlar backup'a eklenebilir. Buna mantıksal veri dışa/içe aktarma json veya excel. Aynı zamanda json auto backup ile wsl backup yaparız, günlük, saatlik?

- [x] feat: bankalara kart ağı (World/Bonus/Maximum/Axess/Paraf/Flexi …) etiketi; Ayarlar ekranında yönetim; kampanya ödeme koşulunda "tüm World kartlar" gibi kart ağı hedefleme. (Kısa vadede kampanya koşulunda doğrudan banka adları kullanılır.)

## teklif sorunları

> Plan: [offer-totals-pos-plan.md](./offer-totals-pos-plan.md) — toplamlar (UI) ve düğün POS değeri.
> Plan: [offer-note-world-campaign-plan.md](./offer-note-world-campaign-plan.md) — teklif notu (Faz 1), World kampanya eşiği (Faz 2) ve Türkçe para girişi (Faz 3).

- [x] **Nakit/kart geçişinde satır fiyatları güncellenmiyor.** Teklif formunda ödeme tipi nakit ↔ kart yapıldığında satır bazlı `unit_price_cash` / `unit_price_card` değerleri eski değerde kalıyor; çünkü iki alan da dolu ve JS yalnız kampanya etiketini/fiyatını güncelliyor. Ödeme tipi, bayi indirimi, kampanya veya miktar değişince seçili ödeme tipine göre satır fiyatı yeniden hesaplanmalı; kullanıcı elle fiyat girmedikçe diğer ödeme tipinin eski değeri kullanılmamalı. Ayrıca kayıt sırasında seçili ödeme tipi dışındaki alanlar temizlenmeli veya yok sayılmalı.
- [x] Teklif kaydından sonra toplam satış, komisyon sonrası net, toplam kampanya hakedişi ve toplam Oliz hakedişi tek özet tablosunda gösterilmeli. (→ plan §1.2, uygulandı)
- [x] teklifte yazılan not, teklif detayında görünmüyor, sadece a4'te görünüyor. Detayda da görünmeli. (→ plan §1, uygulandı)
- [x] Teklifteki world kampanyası - world kartlardaki 125bin üzeri çaycı hediye - yanlış: "Normal Toplam:
      133.445,00 TL
      Oliz Toplam:
      122.195,00 TL" bunda oliz toplam 125'bin üzeri olursa çaycı kazanılabiliyor. Hatta şirket indirim yaparsa, yapılan indirimin 125 üzeri olması gerekiyor. Basitçe söylemek gerekirse, oliz toplam 125 üzeri olsa da olmuyor. Örneğin, bir ürünü bayi 124 bin'e sattı, o zaman çaycı kazanılamıyor. 125.000,1 tl olmak zorunda, yoksa çaycı hediyesi alamaz. Bayi indirimi de genel olarak oliz üzerinden %10, oliz yoksa normal fiyattan yapılıyor, ürünlerde hem normal hem oliz varsa, toplam olizden yapılıyor ama sadece normal fiyatı olan oliz toplamına ekleniyor. Örneğin normal 5bin, olizli 5 bin, olizli 5 bin üç ürün olsun, 15bin olizli sepet oluyor. (→ plan §2; karar: 125.000,00 ve üzeri, uygulandı)
- [x] "4.914,98" gibi Türkçe para girişi teklifte nakit/kart birim fiyatı ve manuel toplam alanlarında hata veriyor; binlik `.` ve kuruş `,` kabul edilmeli. (→ plan §3, uygulandı)

## basit range hatası

- [ ] bir ara çöz:

Hatanın gerçek kökü: ne form ne de import, fiyatı 9.999.999.999,99 sınırına karşı doğrulamıyor. Aşan değer uygulama katmanından geçip PostgreSQL'e gidiyor ve orada ham DataError / 500 olarak patlıyor.

## in-progress

## faz 3'te bulunan, ilgili işte düzeltilecekler

- [ ] **Ürün düzenleme modalındaki para alanları ham `Decimal` gösteriyor** (örn. `38099.00`); teklif formundaki gibi Türkçe biçim (`38.099,00`) kullanılmalı. `templates/products/detail.html` ve `tr_money`; `_parse_decimal_form` Türkçe biçimi zaten kabul ediyor. (Ürün/fiyat düzenleme işinde.)
- [ ] **Tek düzenleme formunda stok hareketi notu alanı yok**; hareket sabit "Manuel stok düzeltmesi" notuyla yazılıyor. Eski stok modalındaki açıklama alanı gerekiyorsa forma opsiyonel "stok notu" alanı eklenmeli (`update_product(stock_note=...)`). (Stok hareket geçmişi/düzeltme işinde.)
- [ ] **`update_dealer_pricing` application use case'i artık bir route'a bağlı değil** (ayrı "Fiyatları Güncelle" modalı kaldırıldı). JSON API veya bayi fiyatı ekranı gelince ya kullanılmalı ya da kaldırılmalı. (Bayi fiyatı/Ayarlar işinde.)
- [ ] **Mevcut kırık integration testi:** `tests/integration/test_reservations_postgres.py::test_delete_cascades_items_events_and_reminders` tek başına da düşüyor (silinen `ReservationItem` `session.get` ile identity map'ten dönüyor). Faz 3 doğrulamasında görüldü; rezervasyon silme/dayanıklılık işinde düzeltilmeli.
- [x] **Diğer liste ekranlarında (Teklifler, Rezervasyonlar, Stok) HTMX aramasında başlık sayısı ve "Temizle" bağlantısı eski kalıyordu.** Faz 5'te static/js/list-context.js ile çözüldü: başlık toplamı, "Temizle" görünürlüğü ve dışa aktarma/A5 bağlantıları geçerli URL ile senkronlanır. (Kampanyalar bu fazın kapsamı dışındadır.)
- [ ] **Yeni Ürün oluşturma liste bağlamını kaybediyor:** modal `POST /products` sonrası `/products?msg=product_created` adresine dönüyor, filtreli listeden açıldığında `q/status/category_id/page/limit` kayboluyor. Faz 4'te fark edildi; ürün oluşturma akışına `return_to` eklenmeli.

## good-to-have

- [ ] Bayi os resimlerini readme.md ekle
- [ ] rezervasyonlar daha düzgün filtrelensin, şu an ilginç bir filtreleme var.
- [ ] ürün stok hareket geçmişindeden teklifi açıp görebilme özeliği eklenmeli

## bir ara düzelt

1. "5cd2c026-165a-48dd-abda-f3b099fdb8d5?msg=error%3ABu+komisyon+oranı+bu+dönem+için+zaten+tanımlı.+Mevcut+satırı+düzenleyin." -> detay göstermek yerine, error vs. bir şey yazsa url clean olur.

## done

- [x] rezervasyon silme (teslim edilmiş miktarı olan kayıtlar hariç).
- [x] teslim iadesi (`return_in`) ve iptal geri alma (stok hareketi olmadan).
- [x] tüm yazdırma çıktıları A5, kompakt, gri başlık; rezervasyon listesinde ürünler.
- [x] teklif Excel şablonu round-trip hatası (`is_gift` / `Hediye Ürün`).
- [x] Ayarlar > Rezervasyon: varsayılan hatırlatma süresi (1–60 ay).

- [x] eğer boyut küçük olursa, ürünler sekmesinde tüm kartı boş alanlara tıklayınca seçebiliyorum ama eğer window boyutu büyük olursa sadece checkbox ile seçebiliyorum. Bunu değiştir; büyük olunca da kartta boş alana tıklayınca ürün seçilsin.
- [x] A5 sayım listesi, kategori seçince o kategori için, tümünde kategori gruplarıyla çıksın; sadece stokta olanlar ve rezervasyonu olan ürünler ayrı filtrelenebilsin.
- [x] hızlı sayım: boş oturumda ürün arayıp yalnızca yazılan ürünleri sayma.
- [x] sayımı bazı ürünler sayılmasa bile kapatabilme; 0/boş satırların stoğunu değiştirmeme.
- [x] sayımı iptal etme ve tamamlanmış sayımı ters kayıtla geri alma.
- [x] sadece stokta olanları Excel ile dışa aktarma.
- [x] 0 = stok yok kuralı; negatif stok desteği korunarak.
- [x] tekliflerde aynı zamanda yukarıda toplam komisyonlu detayı göstermemiz lazım, örnek toplam kazanç, toplam komisyonlar çıkınca bayiinin hakedişler ile toplam kazancı.
- [x] feat: teklif silme
- [x] tekliften otomatik ürün satışı yaparak stok düşme
- [x] stok sayım sekmesinde kategori seçince otomatik filtre
- [x] içe/dışa aktarmada kategori kolonu da olmalı
- [x] ürünler'e kategoriler eklenmeli, örnek 10122 çamaşır vb.
- [x] stok sayım kağıdı çamaşır/kurutma şeklinde ayırmalı
- [x] teklif üzerinden otomatik rezerve açma
- [x] feat: kampanya detaylarını excel ile iç/dış aktar
- [x] refactor: tekliflerden detay butonu silinebilir, kar komisyon özeti zaten tüm satırların aynılarını gösteriyor.
- [x] style: ürün içe aktarma önizlemesi sağa doğru kaydırmalı olmuş ama küçük ekranlarda zor olur, alt tarafa sticky scroll bar lazım.
- [x] style: mobilde responsive ui araştırması yap, belki excel gibi olmak yerine başka alternatif productive vardır.
- [x] ürün eklerken, seçme box'ta kategori ekleyebilme
- [x] style: excel komisyon butonları oranlar solda, limitler sağda olsun
- [x] feat: add shell script for auto podman setup?
- [x] tüm sayfalarda en yukarıdaki sidebar button, ürün ara input box sticky olması gerekiyor, aşağı scroll ederken kesinlikle yukarıda olması lazım ki hızlıca side bar kullanılabilsin, productive olsun.
- [x] rezervasyonlar için bildirim özelliği, en mantıklısı bildirimler sekmesi yapmak çünkü popup ile productivity bozulur, en mantıklısı yeni bir bildirimler sağ sidebar açarız, süre geçince oraya düşer.
- [x] sayım takviminde kasım/ekim tıklanınca ay seçme ekranı gelsin.
- [x] Sayım takvim seçiminde pek iyi değil, daha kaliteli bir alternatif veya daha düzgün seçme olmalı.
- [x] ürünlere tekliften tıklanınca popup ile düzenleme, detay açılabilsin?
- [x] tekliflerde satır başı komisyon detayı gösteriyor, onları altta kısaca ghost text olarak gösterebiliriz.
