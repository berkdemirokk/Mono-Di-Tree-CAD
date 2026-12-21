# Atölye kaynakları ve kabul sınırları

Bu belge 21 Aralık yerel numune dalı içindir. Fotoğrafın tek başına görüş alanı dışında kalan ayrıntıları veya giysi ölçüsünü kanıtladığı varsayılmadı. Onaylı vücut tablosuna bağlı ölçülü çizim ve kullanıcıya ait dosyaları yerel tutma önceliklidir.

## Kalıp çalışması

- [Pattern Making Skill](https://github.com/adriendelmas/pattern-making-skill) ölçülü temel, pens ve çıktı işlerini birlikte ele alıyor. [GarmentCode](https://github.com/maria-korosteleva/GarmentCode) parametrik parçalar için modüler bir örnek. Bu dalda seçilen bedenin kendi satırından yeni çizim çıkarılıyor. Ön, arka, kemer, kapalı bel, basen ve çıtlar kaynakta kendi işlevleri ile eşleştiriliyor.
- [Tailor Dressmaker](https://github.com/wonsukchoi/domain-experts/blob/main/roles/tailor-dressmaker/SKILL.md) ve [Garment Ready Check](https://github.com/wjlgatech/design-anything/blob/main/skills/garment-ready-check/SKILL.md) prova ve son kontrol için incelendi. Vücut çevresi, modelin bolluğu, dikiş payı ve kumaş deneyi ayrı. Bu iki fotoğraf reçetesinde esnemeyen dokuma varsayılıyor. Her yeni materyal için fiziksel kanıt ayrıca gerekli.
- [FreeSewing Paco ön parça](https://github.com/freesewing/freesewing/blob/8a8de5a271d9823bb393735a41dd3993cf5bcf4b/designs/paco/src/front.mjs) ve [arka parça](https://github.com/freesewing/freesewing/blob/8a8de5a271d9823bb393735a41dd3993cf5bcf4b/designs/paco/src/back.mjs) ayrı parçaların ilişkisi için incelendi. Beden değerleri ve bolluk reçeteleri taşınmadı.
- [Design2GarmentCode](https://github.com/Style3D/design2garmentcode-impl) tasarım yorumlama araştırması olarak değerlendirildi. Kullanıcı görsellerini dış sisteme gönderen veya belirsiz fotoğrafa genel bir kalıp uyduran iş akışı eklenmedi. Genel bir fotoğraftan otomatik 3B prova yapılmıyor.

## Windows ve iPhone

[WPF Fluent](https://github.com/dotnet/wpf/blob/main/Documentation/docs/using-fluent.md) ve [ModernWpf](https://github.com/Kinnara/ModernWpf) ile mevcut WPF yapısı karşılaştırıldı. [UI UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill), [Apple Design](https://github.com/tzzs/apple-design-skill) ve [macOS Design](https://github.com/ceorkm/macos-design-skill) kaynaklarından yazı hiyerarşisi, ana eylem, görünür durum, klavye ve tema seçimleri için yararlanıldı. Yeni bir Windows UI çerçevesi eklenmedi. iPhone'da SwiftUI ve Dosyalar kullanılıyor.

[Replica Recon ve Diff](https://github.com/Jakeschincariol/replica-skill) gözlenebilir adımları karşılaştırmak için başvuru olarak kullanıldı. Önceki ayrı komutlar ile yeni ekranın fotoğraf seçme, gizli çalıştırma, malzeme, dosya açma, iptal ve hatada temizleme adımları karşılaştırıldı. Kabul kanıtı bu repodaki WPF pencere testleridir. Üçüncü taraf bir doğrulayıcının çalıştırıldığı iddia edilmiyor.

[CLI-Anything](https://github.com/HKUDS/CLI-Anything), [Superpowers](https://github.com/obra/superpowers) ve [.NET Skills](https://github.com/dotnet/skills) için yerel uygulama biçimi tek JSON yanıtı, ayrı kabul ve uygulama sorumluları, bir derleme sahibi, gerçek negatif test ve yerel commit adımlarından oluşuyor. CLI-Anything uyarlaması bu repodaki C# köprü ve yerel Python modüllerini çağırır.

## Yerleşim ve dosya karşılaştırması

| Kaynak | Lisans bildirimi | Bu sürümde karar ve performans kanıtı |
| --- | --- | --- |
| [Clipper2](https://github.com/AngusJohnson/Clipper2) | BSL-1.0 | Mevcut .NET kalıp ve yerleşim çekirdeğinde kullanılıyor. Büyük kontur ve kesişim testleriyle birlikte denendi. |
| [Jagua](https://github.com/JeroenGar/jagua-rs) | MPL-2.0 | Çarpışma denetimi için aday. Bu Windows paketinde derlenmedi. Ortak veri ve aynı donanımda ölçüm yok. |
| [Sparrow](https://github.com/JeroenGar/sparrow) | [MIT](https://github.com/JeroenGar/sparrow/blob/main/LICENSE) | Harici katman mevcut. [Önceki dört veri kümesinin ölçümü](SPARROW_NESTING.md) bu ürün fotoğraflarının hız ve sarf karşılaştırmasına taşınmadı. Yeni paketin zorunlu çalıştırıcısı yapılmadı. |
| [ezdxf](https://github.com/mozman/ezdxf) | MIT | DXF okuma ve yazma. Yerleşim motoru olarak süre sıralamasına sokulmadı. Kalıp ve teslim dosyalarının geometrisi üzerinden sınanır. |

Farklı işlevleri olan araçlara tek bir başarı veya hız skoru verilmedi. Bir yerleşim önerisi ancak doğru kopya, malzeme, kat, yön, çakışma ve sınır kontrollerinden sonra değerlendirilebilir. PDF için çizgi konumu, PLT için gerçek kalem yolu ve 40 birim/mm sayısal cetvel denetlenir. Kuyruk, makine profili, kumaş yüzü ve fiziksel prova açık kalır.

İsimleri verilen dış araçların tamamı pakete kurulmuş veya çalıştırılmış değildir. Kod düzeyinde geçerli kararlar bu dalın testleriyle sınırlıdır. Dağıtım ve üçüncü taraf bağımlılıkları ayrıca [lisans raporunda](../LICENSE_REPORT.md) ele alınır.
