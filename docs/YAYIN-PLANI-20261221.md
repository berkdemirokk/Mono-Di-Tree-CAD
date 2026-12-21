# Sartoria · 21 Aralık 2026 yayın planı

Aday dal release/sartoria-kontrol-20261221, başlangıç sürümü 088bf382. Bu çalışmanın kapsamı yerel önizlemedir. Ana dal, imzalı dağıtım, web, mobil mağaza, fiziksel baskı ve üretime geçiş ayrı kararlardır.

## Bugünkü hedef

| Sıra | Tahmini süre | Sonuç ve durma koşulu |
|---|---|---|
| 1 | 15–25 dakika | Uyumlu değişiklikleri birleştirme, otomatik kontroller ve yerel commit. |
| 2 | 30–60 dakika | Temiz bir Windows bilgisayarında kurulum, etkileşimli deneme ve geri açma. Bozulan kaynak veya eksik alan varsa dağıtımı durdur. |
| 3 | 1–2 saat | Bağımsız inceleme ve taslak değişiklik isteği. GitHub testleri aday commit için geçmeli. Depo sahibi birleştirir. |
| 4 | 2–4 saat | Operatör ve cihaz hazırsa ilk kâğıt, yön ve adet denemesi. Fiziksel numune dikimi ayrıca planlanır. |

Süreler mühendislik tahminidir. Bağımlılıklar, yeni hata ve donanım beklemeleri dahil değildir. Aşağıdaki süreler her grubun ilk uygulama ve kontrol turuna aittir. Tüm kapsamın bitiş tarihi henüz belirlenmedi.

## Yöntem

- CLI-Anything ile ortak CAD servislerini çağır. Kesim adetlerini kalıp kaydından al. Çizgi sayısını parça sayısı olarak yorumlama.
- Tersine mühendislikte aynı girdiyi eski ve yeni okuyucuda karşılaştır. Birim, sıra, dönüş, etiket, çıt, kat ve adedi ayrı sınayıp asılları koru.
- Gerçek pencere yolunu otomatik sına. Varsayılan ve zorlanmış Türkçe çalıştırmalar burada aynı dili kullanır. Operatör ve Apple cihaz kabulü ayrıca gereklidir.
- P0 kalıp veya veri doğruluğuna, P1 iş akışına, P2 kullanım ve ticari konulara ilişkindir. Açık risk taşıyan işlevleri üretime açma. Gerekirse orijinalleri koruyup aday yerine son güvenilir sürüme dön.

## 51 başlık

- Kısmi · 10
- Açık · 36
- Dijital kabul · 1
- Kopyada · 2
- Saha bekliyor · 2

### A · Kaynaklar ve birleştirme

Araç ekibi ve depo sahibi · 4–8 saat

Önce 33 klasördeki kaydedilmemiş işleri koru. 54 dalı dosya ve davranış eşdeğerliğine göre sırala.

| Kod | Öncelik | Konu | Durum | Kabul ölçütü |
|---|---|---|---|---|
| K01 | P1 | Ana dal güncel, yerel ekler ayrı | Kısmi Yerel dalda cetvel, pens, C# okuyucu ve CLI birleşti. Web, eski üreticiler ve uzak ana dal ayrı. | Birleşmiş sayılan her paketin hedef commit'i ve aynı sürümde çalışan testleri kayıtlı olmalı. |
| K02 | P0 | İkinci Windows kökü ortak geçmiş taşımıyor | Açık | Her farklı özellik için koru, eşdeğer, uyarlanacak veya bırakılacak kararı ve karşılaştırma testi bulunmalı. Toplu kopyada yeni iş kaybolabilir. |
| K03 | P0 | 33 çalışma klasöründe commit dışı dosyalar | Açık | 459 kaynak gözlemini dosya ve davranış bazında tekilleştir. Kaybolabilecek kayıtlar ile yeni iş ayrılmış olmalı. |
| K04 | P1 | 54 uzak dalda içerik incelemesi gerekiyor | Açık | Her dalın ortak atadan değişen dosyalarını işlevsel eşdeğerlerinde sınayın. Otomatik olarak eksik veya birleştirilecek özellik saymayın. |
| K05 | P1 | Eski araştırmalar ve 33 test dosyası | Açık | Ortak kaynakta mevcut testleri ayırıp geri kalan davranışları güncel API ile ölçün. Eski başarılara dayanmayın. |
| K06 | P1 | Eski model kataloğu ve araçlar | Açık | Her eski araç aynı örnekle güncel karşılığında sınanmalı. Sayılar ürünün etkin model sayısına toplanmamalı. |
| K37 | P1 | Komut aracı henüz taşınabilir paket değil | Kısmi Aynı bilgisayarda temiz arşivden kurulum ve dokuz test geçti. İkinci Windows ortamı açık. | Temiz Windows ortamında kurulum, bağımlılık doğrulama, sürüm uyumu ve altı test tekrarlanmalı. |
| K38 | P0 | Eşleştirmenin kanıt sınırı | Kısmi Kayıtsız eşleşme, değişmiş özet ve eksik kayıt ayrıldı. Ters yüz ve bağımsız beden kanıtı açık. | Kayıtsız örnek yalnız geometri sonucu vermeli. Kaynakta değişiklik, ters yüz veya farklı bedende kesin eşleşme ve üretim onayı oluşmamalı. |

### B · Ölçü ve kalıp doğruluğu

Kalıp motoru ve kalıpçı · 2–5 iş günü

Önce kat, işaret ve adet verisini koru. Aynı beden bazında yönlü dikiş ve kapalı kontur sonuçlarını karşılaştır.

| Kod | Öncelik | Konu | Durum | Kabul ölçütü |
|---|---|---|---|---|
| K07 | P0 | DXF çizgileri doğru, üretim alanları boş | Kısmi 19 DXF ve JSON çifti denetlendi. Kalıp alanlarının TCAD içine yazılması açık. | Geri açılan projede 122 şablonu, 187 adedi, yönleri ve işaretleri kaynakla tek tek eşleştir. Bilinmeyen alan kesim onayı almamalı. |
| K08 | P0 | Kumaş katı ve eş kopya kimliği | Kısmi Kat ve adetler kaynak JSON ile karşılaştırıldı. Arka orta ve pervaz kararının gerçek karşılığı ile TCAD kalıcılığı açık. | Kat kenarı, kat üzerinde sıfır pay kararı, aynalı çift ve tek kat seçimi parça kimliğiyle taşınmalı. Arka orta ve pervazlar modelin kendi tarifine göre kontrol edilmeli. |
| K11 | P0 | İşaretler olmadan açık proje kalabilir | Açık | İşlem tümüyle geri dönmeli veya eksik proje açıkça kısıtlanmalı. Nokta ve iplik bağlantıları aç–kaydet turunda korunmalı. |
| K13 | P0 | Windows, 2.3.1 denetim raporunu reddediyor | Kısmi Windows ve CLI ortak okuyucuda 2.3.1 destekliyor. Tüm aktif çizim değişikliklerine bağlı sonuç yenilemesi açık. | Windows’ta sürümlü okuyucu eklenmeli. Beden, revizyon, kaynak ve çizim değişikliğinde ilgili sonuç geçerliliğini kaybetmeli. |
| K14 | P0 | Pens kolu parçanın dışına çıkabiliyor | Dijital kabul İki yönde ekleme, seri, kaydetme ve açma sınandı. Dar ve geniş girinti reddedildi. Düz kutu ve uygun dar pens kabul edildi. | İki kolun tamamı sınırla kesişim açısından ekleme, kayıt, açma ve seri sırasında kontrol edilmeli. Dar ve geniş girinti reddedilmeli, düz kutu geçmeli. |
| K16 | P0 | Kenara özel dikiş payı önizleme düzeyinde | Açık | NET ile CUT bağlantısı kalıcı olmalı. Her kenarın gerçek payı, kat, köşe ve çıtlar tekrar ölçülmeli. Paylı kaynağa ikinci kez pay verilmemeli. |
| K17 | P0 | Kat kapanışı ve yönlü dikiş eşlemesi | Açık | Yönlü NET eşlerinde her aralıktaki fark, planlı yedirme ve kapanış ayrı ölçülmeli. Görsel köşe işareti ile fiziksel V ayrılmalı. |
| K18 | P0 | Seride her bedenin ayrı ölçü güvencesi | Açık | Her hedef bedende EUR satırı, bolluk, iplik, kapalı pens, çevre, kol ve yan eşleşmeleri ölçülmeli. Özellikle 46→48 ayrı denenmeli. |
| K24 | P0 | Manşet seçimi farklı bedenlere kopyalanıyor | Kopyada Aynı modelin farklı bedenlerindeki ayrı manşet seçimi korunuyor. Asıl üreticiye kurulum ve yeniden açma açık. | İstek açılıp yeniden üretildiğinde her bedende manşet seçimi, ölçü ve parça listesi ilk istekle aynı olmalı. |
| K25 | P0 | BazKoru tanımadığı kontrole geçti diyebilir | Kopyada Tanınmayan kontrol engellendi. Sekiz arşivde 19 ölçü, 7 veya 9 aralık ve iki geri okuma sınandı. Canlı üreticiye kurulum ve son kontrol açık. | Yeni veya kanıtsız bir kimlik eklenince sonuç açık kalmalı. Olumlu her satırın kendine ait ölçü, eşik ve doğrulanmış kanıtı bulunmalı. |
| K26 | P1 | Kol tepesinden sonra hareket kaydı | Açık | Son K03 üzerindeki pazu ve dirsek yeniden ölçülmeli. Eski değer yalnız kaynak bilgisi olarak saklanmalı. |
| K28 | P0 | KatDenge ayrı bir üretim yolu | Açık | Özelleştirilmiş baz korunmalı. Altı kapanış, karşı çıtlar ve iki büzgü bölgesi nihai PDF ve DXF ile doğrulanmalı. |
| K31 | P0 | ÖN yazısı tüm kol tiplerinde denetlenmiyor | Açık | Her gerekli kolda gerçek yazı çizgileri NET içinde kalmalı, pens veya çıta değmemeli. Kolsuz modelde kol yaratılmamalı. |
| K32 | P0 | Üretici ve bağımsız denetim ayrı | Açık | Model, revizyon ve bedenle bağlı NET, CUT, seri, kumaş, yöntem ve gerçek WearCAD kayıtları ortak şemayla okunmalı. Eksikler açık kalmalı. |
| K35 | P0 | Dikiş karşılaştırması ortak onay yerine geçemez | Açık | Aynı yönlü yollar, kapanış evresi, birim, yedirme ve modelin kendi toleransı üzerinden iki motorun sonuçları karşılaştırılmalı. |

### C · Dosya geçişi ve çıktı

CAD ve atölye · 3–8 iş günü

Dönüşümü bağımsız kopyalarda test et. Gerçek çıktıdan önce yön ve ölçeği ölç.

| Kod | Öncelik | Konu | Durum | Kabul ölçütü |
|---|---|---|---|---|
| K09 | P0 | Beş eski TCAD dosyası açılmıyor | Açık | Aslına dokunmayan sürüm tanıma ve dönüşüm denemesi yapılmalı. Desteklenmeyen içerik kaybolmadan listelenmeli. |
| K10 | P1 | RUL ve öznitelikli INSERT | Açık | Aynı testte doğru beden sırası, nokta kimliği, çarpan, metin kodlaması ve kayıpsız geri açma gösterilmeli. Belirsiz kural uygulanmamalı. |
| K12 | P1 | WearCAD ve AAMA/ASTM turu eksik | Açık | Aynı örnek için orijinal, yeniden okunan ve gerçek WearCAD çıktısını model, seri, birim, yön, işaret ve geometrisiyle karşılaştır. |
| K15 | P1 | Kapalı eğri ve dönüşümler | Açık | Kapalı karışık konturun kontrol noktaları ve eğri türleri kaydetme, aynalama ve yeniden açma sonrasında ölçülü olarak korunmalı. |
| K19 | P0 | Adetli pastal ve gerçek kumaş kısıtları | Açık | Her kesim kopyası için beden, iplik, yüz, kat, adet, açı, kumaş sınırı, kusur bölgesi ve gerçek çakışma kontrolü tekrarlanabilir olmalı. |
| K45 | P0 | HPGL ve inceleme katmanlarının kapsamı | Açık | Asimetrik örnekle yön, gerçek ölçü, işaret ve adet yeniden okunmalı. İç işaret ile kesim çizgisi hedefte açıkça ayrılmalı. |
| K46 | P0 | Cetvel düzeltmesi ve fiziksel ölçek | Kısmi Kopuk cetvel ve uç işaretleri için sayısal koruma var. Kâğıt ölçeği ve titreme incelemesi açık. | İki eksen, yön, bitişik cetvel ve yazı fiziksel çıktıda ölçülmeli. Aynı test dosyasıyla dijital sapma ve cihaz etkisi ayrı tutulmalı. |

### D · Fotoğraf, seri ve web

Üretici ve web ekibi · 3–8 iş günü

Tarif, ölçü ve görünmeyen ayrıntıları aynı kaynakla eşleştir. Tek Çizim ve Atölye kataloglarını karşılaştır.

| Kod | Öncelik | Konu | Durum | Kabul ölçütü |
|---|---|---|---|---|
| K20 | P1 | Fotoğraf isteği çizime dönüşmüyor | Açık | Her görünür detayın kaynağı, ölçü tanımı ve düzenlenebilir parçası bulunmalı. Örtülü arka veya yan çizgi varsayım olarak kalmalı. |
| K27 | P1 | İki seri kataloğu farklı | Açık | Tek omuz 38 isteği doğru motoru seçmeli. Komut, yetenek ve beden listesi aynı kaynaktan okunmalı. |
| K29 | P1 | Genel fotoğraftan kalıp kapsamı | Açık | Parça listesi, her görünür detay, ölçü uçları ve bilinmeyenler ayrı tutulmalı. Benzer model bulunan tasarımdan bağımsız denetlenmeli. |
| K30 | P1 | Fotoğraf yeniden açıldığında seçim kaybolabiliyor | Açık | İlk görsel, eşleştirme yöntemi ve tasarımın kimliği tekrar açıldığında denetlenmeli. Eksik kaynağa sessizce başka görsel atanmamalı. |
| K33 | P1 | Web ile Windows farklı proje yapıları kullanıyor | Açık | Bir test modeli web–Windows–web turunda aynı parça kimliğini, mm birimini, NET, CUT, işaret, beden ve adetleri korumalı. |
| K34 | P1 | Sohbet aracı ile ekrandaki üretim kapsamı farklı | Açık | Araç bazında desteklenen model ve bedenler görünmeli. Doğal dil girdisi farklı bir model veya varsayılan bedene dönüşmemeli. |
| K36 | P1 | Web’in yerel ve canlı sürüm ilişkisi açık | Açık | İlgili dağıtımın kaynak kimliği ve aynı örnekteki ölçü, geri açma, A4 denetimleri eşlenmeli. |

### E · Windows ve Apple kullanıcı akışı

Arayüz ekibi ve operatör · 3–7 iş günü

Önce yanlış modele işlem uygulama riskini kapat. Gerçek platform ve erişilebilirlik sonuçlarını sürüme bağla.

| Kod | Öncelik | Konu | Durum | Kabul ölçütü |
|---|---|---|---|---|
| K21 | P1 | Komutla gerçek parça düzenleme | Açık | Ölçü değişikliğinin hangi kenara etki ettiği, önizleme, geri alma ve proje geçmişiyle sınanmalı. |
| K22 | P2 | Başlangıç ekranı ve sesli komut | Açık | Araç konumu ve desteklenen işlemler görünür olmalı. Türkçe dikte ve klavyeyle baştan sona kullanım denenmeli. |
| K23 | P1 | Büyük çizim ve kurtarma davranışı | Kısmi Büyük kontur performansı ayrıca denendi. Uzun operatör oturumunda bellek ve kurtarma kontrolü açık. | Ölçülü büyük bir gerçek projeyle sürükleme, iptal, kayıt, geri alma ve kurtarma sırasında gecikme, bellek ve kaynak bütünlüğü kayıt altına alınmalı. |
| K39 | P0 | Önceki model yeni pastala taşınabilir | Açık | Etekten sonra önlük isteyen bir komut etek yerleşimini değiştirmemeli. Kaynak uyuşmazlığı çizimden önce gösterilmeli. |
| K40 | P1 | Görüntüleyici ve düzenleyici dosya kapsamı farklı | Açık | Windows–Apple–Windows turunda parça kimliği, birim, yön ve desteklenen alanlar korunmalı. Diğerleri okunur biçimde gösterilmeli. |
| K41 | P1 | Mobilde parametrik modeller sınırlı | Açık | Her cihazda desteklenen işlevler ayrı listelenmeli. Parametrik modelde değişen ölçü son geometriden kontrol edilmeli. |
| K42 | P0 | Mobil pastal ve kumaş yönü | Açık | Her kopyada yön, kenar, aralık, adet ve çakışma sınanmalı. Tamamen doğrulanmayan yerleşim numune olarak kalmalı. |
| K43 | P1 | Yazdır komutunda hedef belirsiz | Açık | Dosya üretimi, PDF paylaşımı ve sistem yazdırması ayırt edilmeli. Hedef belirsizliğinde çıktı türü seçilebilmeli. |
| K44 | P1 | Cihaz ve erişilebilirlik doğrulaması | Saha bekliyor | iPad tam test, macOS derleme ve dosya turu, iPhone ve iPad dokunma, VoiceOver, paylaşım ve ölçek sonuçları sürüme bağlanmalı. |
| K49 | P1 | Gerçek kullanıcı kabulü | Kısmi Penceresiz iki denetim turu geçti. Gerçek operatör, donanım, klavye ve ekran ölçeği kabulü açık. | Yeni kullanıcı gözetimsiz olarak örnek açma, çizim, düzeltme, kaydetme ve ölçekli çıktı akışını tamamlayabilmeli. Sorunlar sürümle kayıtlı olmalı. |

### F · Saha ve dağıtım

Atölye ve ürün sahibi · 1–3 iş günü ve dış beklemeler

Baskı, kumaş, cihaz ve operatör doğrulaması ayrı kayda bağlanmalı. Mağaza ve makine süreleri dış bağımlılıktır.

| Kod | Öncelik | Konu | Durum | Kabul ölçütü |
|---|---|---|---|---|
| K47 | P0 | Makine simülasyonu ile saha arasında boşluk | Saha bekliyor | Hedef cihaz için kalibrasyon, sınırlar, durdurma, tekrar gönderim ve kayıt denetimi kontrollü saha deneyinde kanıtlanmalı. |
| K48 | P0 | ALD1 ve ALDO1’in denetim açıkları farklı | Açık | Kapanmayan her kontrol aynı modelin doğru revizyonuyla ölçülmeli. Ald1 sonucu aldo1’e taşınmamalı. Her modelin fiziksel provası ayrı kayıt gerektirir. |
| K50 | P1 | Kurulum ve sürüm dağıtımı | Kısmi Yerel paketleme yolu var. İmza, yükleyici, güncelleme, geri alma ve temiz makine kabulü açık. | Temiz kurulum, güncelleme, veri koruma, geri alma ve kaldırma gerçek hedef ortamda sınanmalı. |
| K51 | P2 | Ticari lisans ve destek | Açık | Ticari dağıtım hedefleniyorsa paket hakkı, lisans devamlılığı, çevrimdışı davranış ve destek kanalları tanımlanıp sınanmalı. |

## Yayın kararı

Ana dala doğrudan gönderim yapılmaz. Aday dalın CI sonuçları ve bağımsız inceleme geçtikten sonra depo sahibi birleştirme, sürüm etiketi ve dağıtımı yönetir. Test ve numune sürümü üretim izni vermez.
