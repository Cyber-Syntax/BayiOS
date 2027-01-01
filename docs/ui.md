# BayiOS UI/UX Sözleşmesi

**Durum:** Tek geçerli UI/UX sözleşmesi · **Sürüm:** 2.2 · **Tarih:** 26.11.2026 · **Kapsam:** Yalnız arayüz, görsel dil, yerleşim, bileşen davranışı ve responsive kurallar. İş kuralları [prd.md](./prd.md), mimari [plan.md](./plan.md) ve [ui-redesign-plan.md](./ui-redesign-plan.md) içindedir.

Bu belge, BayiOS arayüzünde görsel veya etkileşimle ilgili her kararın tek kaynağıdır. PRD'deki ekran anlatımları işlevsel gereksinimi tanımlar; yerleşim, bileşen, renk, tipografi, kırılım ve etkileşim için bu belge esastır. Çelişki halinde işlev için PRD, arayüz için bu belge geçerlidir.

## 1. İlkeler

- **Telefon = hızlı bakma.** Ürün bul, fiyat/stok/özellik oku, teklif için fiyat ver.
- **Laptop = yönetme.** Kampanya, komisyon, içe/dışa aktarma, toplu işlem, A5 çıktı.
- **Sakin ve profesyonel.** Satışa indirgenmemiş, ferah, operasyon odaklı bir arayüz. Gereksiz renk, gölge ve süsleme yok.
- **Tek bilgi mimarisi.** Telefon ve laptop aynı kavramları, aynı sırayla kullanır; yalnız yoğunluk ve yerleşim değişir.
- **Renk tek başına anlam taşımaz.** Her durum metinle birlikte gösterilir.
- **Hover'a bağlı bilgi yok.** Her bilgi ve eylem dokunma/klavye ile erişilebilir.
- **Bir ekranda bir birincil eylem.** Tehlike eylemleri ikincil konumda ve iki aşamalı onaylıdır.
- **Türkçe arayüz.** Tüm kullanıcı metinleri Türkçe, cümle düzeninde ve tutarlı terimlerle yazılır.
- **Desteklenmeyen özellik gösterilmez.** Python tarafında karşılığı olmayan WhatsApp paylaşımı, barkod, kamera, hızlı teslim, rol/yetki gibi öğeler için sahte buton veya “yakında” vaadi konmaz.

## 2. Görsel dil

### 2.1 Renk

| Token | Değer | Kullanım |
| --- | --- | --- |
| --bg | #f7f7f4 | Sayfa zemini |
| --surface | #ffffff | Kart, tablo, modal yüzeyi |
| --surface-2 | #fcfcfb | İkincil yüzey, tablo başlığı |
| --surface-3 | #f1f1ec | Hover, pasif dolgu |
| --ink | #1c1c19 | Ana metin |
| --ink-strong | #111110 | Başlık, fiyat |
| --muted | #6f6f63 | Yardımcı metin |
| --border | #e4e4dc | İnce kenar |
| --border-strong | #cfcfc4 | Kontrol kenarı |
| --accent | #1f2a5a | Birincil buton, aktif menü, bağlantı |
| --accent-hover | #17204a | Birincil hover |
| --accent-soft | #e9ebf5 | Seçili/aktif yumuşak zemin |
| --success | #047857 | Başarı, pozitif stok |
| --success-soft | #ecfdf5 | Başarı rozeti zemini |
| --warning | #b45309 | Uyarı, düşük stok |
| --warning-soft | #fffbeb | Uyarı rozeti zemini |
| --danger | #be123c | Tehlike, negatif stok |
| --danger-soft | #fff1f2 | Tehlike rozeti zemini |
| --info | #1d4ed8 | Bilgi, Oliz vurgusu |
| --info-soft | #eff6ff | Bilgi rozeti zemini |

- Birincil vurgu lacivert/indigo ailesindendir; parlak mavi yalnız bilgi ve Oliz fiyatı için kullanılır.
- Zemin sıcak nötrdür; soğuk gri büyük yüzeyler kullanılmaz.
- Kontrast: gövde metni en az 4.5:1, büyük başlık en az 3:1.

### 2.2 Tipografi

- **Arayüz:** Inter (self-host, latin + latin-ext).
- **Sayı/ID:** JetBrains Mono (self-host, latin + latin-ext), tabular-nums.
- **Ölçek:** h1 24px/1.2, h2 20px/1.25, h3 16px/1.3, gövde 14px/1.5, yardımcı 12px/1.4, mikro 11px/1.3.
- **Ağırlık:** 400 gövde, 500 etiket, 600 başlık, 700 fiyat/vurgu.
- **Fiyat:** Her zaman tek satırda, binlik ayraç nokta, iki ondalık ve TL son ekiyle: 38.199,00 TL. Kırılmaz.
- **Uzun metin:** Yalnız kelime sınırında sarılır; kelime karakter karakter bölünmez. ID ve fiyatlar sarılmaz.
- Telefon gövde metni 14px'in altına inmez.

### 2.3 Boşluk, yarıçap, gölge

- **Boşluk:** 4px tabanlı; 4, 8, 12, 16, 20, 24, 32, 40.
- **Yarıçap:** kontrol 10px, kart 14px, büyük kart 16px, modal 18px, rozet 999px.
- **Gölge:** kartlarda 0 1px 2px rgba(20,20,19,.04); yapışkan çubuklarda 0 -8px 24px rgba(20,20,19,.06); modalda 0 20px 50px rgba(20,20,19,.18).
- **Kenar:** 1px --border; seçili öğe kalın renkli kenar veya accent-soft zemin alır, tamamen dolu mavi kullanılmaz.

### 2.4 İkonlar

- Tek tip çizgi ikon seti; 1.8px stroke, 20px varsayılan, 16px küçük, 24px büyük.
- İkonlar base.html içindeki SVG sprite'tan gelir; ikon fontu veya CDN yoktur.
- İkon tek başına anlam taşımaz; yanında etiket bulunur. Yalnız ikon kullanılan yerde aria-label ve title zorunludur.
- Navigasyon ikonları: home, products, campaigns, offers, reservations, stock, commissions, settings.

### 2.5 Hareket

- Geçişler 150–200ms ease; modal ve alt sayfa 220ms.
- reduced-motion tercihinde geçişler kapanır, içerik anında görünür.
- Otomatik oynayan animasyon, parallax veya döngüsel hareket yoktur.

## 3. Uygulama kabuğu

### 3.1 Genel yerleşim

- Masaüstünde sol menü + üst çubuk + içerik.
- Sol menü ve üst çubuk sticky; sol menü kendi içinde kaydırılır ve viewport yüksekliğini aşmaz.
- İçerik azami 1440px genişlikte ortalanır; okuma kolonları 72ch'yi geçmez.
- Sayfa gövdesi yatay kaymaz. Yalnızca işaretli tablo kapları yatay kaydırılır.

### 3.2 Üst çubuk

- Sol: menü/marka; mobilde yalnız kompakt marka.
- Orta: global ürün arama; her ekranda görünür ve sticky. Arama /products?q= adresine gider.
- Sağ: sayfaya özgü kısayol yoksa boş; gereksiz ikon konmaz.
- Yükseklik: mobil 60px, laptop 64px. Altında 1px kenar.
- Yazdırmada gizlenir.

### 3.3 Masaüstü sol menü

- 1024–1279px: 72px genişlik, yalnız ikon; her öğe title ve aria-label taşır. Aktif öğe accent zemin.
- ≥1280px: 248px genişlik, ikon + etiket. Aktif öğe accent zemin ve aria-current="page".
- Menü öğeleri: Ana Sayfa, Ürünler, Kampanyalar, Teklifler, Rezervasyonlar, Stok/Sayım, Komisyonlar, Ayarlar.
- Menü altında bayi kimliği veya hedef/progress gibi backend'i olmayan bloklar gösterilmez.
- Menü kendi içinde kaydırılır; alt öğeler erişilebilir kalır.

### 3.4 Telefon alt sekme çubuğu

- <1024px'de görünür; 5 öğe: Ana Sayfa, Ürünler, Teklifler, Rezerveler, Daha fazla. Mobil sekmede ve rezervasyon başlığında kısa ad "Rezerveler" kullanılır; masaüstü menüde "Rezervasyonlar" kalır.
- Yükseklik 60px + safe-area; sticky/fixed, içerik altında boşluk bırakır.
- Aktif öğe accent renk ve aria-current="page".
- “Daha fazla” alttan açılan sayfa: Kampanyalar, Stok/Sayım, Komisyonlar, Ayarlar; her öğe ikon + etiket.
- Odaklı ekranlarda (teklif formu, sayım oturumu) alt sekme gizlenir; yerine sticky eylem çubuğu gelir.
- Toplu işlem çubuğu ve sticky eylem çubuğu alt sekmenin altında kalmaz; üstüne dizilir.
- Yazdırmada gizlenir.

### 3.5 İçerik ve sayfa başlığı

- İçerik padding: mobil 16px, tablet 24px, laptop 32px.
- Sayfa başlığı: üstte küçük bağlam/eyebrow, h1, tek satır açıklama; sağda eylemler.
- Mobilde başlık ve açıklama tam genişlik; eylemler alt satıra geçer, birincil eylem önde kalır.
- Sayfa başlığı ile ilk kart arasında 16–24px boşluk.

### 3.6 Geri bildirim ve flash

- Başarı/hata/uyarı bildirimi içerik akışının en üstünde, sayfa başlığından önce görünür.
- Her bildirim ikon + başlık + açıklama taşır; yalnız renkle anlatılmaz.
- Bildirim kapatılabilir; otomatik kaybolmaz (kritik işlem sonucu kullanıcı tarafından okunmalıdır).
- HTMX sonrası odak ve aria-live bölgesi korunur.

## 4. Kırılımlar ve responsive kurallar

| Genişlik | Navigasyon | İçerik | Ürün listesi |
| --- | --- | --- | --- |
| < 600px | Alt sekme | Tek sütun, 16px | Kart |
| 600–1023px | Alt sekme | Tek/iki sütun, 20px | Kart |
| 1024–1279px | İkon rail 72px | Tablo, 24px | Tablo |
| ≥ 1280px | Tam sidebar 248px | Tablo, 32px, iki sütun | Tablo |

- Telefonda tablolar kart görünümüne dönüşür; her hücre data-label ile etiketlenir.
- Fiyat ve stok değerleri tek satırda kalır; tarih gerekirse iki satıra ayrılır.
- Dokunma hedefleri en az 44px; laptopta 36–40px kabul edilir.
- Modal ve alt sayfalar küçük ekranda taşmaz; içerik dikey kaydırılır.
- Yatay kaydırma yalnızca data-table-scroll kaplarında ve komisyon matrisi gibi zorunlu geniş tablolarda olur.

## 5. Bileşenler

### 5.1 Butonlar

- **Birincil:** accent zemin, beyaz metin; ekranın ana eylemi. Bir ekranda en fazla bir tane.
- **İkincil:** yüzey zemin, 1px kenar; yardımcı eylem.
- **Sessiz (ghost):** kenarsız, hover'da surface-3; tablo içi eylemler.
- **Tehlike:** danger; yalnız silme/iptal. Tehlike eylemi telefonda “Diğer işlemler” altında durur.
- **Boyut:** varsayılan 40px, küçük 32px, mobil 44px. Metin tek satır, ikon + etiket.
- **Devre dışı:** opacity .45, pointer-events none, aria-disabled.
- **Yükleniyor:** metin “Kaydediliyor…” olur, buton disabled; ikinci gönderim engellenir.

### 5.2 Formlar

- Her alanın görünür etiketi vardır; placeholder etiket yerine geçmez.
- Zorunlu alan * ile işaretlenir; yardım metni alanın altında 12px muted.
- Kontrol yüksekliği 40px laptop, 44px telefon; odak halkası 2px accent, offset 2px.
- Hata: alan kenarı danger, altında danger metin; hata özeti formun üstünde.
- Sayı alanlarında inputmode="decimal" veya "numeric"; para alanlarında tr_money formatı korunur.
- Teklif para alanları `type=text` + `inputmode=decimal`; Türkçe binlik `.` ve kuruş `,` kabul edilir (örn. `4.914,98`). `4 914,98`, `4914.98` ve `₺`/`TL` sonekli giriş kabul edilmez. Yüzde alanları `type=number` kalabilir.
- Select'lerde ilk seçenek “—” veya “Tümü” olarak açıkça yazılır.
- Form grupları mobilde tek sütun, laptopta en fazla iki/üç sütun.

### 5.3 Segment, sekme ve filtre çipleri

- Segment kontrol: 2–4 seçenek, eşit genişlik, seçili olan accent-soft + accent metin.
- Sekmeler: alt çizgi veya dolgu; aktif sekme aria-selected taşır.
- Filtre çipleri: yatay kaydırılabilir; seçili çip accent, diğerleri yüzey + kenar.
- Filtre uygulandığında “Temizle” eylemi görünür.

### 5.4 Rozetler

- Pill biçiminde, 11–12px, ikon + metin.
- Renkler: success, warning, danger, info, neutral.
- Stok: “Stok: 3”, “Stok yok”, negatifse “Stok düzeltmesi gerekli”.
- Durum: “Taslak”, “Müşteriye sunuldu”, “Kabul edildi”, “Süresi geçti”, “Arşivde”.
- **Sert kural:** Serbest metin taşıyan rozetler satır kırar. Global `white-space: nowrap` kullanılmaz; tüm rozetlerde `max-width: 100%` ve `overflow-wrap: anywhere` vardır. Uzun kampanya/hediye/ürün adı yatay kaydırma üretmez.
- Kısa durum rozetleri (Yeni, Güncellenecek, Değişiklik yok, Hatalı, Atlanacak) tek satırdır; kategori/ürün türü gibi serbest metinler rozet değil düz metin olarak gösterilir.
- Teklif satırında kampanya adı rozet değildir; tek satır, ellipsis metin olarak gösterilir. Rozet yalnız kısa durum/etiket bilgisinde kullanılır.
- Flex/grid çocuklarında `min-width: 0`; uzun metin, select veya badge kartı ekran dışına taşıramaz.

### 5.5 Kartlar ve KPI

- Kart: surface, 1px border, 14–16px yarıçap, 16–20px padding, gölgesiz/çok hafif gölge.
- KPI kartı: ikon + etiket, büyük sayı (24–28px mono), altında tek satır bağlam.
- Kart başlığı 16px/600; sağ üstte tek ikincil eylem.
- Kart içinde kart kullanılmaz; bölümler ayırıcı çizgiyle ayrılır.

### 5.6 Tablolar

- 13px, satır yüksekliği 44–52px; başlık 11–12px uppercase muted.
- Başlık sticky; işlem kolonu sağa sabit; seçili satır accent kenar + hafif accent-soft.
- Sayısal kolonlar sağa hizalı, mono; metin kolonları sola.
- İlk kolon seçim checkbox'ı; checkbox 18px, satırın boş alanına tıklama seçimi değiştirir.
- Satır hover'ı yalnız masaüstünde; hover'a bağlı eylem yok.
- Boş sonuç: tablo gövdesinde tek hücre, ikon + açıklama + eylem.
- Geniş tablo kabı data-table-scroll ile işaretlenir; altında her zaman görünür scrollbar ve “Yatay kaydır” ipucu bulunur.
- **Liste tabloları (<1024px):** her satır kart görünümüne dönüşür; surface zemin, 1px kenar, 14px yarıçap ve hafif gölge kullanılır. Alanlar küçük uppercase etiketleriyle gösterilir; seçili ürün accent kenarlıkla işaretlenir.
- **Ürün detay geçmişleri:** <768px'de dikey kart satırları; 768–1023px'de gerçek tablo. Teknik özellikler mobilde grup başlıkları altında özellik/değer çiftleridir.
- Gerçekten iki boyutlu veriler (komisyon oran matrisi gibi) mobilde yatay kaydırılabilir kalır; teknik özellikler ve detay geçmişleri yatay kaydırmaz.

### 5.7 Sayfalama

- Sol: “Toplam N ürün”.
- Sağ: önceki/sonraki, sayfa numaraları, “Sayfaya git” input'u.
- Mobilde sayfa numaraları yerine kompakt “1 / 5” ve önceki/sonraki.
- Filtreler sayfa değişiminde korunur.

### 5.8 Modal ve alt sayfa

- Laptopta ortada, en fazla 560px; telefonda alttan açılan panel, üst köşe 20px.
- Başlık + kapatma, gövde, sticky footer (Vazgeç / birincil eylem).
- Mobilde alt eylemler yan yana ve eşit genişliktedir; Vazgeç solda, birincil sağda. Alt alta yığılmaz.
- Uzun içerik dikey kaydırılır; modal ekran dışına taşmaz.
- Escape kapatır; backdrop'a tıklama kapatır; odak modal içinde kalır.
- İki aşamalı silmede 1. adım uyarı, 2. adım açık teyit butonu; ikinci onay olmadan silme yok.
- Yazdırmada gizlenir.

### 5.9 Akordeon ve kapalı bölümler

- Uzun içerik (özellikler, teknik özellikler, geçmişler, koşullar, iç bilgiler) varsayılan kapalıdır.
- Başlıkta adet yazar: “Teknik özellikler (24)”.
- 48px dokunma yüksekliği, sağda chevron; açıkken chevron döner.
- İç bilgiler (maliyet, kâr, scraper) ayrı ve görsel olarak farklı bir akordeondadır; ilk ekranda açık gelmez.
- Yazdırmada kapalı bölümler basılmaz; yalnız açık bölümler.

### 5.10 Yapışkan çubuklar

- Toplu işlem çubuğu: seçim varken alt sticky; **kapalıyken yalnızca “N ürün seçildi” ve üç noktalı “Toplu işlemler”** görünür.
- Açıldığında “Tümünü seç”, “Seçimi temizle”, kategori atama, arşivleme ve iki onaylı silme aynı panelde yer alır.
- Çubuk yatay kaymaz; eylemler alt alta/iki sütun düzeninde sığar.
- Bar ekranın altına sabittir; alt sekme varsa onun üstünde durur, yoksa `env(safe-area-inset-bottom)` kadar yukarıdan boşluk bırakır.
- Bar açıldığında liste sonuna dinamik boşluk eklenir; son içerik barın arkasında kalmaz. Seçim yoksa bar tamamen gizlenir.
- Sticky eylem çubuğu: odaklı formlarda Vazgeç / Kaydet; alt sekmenin üstünde.
- Her iki çubuk da yazdırmada gizlenir.

**Uygulama notu — yapışkan toplu işlem çubuğu (29 Kasım 2026)**

Bu ekranda iki hata yapıldı; tekrar etmemek için doğru desen burada sabitlendi:

1. **HTML özniteliği içinde çift tırnak:** Alpine `x-data="..."` çift tırnakla açılırken içindeki `document.querySelector(...)` ifadesinde çift tırnak kullanılması özniteliği erken kapatıyordu. Bu yüzden Alpine başlamıyor, satır boşluğuna tıklayınca seçim çalışmıyordu. Kural: `x-data` içinde iç içe çift tırnak kullanma; seçiciyi tek tırnakla yaz (`tr[data-product-id='${id}']`) veya DOM sorgusunu helper'a taşı. HTML parser + JS syntax regresyon testi korunmalı.
2. **Sabit çubukta implicit grid kolonu:** `.bulk-bar.bulk-bar-sticky` yalnız `display:grid` idi; implicit kolon `max-content` genişliğine kaçıyor, `.bulk-bar-actions` 1128 px bar içinde ~254 px'e sıkışıyordu. Kategori select'i küçülemediği için “Kategori Ata” alt satıra kayıyor veya taşıyordu. Kural: sabit çubukta `grid-template-columns: minmax(0, 1fr)` açıkça verilir.
3. **`min-width: auto` ve `overflow-x` ile gizleme:** Flex/grid çocuklarında `min-width:0` yoksa select/buton min-content genişliğinin altına inmez; mobilde `overflow-x:auto` eklemek taşmayı gizlemez, çubuk içinde ikinci bir scrollbar üretir. Kural: her flex/grid çocuğuna `min-width:0`, kategori satırına `display:grid; grid-template-columns: minmax(0, 1fr) auto`, select'e `width:100%; min-width:0; max-width:100%` verilir; mobilde yatay scrollbar kullanılmaz.

Doğrulama: 320, 360, 390 ve 1440 px'de toplu işlem paneli açıkken `document.documentElement.scrollWidth === window.innerWidth` olmalı; kategori select'i ile “Kategori Ata” aynı satırda, iki eylem butonu kendi hücresini doldurmalı. Bu kontrol UI değişikliğinden sonra tekrarlanır.

### 5.11 Ürün seçimi

- Bağımsız ürün listesi ekranı yoktur.
- Arama kutusu yazdıkça sonuçları getirir; her sonuçta “Ekle” bulunur.
- Ekle, ürünü satır olarak forma ekler; aynı ürün aynı ilişki türüyle tekrar eklenmez. Ürün farklı rollerle (şart + fayda) ikinci kez eklenebilir.
- Sonuç yoksa “Eşleşen ürün bulunamadı” metni ve arama temizleme eylemi gösterilir.
- Mobilde sonuçlar kompakt kart; laptopta 4 kolonlu tablo.

### 5.12 Fiyat gösterimi

- Normal fiyat ekranın en büyük metnidir (28–34px mono). Oliz/Web fiyatı ikincil satırdadır.
- Oliz indirim tutarı, Oliz/Web fiyatının yanında “Oliz indirimi: 10.000,00 TL” biçiminde ikincil satırda gösterilir; yalnız iki fiyat da tanımlıysa ve fark pozitifse görünür. Tutar mono, iki ondalık ve TL soneklidir; normal fiyatın görsel hiyerarşisini geçmez, rengi tek başına anlam taşımaz.
- Bayi nakit/kart taban fiyatları ayrı kompakt bloklarda gösterilir.
- Fiyat yoksa “—” gösterilir; sıfır fiyat “0,00 TL” olarak gösterilir.
- Kart ve nakit toplamları ayrı; manuel toplam varsa “manuel” etiketi taşır.

### 5.13 Liste ekranı başlığı ve filtre deseni

- Başlık: yalnız h1 ve altında küçük sayı (“12 ürün”, “4 teklif”, “3 rezervasyon”). Pazarlama eyebrow'ı, uzun açıklama veya “fiyat, stok ve kategori yönetimi” gibi tekrar metin yoktur.
- Mobilde birincil eylem (Yeni Ürün/Teklif/Rezervasyon/Kampanya/Sayım) başlığın sağında durur; içe/dışa aktarma ve A5 gibi ikincil eylemler üç noktalı menüye taşınır. Masaüstünde ikincil eylemler görünür kalır.
- Telefonda başlık bloğu ("Ürünler" + ürün sayısı) ile birincil eylem ve üç noktalı menü tek satırdadır; 360–430 px aralığında eylemler alt satıra düşmez, başlık gerekirse kısalır.
- Filtre paneli tek ve incedir: birinci satır arama + “Ara”; ikinci satır filtreler yan yana. Mobilde filtreler ikişerli satırlara sarar, alt alta büyük kontroller oluşmaz.
- Filtre çubuğu yatay kaymaz; “Temizle” aynı filtre satırında sağda kalır.
- Tablo altındaki “Toplam N …” satırı her listede korunur. HTMX ile liste yenilendiğinde başlıktaki toplam, “Temizle” görünürlüğü ve dışa aktarma/A5 bağlantıları geçerli filtrelerle eşitlenir.
- Bu desen ürünler, teklifler, rezervasyonlar, kampanyalar, komisyonlar, stok/sayım ve ayarlar listelerinde aynıdır.

## 6. Ekranlar

### 6.1 Ana Sayfa

- Amaç: “Bugün ne yapmam gerekiyor?” ve “Nereye gitmem lazım?” sorularına tek bakışta cevap.
- Üstte yalnız günün tarihi; “Merhaba/günün özeti” başlığı ve açıklama yoktur.
- Hemen altında hızlı işlemler: Yeni Teklif, Yeni Rezervasyon, Stok Sayımı, Ürün Ekle. Başlık dışında açıklama/ghost text yoktur.
- Sonra hatırlatmalar; gecikmiş kırmızı, yaklaşan amber; satıra dokunma rezervasyonu açar.
- Hatırlatmaların altında 4 KPI: Açık Teklif, Açık Rezervasyon, Gecikmiş Hatırlatma, Aktif Kampanya.
- En sonda son teklifler ve son rezervasyonlar.
- Modül kartları yoktur; navigasyon zaten yan/alt sekmelerdedir.
- Telefon sırası: tarih → hızlı işlemler → hatırlatmalar → KPI → son teklifler → son rezervasyonlar.
- Laptop: tarih + hızlı işlemler üstte; altta solda hatırlatmalar + KPI, sağda son teklifler + son rezervasyonlar.
- Veri yoksa boş durum metni; sahte sayı gösterilmez.

### 6.2 Ürünler (liste)

- Başlık: “Ürünler” ve altında yalnız ürün sayısı; uzun açıklama yok.
- Eylemler: Yeni Ürün (birincil), İçe Aktar, Dışa Aktar (CSV/Excel).
- Arama/filtre çubuğu sticky: arama kutusu + Ara, durum filtresi, kategori filtresi, hızlı fiyat/stok filtreleri, sayfa boyutu (25–350) ve Temizle.
- Telefonda (<600 px) filtre satırı varsayılan kapalıdır; yalnız arama kutusu + "Ara" görünür. Filtreler başlıktaki üç noktalı menünün ilk maddesi **Filtreler** ile açılır/kapanır ve menü kapanır. Filtre etkinken üç noktalı düğmede küçük bir nokta görünür. ≥600 px'te filtre satırı açık kalır.
- Hızlı fiyat filtresi “Son Fiyat: Tümü / Son 7 Gün / Son 30 Gün / En Son Değişenler”; stok filtresi “Stok: Tümü / Stokta / Stok yok / Negatif”. “Son Fiyat Değişimi” sütun başlığı sıralamayı artan/azalan döndürür (aria-sort); sıralama ve filtreler arama, sayfalama, detay bağlantıları ve dışa aktarmada korunur.
- Sayfa boyutu seçicisi filtre satırının sonunda, görünür “Sayfa boyutu” etiketiyle durur; varsayılan 25, seçenekler 25/50/100/150/200/250/350'dir. Seçim değişince liste 1. sayfaya döner; arama, durum ve kategori korunur. 1000 satır 300 ms arama hedefini aştığı için üst sınır 350'dir; 350 üzeri istekler 350'ye kırpılır. 761–1359 px'te ürün araç çubuğu iki satıra iner: arama üstte, filtreler ve sayfa boyutu altta; tek satır yalnız ≥1360 px'te kullanılır.
- Arama HTMX ile tabloyu yeniler ve URL'yi korur.
- HTMX aramasında başlıktaki ürün sayısı ve "Temizle" bağlantısı da güncellenir; toplu işlem çubuğu güncel filtreleri taşır (eski filtreye dönmez).
- Liste bağlamı (`q`, `status`, `category_id`, `page`, `limit`) ürün detay bağlantılarına `return_to` olarak taşınır. Detaydaki geri bağlantısı, düzenleme, arşiv ve iki onaylı silme ile toplu kategori/arşiv/silme ve hızlı stok dönüşleri aynı filtreli listeye döner. `return_to` yalnız `/products` yolu ve bu beş parametreyle doğrulanır; şema/netloc/fragment, bilinmeyen parametreler ve geçersiz `page`/`limit`/`category_id`/`status` değerleri yok sayılır.
- Laptop tablosu: seçim, Ürün Adı + ID, Kategori, Normal Fiyat, Oliz, Fiziksel Stok, Son Fiyat Değişimi, İşlem.
- Telefon kartı: ürün adı + ID; kategori rozeti (etiketsiz, adın altında) ve hemen yanında stok rozeti; normal ve Oliz fiyatı; stok güncelle + detay. “Son fiyat değişimi” yalnız masaüstünde; mobilde ekstra “Kategori/Fiziksel Stok/İşlem” sütun etiketleri gösterilmez. Kategorisi olmayan üründe “—” gizlenir, stok rozeti kalır.
- Arşivdeki ürün soluk + “Arşivde” rozeti.
- Arama, durum/kategori filtresi veya sayfa boyutu değişince satır seçimi temizlenir; önceki sonuç kümesindeki seçim yeni listeye taşınmaz.
- Toplu seçim çubuğu yukarıdaki kurallara uyar. Kategori seçimi + "Kategori Ata" aynı grupta; "Arşivle" ve "Arşivden Çıkar" aynı grupta; kalıcı "Sil" ayrı tehlike grubundadır. Mobil ve masaüstünde aynı sıra korunur, büyük ekranda eylemler aşağı kaymaz.
- Boş sonuç ve arama eşleşmemesi ayrı metinlerle bildirilir.

### 6.3 Ürün detayı

- Sıra: geri bağlantısı, başlık + kategori/arşiv rozetleri, **katlanabilir “Fiyat ve stok”**, **katlanabilir “Aktif Kampanyalar”**, diğer kapalı bölümler.
- Başlık meta: yalnız güncel scraper ID ikincil metin olarak; kayıt numarası ve kategori grubu burada gösterilmez, “İç Bilgiler” bölümünde yer alır.
- Fiyat hero'su: **normal fiyat en büyük metin**; Oliz/Web fiyatı ve varsa Oliz indirim tutarı ikincil satırda; nakit/kart taban ayrı kompakt bloklarda; stok ve açık rezervasyon ayrı dikey bilgi listesinde. Aynı veri iki yerde tekrarlanmaz.
- Oliz indirim tutarı normal fiyattan Oliz fiyatı çıkarılarak gösterilir; Oliz fiyatı yoksa veya fark pozitif değilse satır hiç görünmez. Dar ekranda indirim satırı kendi satırına geçebilir; tutar ve fiyat metni bölünmez.
- Birincil eylemler: “Teklife Ekle”, “Rezervasyon Aç”. İkincil: Düzenle, Arşivle/Arşivden Çıkar, Sil (Diğer işlemler altında). Ayrı “Stok Güncelle” ve “Fiyatları Güncelle” butonları yoktur; stok ve bayi taban fiyatları düzenleme formundadır.
- Aktif kampanyalar: ad, geçerlilik, durum, indirim/hediye, hediye var/yok bayi senaryosu; mobilde tek sütun. Bölüm başlığından açılıp kapanır; kampanya yoksa kapalı başlar. Bölümde tek “Kampanyalar” bağlantısı bulunur; başlık veya buton tekrar edilmez. Satır bazlı indirim varsa rozet ve fiyat o indirimi kullanır; yoksa kampanya genelindeki oran/senaryo gösterilir.
- “Fiyat ve stok” bölümü varsayılan açık; aktif kampanyalar varsa açık, yoksa kapalı başlar. Tüm detay bölümleri başlıktan açılıp kapanabilir.
- “Fiyat ve stok” tek dış karttır; içinde ayrı fiyat ve stok kartları yoktur. Aktif kampanyalar açıklama/buton olmadan satır listesidir; kampanya kartları dış kart içinde ayrı kutu değildir.
- Kapalı bölümler: Ürün özellikleri (N), Teknik özellikler (N), Bayi fiyat geçmişi, Fiyat geçmişi, Stok hareketleri, İç bilgiler.
- Teknik özellikler: masaüstünde tablo; mobilde grup başlıkları altında özellik/değer çiftleri. Uzun adlar satır kırar; tüm satırlar korunur.
- Fiyat/stok geçmişi: masaüstünde tablo; mobilde (<768px) dikey kart satırları. Tüm alanlar korunur; kayıt yoksa sade boş durum. Fiyat geçmişi en son uygulanan kayıt üstte olacak şekilde sıralanır; gösterilen tarih fiyatın kaynakta geçerli olduğu zamandır, kaydın yazıldığı zaman değildir.
- Fiyat geçmişi etiketleri Türkçedir: Normal Fiyat, Oliz / İndirimli Fiyat, Alış Maliyeti; kaynak için Manuel, CSV İçe Aktarma, Scraper İçe Aktarma, Diğer. DB/API değerleri İngilizce kalır; bilinmeyen değerler ham hâliyle gösterilir.
- Stok hareket notları Türkçedir. Eski İngilizce kayıtlar ("Stock update from …", "Initial import from …") yalnız görüntülemede "Stok güncellemesi: …" / "İlk içe aktarma: …" olarak çevrilir; yeni kayıtlar doğrudan Türkçe yazılır, DB kaydı değişmez.
- İç bilgiler: alış maliyeti, kâr marjı, scraper ID/tür/kaynak/tarih. İlk ekranda görünmez; uzun ID ve bağlantılar taşmaz.
- **Mobil (<768px):** “Teklife Ekle” ve “Rezervasyon Aç” alt sabit aksiyon alanındadır; diğer eylemler “Diğer işlemler” menüsünde kalır. İçerik için alt boşluk ve safe-area ayrılır.
- **Masaüstü (≥768px):** mevcut aksiyon düzeni ve iki sütunlu hero korunur.
- Modallar: düzenleme mobilde tam ekrana yakın; stok ve bayi fiyatı aynı düzenleme formunun bölümleridir. Formlar tek sütun; gövde kayar; alt eylemler yan yana ve görünür kalır. İki aşamalı silme korunur.
- Düzenleme modalı masaüstünde 560px genişliktedir ve dört bölüm başlığı taşır: “Ürün” (ad, scraper ID, kategori), “Fiyatlar” (normal, Oliz, alış), “Bayi Fiyatı” (nakit/kart taban, bayi notu), “Stok” (fiziksel stok). Gövde kayarken Vazgeç/Kaydet çubuğu modalın alt kenarına sabitlenir; içerik çubuğun altında görünmez.
- Ürün düzenleme modalında kategori, nakit/kart taban fiyatı, bayi notu, scraper ID ve fiziksel stok alanları bulunur; kategori ana verisi Ayarlar’dadır.
- Ürün detayındaki “Düzenle” ve teklif detayından açılan ürün modalı aynı `products/_edit_modal.html` formunu kullanır. Form alanı, doğrulaması ve düzeni için tek kaynak bu ortak parçadır; değişiklik iki ekranda da otomatik görünmelidir. Teklif modalı şu an tek kullanım yeridir; diğer ekranlara eklenmesi bu kuralı değiştirmez.
- Teklif içindeki ürün düzenleme modalında “Ürün Detayını Aç” bağlantısı ürün detayını yeni sekmede açar; teklif ve modal mevcut sekmede korunur.
- Teklif kâr özetinde “Teklif Maliyetlerini Güncelle” eylemi her zaman bulunur ve değişmiş ürün maliyetlerini yalnızca kullanıcı seçtiğinde teklif snapshot'larına uygular. Eksik maliyet varsa uyarı metni ayrıca gösterilir; ikinci bir maliyet güncelleme butonu olmaz.
- Aktif kampanya satırında “Kampanyayı aç” eylemi indirim/hediye bilgi satırının sağındadır; mobilde “Aç” olarak kısalır.
- “Fiyat ve stok” ile kampanya satırlarının üst/alt boşlukları aynı ritimdedir; iç içe kart yoktur.

### 6.4 Kampanyalar

- Liste: arama, tip, durum ve tarih filtresi; kart/tablo; sayfalama.
- Telefonda filtre satırı ⋯ → **Filtreler** ile açılır; "Yeni Kampanya" ve ⋯ başlığın sağındadır. Tarih girişleri "Başlangıç" / "Bitiş" yer tutucularıyla filtre panelinde görünür.
- Satır/kart: ad, tip, geçerlilik, durum, indirim/hediye özeti, ürün sayısı.
- Mobil kampanya kartı: 1. satır ad + durum; 2. satır tip + geçerlilik; 3. satır indirim/hediye + ürün sayısı; altta tek eylem. Açıklama mobil listede gizlenir, ad en fazla 2 satır.
- Detay: sürüm geçmişi, ürün ilişkileri, hediye senaryosu, kaynak bilgisi, Koşullar (kapalı), içe/dışa aktarma.
- Form: ad, tip, tarihler, açıklama, fiyat tabanı, indirim türü/değeri, hediye, çalışan notu, ürün ilişkileri.
- Formda **Toplu ürün yapıştır**: ilişki türü (Şart/Fayda/Hediye/İlgili), isteğe bağlı gerekli adet, satır indirimi (yüzde/sabit/özel), taban fiyat ve uygulama seçimi + çok satırlı ürün ID kutusu. Seçilen satır indirimi partideki tüm ürünlere uygulanır. Her satır bir ürün ID'sidir; önizlemede eşleşen, bulunamayan, tekrar eden ve zaten listede olanlar gösterilir; onayla eklenir.
- Ürün satırında ve arama sonucunda ürün ID'si görünür. Tek yapıştırma 2.000 ID, kampanya 2.000 ürün ilişkisiyle sınırlıdır.
- Telefonda düzenleme uyarı notu; laptop öncelikli. Toplu yapıştırma bloğu telefonda tek sütuna iner; önizleme yatay kaydırmaz.

### 6.5 Teklifler

- Liste: arama, durum/tarih filtresi, tablo (laptop) / kart (telefon); Ürünler tek sütun.
- Başlıkta **Fizibilite** bağlantısı; tarih/durum filtresi, günlük/aylık gruplama, Excel ve A4 yatay yazdır/PDF görünümü. Rapor yalnızca Bayios verisini yansıtır.
- Telefonda (<600 px) filtre satırı kapalıdır; başlıktaki ⋯ → **Filtreler** açar/kapatır, filtre etkinken ⋯ üzerinde nokta görünür. "Yeni Teklif" ve ⋯ başlığın sağındadır.
- Tarih filtresi “Tüm Tarihler / Bugün / Son 7 Gün / Son 30 Gün / Bu Ay / Özel Aralık” seçenekleridir. “Özel Aralık” seçilince iki tarih girişi görünür (Flatpickr, YYYY-MM-DD sunulur); diğer seçeneklerde gizlidir. Seçilen tarih aralığı sayfalama, Excel/JSON dışa aktarma ve A5 liste bağlantısına taşınır.
- Mobil teklif kartı: 1. satır teklif no + müşteri + durum; 2. satır ürün özeti (tek satır, ellipsis); 3. satır tarih · ödeme · toplam; altta aksiyonlar. Gereksiz sütun etiketleri gösterilmez.
- Teklif düzenleme formu masaüstünde iki sütunludur: solda müşteri/sepet/ödeme ve yardımcı bölümler; sağda teklif özeti, manuel toplamlar ve sepet toplamları bulunur. Telefon ve dar tablette tek sütuna iner.
- Müşteri bölümünde yalnız ad ve not; telefon alanı gösterilmez, düzenlemede mevcut değer gizli alanla korunur. Müşteri açıklama metni yoktur.
- Ürün ekleme sepetin içindedir; arama en fazla 3 sonuç gösterir. Sonuçta kampanya rozeti yoktur; “Ekle” her zaman görünür.
- Ödeme ve indirimler sol akışta açılır-kapanır tek bölümdür. Kart seçilince banka/kanal/taksit komisyon alanları görünür; banka ekleme Ayarlar'dan yapılır.
- Sepet ve teklif özeti ilk görünümde açıktır. Teklif özeti sağ sütunda nakit ve kredi kartı tutar/kâr senaryolarını gösterir; tekrar eden satış alt başlığı ve ödeme ikonu kullanılmaz. Tutar koyu, kalın yazılır ve sağında ₺ simgesi bulunur.
- Sağ sütun sırası: **Teklif Özeti → Toplamı elle belirle → Sepet toplamları**. Üç bölüm açılıp kapanabilir ve ilk görünümde açıktır. Manuel nakit/kart toplamları teklif özetinin hemen altındadır.
- Kampanya önizlemesi ve Taksit Seçenekleri sol akışta kapalıdır. Bunların altında **Ek Hakediş (TL)** ve notu ayrı, kapalı bir bölüm olarak gelir; hemen ardından kapalı POS toplam hesaplayıcısı bulunur. Ek hakediş tutarı %100 kazanç olarak kâra eklenir, bayi hakediş payıyla çarpılmaz.
- Taksit seçenekleri masaüstünde seçilebilir satırlar, telefonda yatay taşmayan kartlar olarak gösterilir. Seçim yapıldığında bölüm otomatik kapanır.
- Sepet toplamlarında etiket ve değer “Normal Toplam: 82.998,00 TL” biçimindedir; bitişik/etiketsiz metin üretilmez.
- Uzun kampanya adları badge içinde satır kırar; mobilde sağa taşmaz.
- Tablolar kart içine gömülü değil, bölümün kendisidir; ekstra çerçeve/gölge yoktur.
- Satır: ürün, miktar, kampanya, hediye, normal/Oliz/kampanya fiyatı, maliyet, nakit/kart birim fiyatı.
- Teklif düzenleyicide Vazgeç / Teklif Oluştur veya Kaydet eylemleri ekran altındaki yapışkan çubukta kalır; telefonda nakit/kart toplamı da çubukta gösterilir.
- Sepet satırında adet için kompakt artır/azalt kontrolü, silme için küçük ve erişilebilir × eylemi bulunur. × kontrolünün dokunma/odak davranışı korunur.
- Detay: toplamlar, kâr/komisyon kartı, durum geçmişi, A5, rezervasyon/teslim eylemleri, silme (iki onay). Mobilde kâr/komisyon ve teklif satırları tablo değil karttır. Teklif satırları masaüstünde de yatay kaydırmaz; tüm kolonlar kapsayıcıya sığar.
- Teklif detayında **Teklif Maliyetlerini Güncelle** her durumda görünür; maliyeti eksik satır varsa ayrıca uyarı metni gösterilir, ayrı bir “Eksik Maliyeti Güncelle” butonu bulunmaz.
- **Teslim Et (Hızlı Sat)** bir modal açar: stok yeterliyse onay ister; stok yetersizse eksik ürünleri ve mevcut stoğu gösterip zorunlu stok gerekçesi ister.
- Teklif satırlarındaki ürün adları, ürün kaydı hâlâ mevcutsa ürün detayına bağlantıdır; silinmiş ürün adı düz metin kalır.
- Telefonda “fiyat verme” odaklı akış; iç kâr/komisyon ilk ekranda değil, kapalı “İç bilgiler” bölümünde.

### 6.6 Rezervasyonlar

- Liste: müşteri araması, durum filtresi, tarih filtresi (Bugün / son 7 gün / son 30 gün / bu ay / özel aralık), sayfalama; masaüstü tablo, telefon kart.
- Telefonda filtre satırı ⋯ → **Filtreler** ile açılır; "Yeni Rezervasyon" ve ⋯ başlığın sağındadır. Telefon başlığı kısa **"Rezerveler"**, ≥600 px'te **"Rezervasyonlar"** yazar.
- Tarih filtresi “Tüm Tarihler / Bugün / Son 7 Gün / Son 30 Gün / Bu Ay / Özel Aralık” seçenekleridir; “Özel Aralık” iki Flatpickr tarih girişi açar. Seçilen aralık sayfalama, Excel/JSON dışa aktarma ve A5 liste çıktısında uygulanır; mevcut durum filtresi korunur.
- Kart/satır: no, müşteri, tarih, hatırlatma, özet durum, açık/toplam miktar, ürünler.
- Mobil rezervasyon kartı: 1. satır no + müşteri + durum; 2. satır ürün özeti; 3. satır tarih + hatırlatma + açık/toplam; altta eylem.
- Yeni: müşteri adı (zorunlu), tarih, not; ardından **“Rezerve Ürünler”** bölümü. Ürün arama bu bölümün içindedir, en fazla 3 sonuç gösterir; sepet/ödeme/indirim alanı yoktur.
- Detay: 5 metrik özet (durum, toplam, teslim, iptal, açık), dikey ürün satırı kartları, teslim/iptal/miktar/satır ekleme, teslim iadesi, iptal geri alma, hareket ve erteleme geçmişi (kapalı).
- Teslim edilmiş satır varsa “İade Al / Geri Aç” modalı; modalda satır seçimi ve iade adedi bulunur. İptal edilmiş satırda “İptali Geri Al” butonu görünür; stok hareketi oluşturmaz.
- “Rezervasyonu Sil” iki onaylıdır; teslim edilmiş miktarı olan rezervasyon silinemez ve Türkçe hata gösterilir.
- Telefonda teslim/iptal büyük butonlar; laptopta tablo + satır işlem paneli.
- A5 depo/bayi kopyası; liste çıktısında ürünler ve gri başlık.

### 6.7 Komisyonlar

- Liste: dönemler, durum, tarih aralığı; yeni dönem kopyalama; içe/dışa aktarma.
- Dönem listesinde filtre çubuğu yoktur; "Yeni Dönem" ve ⋯ telefonda başlığın sağında, tek satırdadır.
- Detay: kanal sekmeleri (POS, Ödero, Chippin), oran matrisi, kategori limitleri, banka bazlı limit tablosu, kategori-grup eşlemesi, geçmiş, A5.
- Oran matrisi: satır banka/kanal, sütun taksit; hücrede oran. Tablo bölümün kendisidir; ekstra kart/çerçeve yoktur. Banka kolonu sabittir; telefonda iki boyutlu matris yatay kaydırılabilir.
- Komisyon oranları ve limit tabloları mobilde kart listesidir; yatay kaydırma yoktur. Kart içinde kanal + banka, ürün grubu + bant, taksit + işlem ve oran formu satırları kullanılır.
- Limitler: kategori limitleri (bankadan bağımsız) ve banka/kanal/kart tipi limitleri ayrı ve tam genişlikte bölümlerdir; yan yana sıkıştırılmaz. Etkin üst sınır canlı önizlenir.
- Dönem listesi mobilde dönem + durum, geçerlilik, aksiyonlar olarak kompakt karttır; “kopyalandığı dönem” mobilde gizlenir.
- Telefonda okuma öncelikli; düzenleme mümkün ama laptop önerilir.

### 6.8 Stok / Sayım

- Üstte açık oturumlar ve sayım geçmişi iki iç sekme; açık oturumlar en üstte. Geçmişte tamamlanan ve iptal edilen oturumlar “Tamamlandı / İptal · Geri Alındı” rozetiyle görünür.
- Kategori filtresi ve arama otomatik; “Ara” gerekmez. Fiziksel stok (stokta / stok yok / negatif) ve açık rezervasyon (var / yok) hızlı filtreleri bulunur; seçim değişince sonuçlar otomatik yenilenir ve sayfa 1'e döner. Telefonda filtre satırı ⋯ → **Filtreler** ile açılır; "Yeni Sayım Oturumu" ve ⋯ başlığın sağındadır.
- Stok özeti: ürün, kategori, fiziksel stok, açık rezervasyon, fark. 0 stok “Stok yok”, negatif stok “Stok düzeltmesi gerekli” olarak gösterilir.
- Mobil stok kartı: ürün adı + stok rozeti; kategori + açık rezervasyon; altta tek “Detay” eylemi. Etiketler gizlenir.
- Açık/geçmiş sayım oturumu kartı: no + kategori + durum; başlangıç/kapanma + eylem. Geçmişte başlangıç ve kapatan mobilde gizlenir.
- Yeni sayım modalında “Kategori sayımı / Hızlı sayım” seçilir. Hızlı sayım boş açılır; ürün adı/ID aramasıyla eklenen ürünler sayılır.
- Hızlı sayım sayfası: üstte ürün arama ve sonuç listesi; altta yalnızca eklenen ürünlerin satırları. Aynı ürün “Eklendi” olarak işaretlenir.
- Sayım oturumu: satır bazında sistem stoku, sayılan miktar (büyük input), fark; sticky “Ara Kaydet” ve “Sayımı Kaydet”. “Sayımı Kaydet” yalnızca 0’dan büyük miktarları uygular ve kapatır; 0/boş satırlar değişmez.
- Mobil sayım satırı: üstte ürün adı; altta üç eşit sütunda “Sistem / Sayılan / Fark”. “Uygulandı” mobilde gizlenir; sayılan input tam genişlik ve en az 42px yüksekliğindedir.
- Telefonda sayım girişi büyük dokunma hedefleriyle; laptopta tablo.
- Açık sayım “Sayımı İptal Et” ile stok değiştirmeden kapatılır. Tamamlanmış sayım “Sayımı Geri Al” ile ters kayıtla eski stoklara döner.
- A5 sayım listesi kategori grupları, fiziksel stok, rezervasyon ve elle yazılabilir sayılan sütunuyla basılır; kategori başlıkları açık gri bantla ayrılır. "Tümü / Sadece Stokta / Rezervasyonlu" filtreleri ayrı seçeneklerdir.

### 6.9 Ayarlar

- Bankalar, Kategoriler ve Rezervasyon sekmeleri.
- Bankalar: ad, aktif/pasif, kullanım sayıları; tekli/toplu ekleme, yeniden adlandırma, pasifleştirme, birleştirme, iki onaylı silme, Excel içe/dışa.
- Kategoriler: ad, komisyon grubu, kullanım sayıları; tekli/toplu ekleme, yeniden adlandırma, grup değiştirme, birleştirme, kullanılmayanı silme, Excel içe/dışa.
- Rezervasyon: varsayılan hatırlatma süresi (ay), 1–60, varsayılan 13; yeni rezervasyonlara uygulanır, mevcut kayıtlar değişmez. Son güncelleme bilgisi gösterilir.
- Telefonda kart, laptopta tablo; toplu ekleme önizlemesi.
- Backend'i olmayan bayi profili/maliyet toggle'ı/bildirim toggle'ı yoktur.

### 6.10 İçe/dışa aktarma

- Akış: dosya seç → önizleme → satır/toplu karar → tek transaction.
- Önizleme: yeni/güncellenecek/değişmeyecek/hatalı sayaçları, hatalı satırlar en üstte.
- Ürün önizlemesi laptopta kompakt tablodur: satır, ürün + madde kodu, fiyat, stok, durum/değişiklik ve karar. Alış, taban fiyatlar, aktif kampanya ve ürün detayı satır içindeki “Diğer bilgiler” açılır bölümündedir; tablo yatay kaydırmaz.
- Mobilde ürün önizlemesi kart görünümüne döner; “Bu işlem laptopta daha rahattır” notu ve alt sticky “Onayla” çubuğu bulunur. Kartlar yatay kaydırmaz.
- Onay olmadan veri yazılmaz; sonuç Türkçe özet bandıyla gösterilir.

### 6.11 A5 ve yazdırma

- Üst çubuk, sol menü, alt sekme, sticky çubuklar ve modal backdrop basılmaz.
- Müşteri çıktısında maliyet, iç kâr ve komisyon detayı yoktur.
- Tüm çıktılar A5, 6mm kenar, kompakt 6.2–7pt tablo; rezervasyon listesi/detayı, teklif ve kampanya çıktıları aynı ortak `print-a5.css` ile basılır. Başlık, tarih, sayfa numarası.
- Tablo başlık satırı açık gri (`#E5E7EB`) ve gövde beyazdır; toner tasarrufu için ek dolgu/kart/gölge yoktur. Rezervasyon listesinde `Ürünler` kolonu bulunur.
- Kapalı akordeonlar basılmaz.
- Tarayıcı üstbilgisi/altbilgisi uygulama tarafından kapatılamaz; yazdırma sayfasında “Yazdırma penceresinde ‘Üstbilgi ve altbilgi’ seçeneğini kapatın.” ipucu gösterilir.
- Faz 4'e kadar ekran UI'ı yenilenir, A5 içeriği değişmez.

## 7. İçerik ve dil

- Tüm kullanıcı metinleri Türkçe; cümle düzeni, tutarlı terimler.
- Tarih: 10.11.2026; uzun: 10 Kasım 2026; saat dilimi Europe/Istanbul.
- Para: 38.199,00 TL; yüzde: %10.
- Kısaltma kullanılmaz: “Rez.” yerine “Rezervasyon”, “Tek.” yerine “Teklif”.
- Hata mesajı ne oldu ve ne yapmalı sorusunu yanıtlar; teknik İngilizce metin görünmez.
- Buton metni eylem fiili: “Kaydet”, “Sil”, “Arşivle”, “Rezervasyon Aç”.

## 8. Erişilebilirlik

- Tüm etkileşimli öğeler klavye ile erişilebilir; görünür odak halkası.
- Menü durumu aria-expanded/aria-controls; aktif sayfa aria-current="page".
- Modal açıldığında odak modal içine taşınır; Escape kapatır; kapanınca odak tetikleyiciye döner.
- Form hataları aria-describedby ile alana bağlanır.
- Renk kontrastı WCAG AA; renk tek başına anlam taşımaz.
- Tablo başlıkları th ile; checkbox'larda aria-label.
- reduced-motion desteklenir.
- Dokunma hedefleri en az 44px.

## 9. Performans ve varlıklar

- CDN yok; çalışma zamanı internet bağımlılığı yok.
- Fontlar, HTMX, Alpine, Flatpickr ve ikon sprite'ı yerel vendor klasöründedir; VERSIONS.txt hash'leri güncel tutulur.
- Görsel asset yoksa CSS ile çözülür; büyük arka plan görselleri kullanılmaz.
- İlk yüklemede kritik CSS tek dosyada; JS defer.
- HTMX yalnız kısmi güncelleme, Alpine yalnız yerel durum için.
- Tablolar 5.000 ürünle akıcı kalmalı; gereksiz DOM ve inline stil azaltılır.

## 10. Kapsam dışı

- Kimlik doğrulama, rol/yetki ekranları.
- WhatsApp/SMS paylaşımı, barkod/kamera, hızlı teslim.
- PWA kurulumu, çevrimdışı mod.
- Koyu tema (ayrı faz).
- Backend'i olmayan bildirim merkezi, profil, hedef/progress kartları.
- CDN, Tailwind, Node/CSS build adımı.

## 11. Uygulama ve kabul

Bu sözleşme [ui-redesign-plan.md](./ui-redesign-plan.md) ile fazlara ayrılmıştır. Her fazın kabulü:

- 320/390/768/1024/1280/1440px'de yatay kaydırma yok (zorunlu tablo istisnası hariç).
- Telefonda alt sekme, laptopta rail/sidebar doğru.
- Birincil eylem tek, tehlike eylemleri iki onaylı.
- Tüm fiyatlar tek satırda ve doğru biçimde.
- Klavye ile menü, modal ve form akışı çalışır.
- uv run ruff check src tests ve uv run pytest -q temiz.
- ui.md ile çelişen yeni bir UI kararı eklenmez; değişiklik önce bu dosyaya yazılır.
