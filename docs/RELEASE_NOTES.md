# Sürüm notları — Mono Di Tree CAD 0.4.0 Windows önizleme (aday)

**5 Aralık 2026 · Windows 0.4.0 önizleme adayı ve iPhone atölyesi.** Windows örnek projeleri ve deneysel araç etiketleri ana dala alındı. Paket ve gerçek cihaz kabulü aşağıda ayrı izlenir.

- Windows’ta **Tekstil araçları → Kontur düzenleme** altında düz, kapalı ve dikiş paysız bir parçanın her kenarına ayrı pay girilebilir. Örneğin dört kenar için `0;10;20;10` mm girildiğinde önizleme kaynak konturu ve önerilen kesim çizgisini üst üste gösterir. Çizim ve geri alma geçmişi korunur.
- **Tekstil araçları → Kalıp denetimi** altında Kalıp Denetim 2.2.1 ve 2.3.0 JSON raporları açılır. Beden seçildiğinde o çalıştırmanın ölçüleri, bulguları ve eksik kanıtları görünür. DXF eşleşmesi içe alınan kaynak dosyanın parmak izini karşılaştırır. Açık çizimi yeniden denetleme ve fiziksel prova ayrıca gerekir.
- iPhone’da **Atölye → A4 PDF paylaş** kaydedilip yeniden açılan çizimin tüm parçalarını güncel ölçülerle paylaşır. Parçaları Windows’ta düzenlemeye devam etmek için aynı ekrandaki TCAD paylaşımı kullanılır.

## Bu önizlemede neler var

- **Türkçe yazılı komut** (Ctrl+K): tuvaldeki her düzenleme önce önizlenir, “Uygula” ile tek adımda uygulanır, Ctrl+Z ile geri alınır; pencere açan komutlar (kaydet, PDF, DXF) “Pencereyi aç” ile ilgili pencereye götürür. Örnekler “Tüm araçlar” sayfasında; tamamı [kullanım kılavuzunda](KULLANIM_KILAVUZU.md).
- **Birim:** komut kutusunda birimsiz sayı **santimetre** sayılır (`12 x 8 dikdörtgen` = 120 × 80 mm). `mm` ve `cm` açıkça yazılabilir, ondalık virgül desteklenir. Çizim ve ölçü komutlarında 300 ve üzeri birimsiz değerde “milimetre mi, santimetre mi?” sorulur. Ekrandaki ölçüler, kutular ve dosyalar milimetredir.
- **Parça çizme:** dikdörtgen, kare, çizgi, ölçüyle yamuk; fareyle çizgi, nokta nokta, dikdörtgen, eğri ve yay.
- **Düzenleme:** ölçü değiştirme (dikdörtgenler ve güvenli kapalı doğrusal çokgenler), taşıma, 90/180/270° döndürme, aynalama, ad verme, silme, analitik eğri düzenleme komutları.
- **Proje:** ad verme (komutla ya da ilk kayıtta dosya adından), kaydetme, yeniden açma, kurtarma kayıtları.
- **Çıktı:** seçili parçanın A4 PDF'i ve seçilen parçaların DXF'i (özel katmandakiler dahil); tüm proje için dışa aktarım penceresi.
- **Dikiş payı:** `1 cm dikiş payı` seçili parçanın çevresini tuvalde önizler, onayla ayrı yeni parça olarak ekler, tek adımda geri alınır; asıl parça korunur. Kapsam: kapalı parçalarda, en çok 256 nokta; eğriler noktalara çevrilerek hesaplanır, yeni parçada eğri yoktur. 256 noktadan büyük, pens ya da çentikli, kenarları kesişen ya da hesaplanamayan parçada gerekçeli ret ve Tekstil araçları penceresini açan düğme; açık parçada ret.
- **Rehber:** “İlk adımlar” 9 adım: çiz, ölçü değiştir, taşı, geri al, kaydet, yeniden aç, ad ver, dikiş payı, çıktı al.
- **Tekstil araçları:** pens önizlemesi, beden oluşturma, pastal (parça aralığı ve kumaş kenar payıyla).
- Açık/koyu tema, basit ve ayrıntılı görünüm.

## Bilinen sınırlar

- **Dikiş payı** eğri kenarları noktalara çevirerek hesaplar; yeni parçada analitik eğri bulunmaz. DXF'ten gelen çok noktalı (256'dan fazla) parçalarda yazılı komut pencereye yönlendirir.
- Kapalı analitik konturlar (kol evi, yaka), tam AAMA/ASTM uyumu, gelişmiş poligon pastal, fotoğraftan kalıp ve 3D prova bu sürümün kapsamında **değildir**.
- Ses: yalnız Windows'un Win+H dikte özelliği; Türkçe gerçek konuşmayla denenmedi.
- Fiziksel plotter/kesici uyumu doğrulanmadı; uygulama gerçek makineye iş göndermez.
- Ayrıntılı liste: [KNOWN_ISSUES.md](../KNOWN_ISSUES.md).

## Kurulum

1. `TekstilCAD-0.4.0-Windows-x64-<commit>.zip` dosyasını boş bir klasöre çıkarın; ZIP içindeki `OKUBENI.txt` kısa bilgileri içerir.
2. `TekstilCAD.Studio.exe` dosyasını çalıştırın. Paket kendi .NET çalışma zamanını içerir (self-contained, win-x64).
3. Projeler varsayılan olarak **Belgeler\Kalıplarım** klasörüne kaydedilir. Kurtarma kayıtları, günlükler ve tercihler `%LOCALAPPDATA%\TekstilCAD\Studio` altındadır. Program klasörü silinince projeleriniz ve bu veriler silinmez.

**Paket imzasızdır.** Windows SmartScreen uyarı verebilir; Akıllı Uygulama Denetimi açık bilgisayarlarda program hiç çalışmayabilir. Güvenlik ayarlarını değiştirmeniz önerilmez; deneme için yedek bir bilgisayar kullanın (K5).

## Doğrulama kanıtı

| Kanıt | Sonuç |
|---|---|
| Windows CI, `main` `bad8bba` | 0 hata, 39 uyarı; 5849 birim testi başarılı, 0 başarısız, 2 atlanan; masaüstü doğrulaması en-US ve tr-TR `PASS` (2805 + 2805) |
| Windows CI, PR #80 `09b4b01` | 0 uyarı; aynı test ve doğrulama sonuçları |
| iPhone simülatör CI, `942da91` | 136 birim, 90 UI testi, 0 başarısız |
| Paket (`workflow_dispatch`, `bad8bba`) | Manifest ve üye hash'leri birebir; zorunlu dosyalar ve lisans bildirimleri doğrulandı |
| TestFlight (App Store Connect API, 30 Kasım) | iPhone 1.08 (21): işleme `VALID`, dahili testte (`IN_BETA_TESTING`, 1 grup); harici test gönderilmedi. Gerçek cihazda kurulum doğrulanmadı. |
| CI ekran görüntüleri | 458 render (1024×640 ve 1440×900; iki kültür) üretildi; temsilî olanlar incelendi |

## Yayın engelleri (sahip kararı ya da sahip eylemi gerekir)

| # | Engel | Neden yazılımla kapatılamaz |
|---|---|---|
| E1 | **Ürün lisansı / kullanım koşulları yok** (K2'nin “kaynak açık mı kapalı mı” yarısı açık). Depo herkese açık, `LICENSE` dosyası yok. | Hukuki seçim sahibindir. |
| E2 | **Kod imzası yok.** | Sertifika satın alma ya da Store imzası (K3) sahibin hesabıyla yapılır. |
| E3 | **Microsoft Store / MSIX:** depoda MSIX paketleme projesi ve `Package.appxmanifest` yok; Partner Center hesabı ve Türkiye'den bireysel hesap uygunluğu doğrulanmadı. | Hesap, yayıncı kimliği ve paket adı ayrılması sahibin kimliğiyle yapılır. Hesap açılınca MSIX projesi eklenebilir; veri klasörünün MSIX sanallaştırmasıyla davranışı ayrıca denenmelidir. |
| E4 | Gizlilik / KVKK metni ve destek e-postası yok. | Metin ve iletişim adresi sahibin onayını ister. |
| E5 | Gerçek kullanıcı kabulü yapılmadı (aşağıdaki liste). | Fiziksel cihaz ve katılımcı gerektirir. |

Paket iyileştirmeleri #87 ile yapıldı: dosya adında sürüm, ZIP içinde `OKUBENI.txt`, yayın öncesi iki kültürlü doğrulama; `.pdb` dosyaları çökme günlüklerinde satır bilgisi için ZIP'te kalır.

## Kalan gerçek cihaz ve kullanıcı kabul maddeleri

Windows ([operatör kabul formu](OPERATOR_KABUL_FORMU.md)):
- [ ] Yedek bilgisayarda ZIP'ten kurulum ve ilk açılış; Windows uyarı metinlerinin kaydı.
- [ ] Görünür pencerede fare ve klavyeyle ilk yolculuk: çiz → ad ver → ölçü değiştir → taşı/döndür/aynala → dikiş payı → geri al/yinele → kaydet → kapat/aç → A4 PDF ve DXF.
- [ ] Gerçek Kaydet/Aç pencereleri (CI pencereyi doldurmaz).
- [ ] Yazıcıda A4 çıktısında 50 mm ölçümü (cetvel, tolerans kaydıyla).
- [ ] Üretilen DXF'in bağımsız bir CAD programında ölçü kontrolü.
- [ ] Win+H ile 10 Türkçe komut.
- [ ] %125, %150, %200 ekran ölçeği ve 1366×768 / 1920×1080 çözünürlükte görsel kontrol (CI yalnız 1024×640 ve 1440×900 render eder).
- [ ] Ekran okuyucu (Ekran Okuyucusu/NVDA) ile temel gezinme.
- [ ] 3–5 katılımcı, en az bir terzi; yardım almadan 5 görev.

iPhone:
- [ ] Dahili testçinin TestFlight'tan 1.08 (21) derlemesini gerçek iPhone'a kurması (işleme ve dahili grup API ile görüldü; kurulum görülmedi).
- [ ] Gerçek iPhone'da kurulum, pastal ve PLT akışı.
- [ ] Asimetrik örnekle iPhone–Windows dosya yönü karşılaştırması.
- [ ] Fiziksel plotter kalibrasyonu: kalibrasyon referansının gerçek cihazda cetvelle ölçülmesi.

Mağaza onayı, fiziksel plotter ve terzi kabulü yapılmadıkça tamamlanmış sayılmaz.
