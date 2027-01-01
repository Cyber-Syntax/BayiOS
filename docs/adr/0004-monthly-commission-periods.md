# Aylık komisyon dönemleri ve değişmez geçmiş

**Status: accepted** — 18 Kasım 2026 güncellemesi için belge sonuna bakın.

Kredi kartı komisyonları ay bazında değiştiği için komisyon verisi aylık dönemler halinde saklanacak. Her dönem `period_key` (`YYYY-MM`), `valid_from`–`valid_until`, durum ve önceki dönem bağlantısı taşır. Ay başında çalışan yeni dönemi önceki dönemi kopyalayarak açar, oranları ve limitleri günceller, ardından dönemi aktifleştirir. Geçmiş dönemler değiştirilmez.

**Güncelleme (1 Ocak 2027):** Dönem sınırları Europe/Istanbul ayına göredir; dönem ayın ilk günü 00:00'da başlar, son günü 23:59:59.999999'da biter. Eski UTC tabanlı dönem sınırları 0033 migration'ı ile yerel sınırlara taşınır. Böylece aralık dönemi 31.12.2026'da kapanır ve ocak dönemi 01.01.2027'de başlar.

Komisyon matrisi kanal, banka, ürün komisyon grubu, taksit ve Ödero tutar bandı boyutlarında tutulur. POS ve Ödero banka bazlıdır; Chippin bankadan bağımsızdır. Klima ayrı komisyon grubudur; TV diğer ürünlerle aynı komisyon oranını kullanır ancak taksit limiti farklıdır. Etkin taksit üst sınırı kanal, banka/kanal, ürün grubu, kart tipi ve mevcut oran satırlarının minimumudur.

Teklifler seçildikleri andaki komisyon oranını, bayi indirimini, kampanya sürümünü ve fiyat katmanlarını snapshot olarak taşır. Dönem veya oran sonradan değişse de eski teklif değişmez. Tek seferlik komisyon tablosu veya yalnızca güncel tablo yaklaşımı, ay geçişlerinde geçmiş teklifleri ve planlamayı güvenilir biçimde korumadığı için reddedildi.

**Güncelleme (18 Kasım 2026):** Yukarıdaki banka zorunluluğu, TV'nin ayrı oran grubu olması ve limitlerin minimumu kuralı PRD v1.3 §4.8/§5.5 ile değiştirilmiştir. POS ve Ödero oranı bankasız genel olabilir; bankaya özel satır yalnız o bankada genel oranı geçersiz kılar. TV ayrı oran grubu değildir, Diğer oranlarını kullanır. Taksit sınırları kategori bazlı dönem verisidir; banka özel limit, aynı kapsamdaki bankasız genel limitin yerine geçer ve onu yükseltebilir veya düşürebilir. Kategori sınırı ayrıca ve her durumda uygulanır. Chippin'de banka isteğe bağlıdır; sabit bir taksit limiti yoktur, taksit limitleri dönem bazında operatör tarafından banka ve kart tipi bazında ayarlanır (limit satırı yoksa kod bazında üst sınır uygulanmaz). Klima'nın Ödero oranında tutar bandı kullanılmaz.
