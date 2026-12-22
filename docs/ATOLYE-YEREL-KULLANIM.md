# Mono Di Tree CAD · Kalıp Atölyesi

Atölye bilgisayarında `KalipAtolyesi-Kurulum.zip` dosyasını **Tümünü ayıkla** ile çıkartın ve **Kur.cmd** dosyasını açın. Kurucu uygulamayı kullanıcı hesabına kurar. Sonraki açılışlarda Başlat menüsündeki sürüm numaralı **Kalıp Atölyesi** kısayolunu seçin. Eski sürümün kısayolu kendi sürümünü açmaya devam eder.

Başlatıcı önce Windows’un Program Files klasöründeki `PowerShell\7\pwsh.exe` dosyasını arar. Bulamazsa paketi hazırlayan atölyede kayıtlı PowerShell 7 yolu hâlâ mevcutsa onu kullanır. **PowerShell 7 eksik** iletisi çıkarsa atölye yöneticinizden PowerShell 7’yi standart konuma kurmasını isteyin ve **Kur.cmd** dosyasını yeniden açın. Kurucu indirme yapmaz ve betik çalıştırma ilkesini değiştirmez.

Bu yerel sürüm atölyenin çalışma alanını, kaynak dosyalarını, kitapları, Python ve .NET ortamını kullanır. Eksik bir bileşen için iletideki tam yolu kontrol edin. Özgün dosyayı veya klasörü belirtilen konuma geri getirin. Kitap PDF’si buluttaysa önce bilgisayarda çevrimdışı kullanılabilir duruma getirin. Kurucuyu tekrar açtığınızda kaynaklar yeniden denetlenir.

## Windows’ta ilk pastal

1. Bu bilgisayarda KalipAtolyesi klasöründeki TekstilCAD.Studio.exe dosyasını açın. Klasördeki dosyalar birlikte çalışır. CAD’e geçtikten sonra Ctrl+Alt+P ile aynı bedenlere dönebilirsiniz. Pencereyi kapatırsanız yeni bir oturum açılır.
2. Arka planı sade, tek ürünün düz serildiği, kemeri ve iki alt ucu tam görünen bir etek veya pantolon fotoğrafı seçin. Fotoğrafı kutuya da bırakabilirsiniz. Boy bir fotoğraf ölçümü değildir. Kemer dahil bitmiş yan boyu girin.
3. EUR bedeni seçin. Ek bedenler alanına istenirse 38,40 gibi ayrı bedenleri yazın. Kullanılabilir eni, boyu milimetre olarak ve takım adedini girin. Pastal hazırla düğmesine basın. Belirsiz görüntülerde desteklenen ürünü tam gösteren başka bir fotoğraf kullanın.
4. Her bedeni ayrı seçerek paftaları ve 13 kontrolü inceleyin. Tasarım, kumaş yönü, kat, ayna, fermuar tarafı, adet ve gerçek kumaş kontrolü açık kalabilir. Eksik kontrol başarı sayılmaz.
5. **CAD’de aç** ile modelin kalıp şablonlarını düzenleyin. Kumaş üzerindeki kesim kopyalarını görmek için listeden numaralı bir pafta seçip **Paftayı CAD’de aç** düğmesine basın. Seçtiğiniz beden ve malzemenin gerçek yerleşimi milimetre cinsinden açılır. Aynalanmış parçaların yönü, çıtlar, iplik ve kat işaretleri yerindedir.
6. TCAD dosyanızı ayrı bir adla kaydedin. Belgeler klasörü buluta yönlendirilmişse yerel Projects klasörü önerilir.
7. **CAD’de aç** ile açtığınız temel eteğin veya ölçülü pantolonun kalıbını değiştirip **Ctrl+Alt+P** ile dönün. **Düzenlenmiş kalıptan pastal hazırla** seçili beden için yeni bir dosya grubu oluşturur. Güncel kesim çizgileri, çıtlar ve iplik yönü okunur. Kumaş katı, aynalı çiftler, malzeme ve adetler kaynak işle eşleştirilir. Parça veya çıt kimliği eşleştirilemezse program sorunu gösterir.
8. Yeni paftanın PDF, DXF, PLT ve telefon önizlemesini bu sonuçtan açın. **saved.tcad** işlemde kullanılan kalıptır. Paftadaki hedef boy ilk siparişte girilen değerdir. Elle bir değişiklik yaptıktan sonra bitmiş ölçüleri ve kenar paylarını yeniden kontrol edin. Diğer bedenlere aynı değişiklik otomatik taşınmaz.
9. Serbest bir CAD belgesinde genel adetli yerleşim için **Güncel CAD ile pastalı önizle** seçeneğini kullanabilirsiniz. Bu önizlemede kat ve aynalı çiftleri ayrıca düzenlemek gerekir.
10. İlk fotoğrafla yeniden başlamak için **Fotoğraftan yeniden hazırla** düğmesini seçin. Yeni fotoğraf işi kendi PDF, DXF ve PLT dosyalarını oluşturur. CAD’de elle yaptığınız değişiklikler ayrı kaydettiğiniz TCAD dosyasındadır.

### Aynı işlemi komut satırında çalıştırma

Kurulu uygulamanın `Sartoria` klasöründe bu komut, seçilen bedenin fotoğraf işini ve kaydettiğiniz TCAD dosyasını okur. Çıktı için henüz bulunmayan yerel bir klasör seçin.

```powershell
.\cli-anything-sartoria.cmd --json edited-marker "C:\Atolye\Isler\EUR-36" "C:\Atolye\Duzenlemeler\etek-36.tcad" --out "C:\Atolye\Paftalar\etek-36-r02"
```

Başarılı işlemde `marker` yeni dosya listesini ve 13 kontrolü içeren kaydı gösterir. iPhone uygulamasında bu klasörden `edited-marker.json` dosyasını açabilirsiniz. PDF ile incelemek için `telefon.pdf` dosyasını kullanın.

## Seri ölçülerini karşılaştırma

Birden çok beden seçildiğinde her beden kendi satırından çizilir. Çıktı klasöründeki `series.json` dosyasında `sizeEvidence.gradeWalk.steps` seçilen bedenleri küçükten büyüğe karşılaştırır. Örneğin 38 ve 36 seçilirse 36’dan 38’e değişim gösterilir. Arada atlanan bedenler için tahmin eklenmez.

- `waistBodyDeltaMm` ve `hipBodyDeltaMm` vücut çevrelerinin farkıdır. `waistNetDeltaMm` ve `hipNetDeltaMm` pens alımları düşülmüş giysi beli ile NET basen çevresinin farkıdır. Birim mm’dir.
- `parts` altındaki her kenarın başlangıç ve bitiş kayması [x, y] olarak kaynak çiziminde ölçülür. Uzunluk farkı bütün NET kenarı boyunca hesaplanır. Pozitif değer büyümeyi, negatif değer küçülmeyi gösterir.
- Ara eğri noktalarının ve tüm seri kurallarının kabulü ayrıca değerlendirilir. Dosyadaki yerel yolları paylaşmayın. Telefonda inceleme için `telefon.pdf` veya `marker.json` kullanın.

## Malzeme seçimi ve denetim

Önizlemenin altındaki **Tüm paftalar** listesinden bir malzeme seçin. Seri hazırladıysanız üstteki beden seçicisiyle aynı işin diğer bedenlerine geçin. **Büyüt** veya Ctrl+Enter ile seçili paftayı açın. Ctrl ile fare tekerleği ölçeği değiştirir. Esc ile geri dönün. Önizlemede her pafta ekrana sığdırılır. Buradan cetvelle ölçü almayın.

**13 kontrol** penceresi seçilen bedenin bulgularını açar. Kanıt eksikse veya kontrol yapılmadıysa fiziksel üretime geçmeyin. Otomatik etek ve pantolon yolu esnemeyen dokuma numunesi içindir. Malzemenin uzaması ve geri toplaması ölçülmedi. “Ana kumaş” ile “Pantolonluk dokuma” ayrı kaynak tanımlarıdır. Aynı kumaş olduklarını varsaymayın. Sol fermuarın yerini kumaş yüzü belirlendikten sonra işaretleyin.

## Kloş etekte açı ve kumaş katı

Düz serilmiş kloş etek fotoğrafını seçip kemer dahil bitmiş boyu girin. Her bedenin önizlemesinde fotoğraftan önerilen açı dereceyle görünür. Örneğin 2005 fotoğrafında 680 mm boy ve 1500 mm ende EUR 36 ve 38 için öneri 142° çıkar. Derece, modelin toplam kloş açısıdır. Bel ölçüsünü uygulama her beden için kendi tablosundan alır.

Bir takımda ön etek bir kez kumaş katına, arka eteğin iki ayna parçası ve bir kemer açık ene yerleşir. İki paftayı **Paftayı CAD’de aç** ile ayrı inceleyebilirsiniz. İlk kâğıt numunede yan boy ve etek yayını karşılaştırın. Kloşun basende nasıl döküldüğünü kumaş provasında kontrol edin.

## Dantelli bluzun pastalı

Arşivdeki özgün kırmızı bluz fotoğrafını seçin. Beden alanında EUR 36, omuzdan bitmiş boy alanında 700 mm görünür. Uygulama önceki ek bedenleri temizler. Kullanılabilir kumaş enini ve takım sayısını girdikten sonra **Pastal hazırla** düğmesine basın.

Bir takımda 7 şablondan 14 parça çıkar. Dokuma paftalarında 11, dantel paftalarında 3 parça bulunur. Dört T01 bağ verev kesilir. Aynalanan iki S01 kolun içinde `ÖN` yazısı bulunur. Pafta seçiciden iki malzemeyi de inceleyin. Telefonda paylaşılacak önizleme her iki malzemeyi ve denetim sonuçlarını içerir.

## Tek omuz elbisenin pastalı

Özgün tek omuz elbise fotoğrafını seçin. Uygulama EUR 36 ve omuzdan bitmiş boy olarak 1100 mm seçer. Kumaşın kullanılabilir enini kontrol edip **Pastal hazırla** düğmesine basın. Bir takımda 14 şablondan 16 kesim parçası çıkar. Ana kumaş ve astar ayrı paftalardadır.

Kağıtların yazıları her iki paftada da üstten okunur. Numune kesim planında ana kumaşın düzgün yüzü yukarı, astarın düzgün yüzü aşağı bakar. P06-R ve L06-R giyenin sağı, P06-L ve L06-L giyenin soludur. Sol arka ile eşleşen parçayı etiketten kontrol edin. Üst beden ve etekteki drape işaretleri ile astardaki altı teyel üçgeni iç işarettir. Ön izlemede görülen bu işaretleri kesmeyin.

## Dantel kollu ceket ve kloş pantolon

Kayıtlı bordo takım fotoğrafını seçtiğinizde **Takım parçası** alanı açılır. Ceket veya Pantolon seçimi bitmiş boy alanını doldurur. EUR 36 için ceket 620 mm, pantolon kemer üstünden 1120 mm olarak hazırlanır. Bir parçanın pastalını kaydettikten sonra diğerini seçerek ayrı bir iş oluşturabilirsiniz.

Bir ceket için 12 şablondan 21 parça çıkmalıdır. Ana dokuma, desenli dantel ve ince dokuma tela paftalarını ayrı inceleyin. Arka orta ve katlı pervazlar kenara yerleştirilir. Pantolonda 3 şablondan 5 parça çıkar. Fermuar giyenin soluna takılır. İki aynalı kopyadan hangisinin sola geldiğini kumaş yüzünde belirleyin.

## Kayıtlı kalıp

Kayıtlı kalıp düğmesi yerel arşive bağlanmış üç özgün fotoğrafı tanır. Özgün dosyayı seçtiğinizde EUR 36 otomatik gelir. Kumaş eni ve takım sayısı korunur. **Kayıtlı kalıp** düğmesine basın. Bu yolda ürünün kendi kayıtlı boyu kullanılır. Dosyayı yeniden kaydetmek, kırpmak veya mesajlaşma uygulamasında sıkıştırmak eşleşmeyi bozabilir.

Fotoğraf seçildikten sonra aynı dosyanın içeriği değişirse CAD ve pastal işlemi durur. **Dosya seç** ile güncel fotoğrafı tekrar açın ve önizlemedeki modeli kontrol edin.

Tek omuz drapeli elbise ve dantelli bluz tek çalışma olarak açılır. Takım için ceket ile pantolon birlikte hazırlanır. İlgili kalıbı düğmesinden açın. Bunlar ayrı düzenlenebilir numune kalıplarıdır. Bu komut otomatik kumaş pastalı oluşturmaz.

## Dosyalar ve iPhone

Tam teslim içindeki **Telefon-katalog.pdf** dosyasını telefona tek başına aktarabilirsiniz. Dosyalar’da açın ve ilk üç dizin sayfasından istediğiniz model ile bedene dokunun. İlgili paftadan sonra aynı işin 13 denetiminin sonuçları gelir. PDF yer imleri de her model ve bedenin ilk paftasına gider.

- **PDF aç**, mm ölçülü `pastal.pdf` dosyasını açar. Yeni kesim PDF’si yazdırma penceresine gerçek boyut tercihini iletir. Baskı öncesi **Gerçek boyut / %100** seçimini kontrol edin. Kâğıtta yatay ve dikey cetvelin her biri 100 mm gelmelidir. `telefon.pdf` ekran önizlemesidir. **PLT** düğmesi sayısal çıktıyı gösterir. [PDF standardında PrintScaling, Tablo 150](https://opensource.adobe.com/dc-acrobat-sdk-docs/pdfstandards/PDF32000_2008.pdf#page=372)
- Telefon PDF düğmesi telefon.pdf dosyasını açar. iPhone Dosyalar uygulamasına güvenli bir yöntemle yalnız bu dosyayı aktarabilirsiniz. İnceleme, yakınlaştırma ve paylaşma içindir. Üretim veya ölçekli kesim için kullanmayın.
- iPhone uygulamasının ilgili sürümü kuruluysa Klasör içindeki marker.json dosyasını açar. Bu Windows paketi iPhone uygulaması kurmaz.
- Tüm iş klasörünü paylaşmayın. Kalıp kaydında yerel kaynak yolları, dosya adları ve çalışma verileri bulunabilir.

## iPhone’dan gelen istek

Bu özellik iOS uygulamasının yeni derlemesini gerektirir. Telefon PDF dosyası için uygulamayı kurmanız gerekmez.

1. Telefonda **Fotoğraf isteği** ekranında kullanım biçimini seçin. **Düz serilmiş ürün** ile önden çekilmiş bir etek veya pantolon fotoğrafı, bedenler, bitmiş boy, kullanılabilir en ve takım sayısı girilir. İstek, konum ve kamera bilgileri çıkarılmış bir JPEG içerir.
2. **Kayıtlı model** seçeneğinde arşivdeki özgün fotoğraf dosyasını seçin. EUR 36 için dantelli bluz 700 mm, tek omuz elbise 1100 mm, dantel kollu ceket 620 mm ve kloş pantolon 1120 mm kayıtlıdır. Ortak takım fotoğrafında **Takım parçası** alanından **Dantel kollu ceket** veya **Kloş pantolon** seçin. Seçtiğiniz parçanın bitmiş boyunu ekranda kontrol edin. Bu istek yalnızca dosyanın dijital özetini ve iş seçimlerini taşır.
3. **İsteği hazırla** ve **İsteği paylaş** ile JSON dosyasını kendi Windows bilgisayarınıza aktarın. Windows’ta **Dosya seç** ile açın. Kayıtlı modelde uygulama katalogdaki özgün fotoğrafı doğrular. Bir ekran görüntüsü veya sonradan kaydedilmiş JPEG farklı bir özet verir.
4. Fotoğrafı ve ölçüleri kontrol edip **Pastal hazırla** ile başlatın. Her malzemenin paftasını kontrol edin. Telefonda doğrudan Dosyalar ile incelemek için telefon.pdf dosyasını paylaşın. Uygun SwiftUI derlemesinde marker.json ile parçalar ayrı ayrı incelenebilir.

## Pastalı makine profiliyle karşılaştırma

Pastalı hazırlayın, bedeni seçin ve **Plotter profili** düğmesinden yerel JSON dosyasını açın. Her pafta için malzemeyi, gereken eni ve boyu okuyun. Örneğin 1.500 mm en isteyen pafta için profilde 1.400 mm kullanılabilir en yazıyorsa uyuşmazlık görünür. Fotoğraf veya beden değiştiğinde yeni seçimin sonucunu almak için profili yeniden açın.

KalipAtolyesi klasöründeki `Plotter-profili.json` dosyasını kendi çalışma klasörünüze kopyalayın ve makine değerlerini bu kopyaya girin. Profilin `capabilities` bölümünde `formats` desteklenen biçimleri, `unitsPerMillimeter` çizim birimini, `mediaWidthMm` kullanılabilir eni ve `maximumJobLengthMm` iş boyu sınırını belirtir. Belgesinde veya makine ölçümünde karşılığı bulunmayan alanı boş bırakın. Bu karşılaştırma yereldir. Makinenin başlangıç noktası, eksenlerin yönü, kâğıt beslemesi ve iki yönde basılmış 100 mm cetvel atölyede ayrıca kontrol edilir.

Aynı karşılaştırmayı taşınabilir paketin ana klasöründen bir veya daha fazla iş için çalıştırabilirsiniz.

```powershell
& .\KalipAtolyesi\Sartoria\cli-anything-sartoria.cmd --json marker-profile "C:\Pastallar\Etek\EUR-36" --profile "C:\Profiller\plotter.json"
```

## Kapsam

Bu yerel önizleme bu PC’deki Python, .NET 10 köprüsü, Kalıp Atölyesi motoru ve doğrulanmış kaynak kayıtlarına bağlıdır. Başka bilgisayara dağıtım için hazırlanmamıştır. Çalışma arşivlerini veya üretim dizinlerini hedef olarak kullanmayın. Paket ve kayıtlar numune içindir. Gerçek prova, makine kalibrasyonu ve üretim kabulü ayrı yapılır.
