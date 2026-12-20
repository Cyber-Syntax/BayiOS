# Teklif düzenleme ekranında çift ödeme senaryosu ve üretkenlik

**Status: accepted — ilk aşama uygulandı; satış ödeme türü takibi ikinci aşamada**

## Bağlam

`offers/new` ve teklif düzenleme ekranları; müşteri bilgisi, ürün arama, sepet, ödeme ve indirimler, POS hedefleri, manuel toplamlar, kampanya önizlemesi, senaryo özeti ve taksit karşılaştırmasını tek uzun formda gösteriyor. Teklif hazırlarken sık kullanılan işler birbirinden ayrışmıyor; nadir kullanılan fiyat alanları da ana akışla aynı görsel ağırlıkta.

Mevcut veri ve hesaplama davranışları:

- Teklif satırı nakit ve kart birim fiyatlarını, teklif de nakit ve kart toplamlarını taşır.
- Teklifte tek bir `payment_type` ve buna bağlı tek komisyon snapshot'ı bulunur.
- Taksit karşılaştırması nakit senaryosunu ve uygun kart seçeneklerini hesaplayabilir. Senaryo özeti nakit ve kart satış/kâr değerlerini karşılaştırır; kart kârı seçilen taksit komisyonuna bağlıdır.
- Teklif detayındaki kâr özeti kayıtlı teklifin seçilmiş ödeme tipi ve komisyon snapshot'ı üzerinden hesaplanır.

İlk aşamanın hedefi, çalışanların teklifi hazırlarken iki satış seçeneğinin hesabını aynı düzenleme formunda görüp kağıda not alabilmesidir. Nakit kârı komisyonsuz hesaplanır; kart kârı seçilmiş banka, kanal, taksit ve kart tipi için mevcut komisyon çözümlemesine göre gösterilir. Satış gerçekleşince hangi ödeme tipiyle satıldığını kaydetmek sonraki aşamadır. Var olan sunucu hesaplamaları korunmalı; komisyon ve finansal kurallar tarayıcıda yeniden uygulanmamalıdır.

## Karar

1. İlk aşamada mevcut teklif oluşturma/düzenleme formu (ürün eklemeden kayıt adımına kadar olan ekran) prototipin görsel hiyerarşisine göre düzenlensin. Yeni liste, ara ekran veya butona basınca açılan ayrı bir akış eklenmesin. BayiOS'ta “Yeni teklif” bu formu açar; aynı form mevcut teklif düzenlemesinde de kullanılır.
2. Ürün ekleme ve sepet ana iş olarak öne çıksın. Müşteri bilgileri kompakt kalsın; adet, kampanya, hediye ve fiyat düzenlemesi ürün satırında kolay erişilsin. Ödeme ve indirimler görünür olsun; POS hedefleri, manuel toplam ve ek hakediş gibi seyrek kullanılan alanlar gerektiğinde açılabilsin. Mevcut HTMX/Alpine davranışları ve mobil uyum korunsun.
3. Aynı teklif formunda nakit ve kart toplamları ile iki ödeme seçeneğinin kâr/zararı yan yana gösterilsin. Nakit senaryosu nakit fiyat/indirimleriyle, komisyonsuz hesaplanır. Kart senaryosu kullanıcının seçtiği banka, kanal, taksit ve kart tipi bağlamındaki komisyonla hesaplanır. Kart komisyon bağlamı anlaşılır biçimde görünür olsun.
4. Hesaplamalar sunucu tarafındaki mevcut teklif karşılaştırma ve finansal kurallardan beslensin. Salt CSS yeterli değilse gerekli en küçük template/HTMX veya application veri bağlama değişikliğine izin verilir; mevcut komisyon kuralları ve formüller değiştirilmez.
5. İlk aşamada çalışan iki seçeneği ekrandan görüp kağıda not alır. Teklifin kaydedilmesi ve satış anındaki ödeme tipinin kaydı mevcut davranışta kalır. İlk aşama çift teklif kaydı, satışın ödeme tipini izleme veya teklif detay/çıktı tasarımını içermez.
6. İkinci aşama ayrı bir karardır: kayıtlı teklifte iki senaryonun birlikte gösterilmesi ve satış gerçekleştiğinde hangisinin kullanıldığının kaydedilmesi. Bu aşama ilk aşama tamamlanınca ele alınır.
7. Düzenleme ekranı masaüstünde iki sütun kullanır. Sol akışta müşteri, sepet, ödeme/indirim, kampanya önizlemesi, taksit seçenekleri, ek hakediş ve POS toplam hesaplayıcısı; sağ sütunda teklif özeti, manuel toplamlar ve sepet toplamları yer alır. Telefon ve dar tablette tek sütuna geçilir.
8. Teklif özeti, manuel toplamlar ve sepet toplamları ayrı ayrı açılıp kapanabilir; ilk görünümde açıktır. Nakit/kart tutarları belirgin gösterilir, gereksiz satış alt başlığı ve ödeme ikonu kullanılmaz. Para simgesi tutarın sağındadır.
9. Ek hakediş taksit seçeneklerinden sonra gelir ve varsayılan kapalıdır. POS toplam hesaplayıcısı ek hakedişin hemen altındadır ve varsayılan kapalı kalır. Banka ekleme yalnız Ayarlar alanında yapılır; teklif formunda banka adı/ekleme kontrolü gösterilmez.
10. Kaydet/Vazgeç eylemleri tüm ekran genişliklerinde alt yapışkan işlem çubuğundadır. Sepet satırı silme eylemi kompakt × kontrolüdür; standart buton padding'i bu kontrolün boyutunu etkilemez.

## Uygulama planı

1. `offers/form.html`, `offers/_comparison.html`, `offers/_scenario_summary.html`, `offers/_basket_totals.html` ve `/offers/compare` sözleşmesini izleyerek nakit özetini ve seçilen kart seçeneğinin finansal özetini formda birlikte sunmak için mevcut verinin yeterli olduğunu doğrula.
2. Jinja form alanlarını sık kullanılan iş sırasına göre yeniden düzenle; CSS'i `app.css` içinde güncelle. Ürün araması, kampanya seçimi, hesap tetikleyicileri, banka/taksit seçimi, form alan adları ve kayıt post'u korunmalı.
3. Nakit kâr/zararını komisyonsuz nakit senaryosundan; kart kâr/zararını seçili banka, kanal, taksit ve kart tipiyle çözümlenmiş komisyon seçeneğinden göster. Yeni komisyon oranı veya varsayılan kart seçeneği uydurma.
4. Gerekli çift senaryo verisi mevcut fragment'ta yoksa, mevcut application hesaplamasını kullanan en küçük HTMX/template veri aktarımını ekle. Yeni iş kuralı veya client-side kâr/komisyon hesabı ekleme.
5. Ortak formu masaüstü ve mobilde gözden geçir: ürün/kampanya ekleme, fiyat/indirim güncellemesi, ödeme ve komisyon bağlamı seçimi, iki kâr senaryosu ve teklif kaydı.
6. Kayıtlı teklifte iki senaryoyu kalıcı gösterme ve satış anında fiili ödeme tipini kaydetmeyi ikinci aşama için ayrı ADR/planla ele al. İlk aşamada bu amaçla migration veya satış durumu ekleme.

## Kapsam dışı

- Komisyon kurallarını, taksit limitlerini, banka/kanal eşleşmesini veya kâr formüllerini değiştirmek.
- Nakit/kart için yeni komisyon oranı veya limit alanları eklemek.
- Yeni teklifleri otomatik çoğaltmak, iki teklif kaydetmek veya teklifin kayıtlı ödeme tipini yeniden tanımlamak.
- İlk aşamada teklif detayını ve A5 çıktıyı yeniden tasarlamak.
- İkinci aşamadaki fiili satış ödeme türü takibini veya bunun için migration'ı yapmak.

## Riskler ve sınırlar

- CSS tek başına mevcut veri olmayan iki ayrı kâr/zarar senaryosu üretemez. Böyle bir fark bulunursa mevcut server-side hesaplamayı kullanan sınırlı HTMX/application bağlama çalışması gerekir.
- Kart kârı yalnızca seçilmiş banka/kanal/taksit/kart tipi için gösterilir; bu bağlam açıkça belirtilmelidir.
- İlk aşamadaki form karşılaştırması, teklif detayındaki kayıtlı kâr özeti ve fiili satış ödeme türü aynı şey değildir. Arayüz bu ayrımı açık tutmalıdır.
- Komisyon ve maliyet verileri gerçek işletme verisidir; ADR, ekran görüntüsü, fixture veya örneklere gerçek oran/maliyet eklenmemelidir.

## İkinci aşama

İlk aşama kullanıma alındıktan sonra ayrı karar verilecek konular:

- Kayıtlı teklif ekranında nakit ve kart fiyat/kâr senaryolarının birlikte gösterimi.
- Satış gerçekleştiğinde fiili ödeme türünün kaydedilmesi ve rapor/rezervasyon akışına etkisi.
- Gerekli veri modeli, snapshot ve migration kapsamı.

## Kabul ölçütleri

- Nakit kâr/zararı komisyonsuz nakit senaryosunu; kart kâr/zararı seçili banka/kanal/taksit/kart tipi komisyon seçeneğini yansıtır.
- Nakit ve kart tutar/kâr bilgileri aynı teklif formunda yan yana görülebilir ve dar ekranda yatay taşma olmadan okunur.
- Yeni teklif ve düzenlemede mevcut kampanya, indirim, manuel toplam, komisyon snapshot ve kayıt davranışları korunur.
- İlk aşamada satış ödeme tipi kaydı veya kayıtlı teklif detayındaki çift senaryo eklenmez; bunlar ikinci aşama kapsamıdır.
