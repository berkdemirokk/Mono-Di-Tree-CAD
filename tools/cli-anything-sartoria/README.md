# Sartoria ve CLI-Anything

Kalıp Atölyesi’nin Windows paketinde WPF uygulaması ve yerel komut aracı birlikte gelir. Taşınabilir klasörde komut girişini `KalipAtolyesi/Sartoria/cli-anything-sartoria.cmd` altında bulabilirsiniz.

`--json photo-preview DOSYA` fotoğrafı yerelde okur. JSON yanıtındaki `sourceSha256` seçilen dosyayı, `widthPx` ve `heightPx` yönü düzeltilmiş tam görüntüyü tanımlar. `previewPngBase64` uzun kenarı en fazla 850 piksel olan bir PNG içerir. Fotoğrafın saydam alanları analizde ve önizlemede beyaz görünür.

## Temiz kaynak kopyası

Depo kökünde PowerShell, .NET 10 SDK ve pip içeren Python 3.11 veya üstü gerekir. Kurulum yerel runtime dizininde yapılır. prepare.ps1 yalnız yeni bir dizinde çalışır. PDF incelemesi için ayrıca -Pdf seçeneği vardır. Paketler ağdan indirilir.

    ./tools/cli-anything-sartoria/prepare.ps1
    $cli = './tools/cli-anything-sartoria/cli-anything-sartoria.cmd'
    & $cli --json doctor
    & $cli demo
    & $cli preview tools/saha/mobile-asymmetric.tcad "10 x 15 cm dikdörtgen"
    & $cli --json inspect C:/Test/ornek.dxf --unit mm
    & $cli --json match C:/Test/kalip.json C:/Test/kalip.dxf
    & $cli --json report C:/Test/report.json
    & $cli saha C:/Test/return.tcad
    & $cli saha C:/Test/Omuz.pdf --profile windows

Saha kontrolü yalnız depo ile verilen asimetrik denemenin geri dönen kopyası içindir. Windows ve iPhone PDF çizgileri farklı konumlardadır. Karşılaştırma için doğru profili seçin. Her iki kontrolde de kâğıt ölçümü ayrıca gerekir.

## Yerel Kalıp Atölyesi

Katalog ve numune üretimi isteğe bağlıdır. Yalnız güvenilir üretici kökünü prepare.ps1 -Workspace ile kaydedin veya SARTORIA_WORKSPACE değişkeninde tam yol verin. Alınan dosya veya fotoğraf klasörünü üretici olarak kullanmayın. Üretici ortamı, EUR tablosu ve kitap ile kumaş kayıtları bu depoya kopyalanmaz. SARTORIA_PYTHON ve SARTORIA_DOTNET çalıştırıcıları, SARTORIA_WORKSHOP_PYTHON harici üretici yorumlayıcısını seçer. Komut aracını parametresiz başlatınca etkileşimli oturum açılır.

    & $cli --json models
    & $cli sample duzetek --size 36 --size 38

sample yeni bir numune kaydı yazar. Bu komut mevcut atolye.py kataloğunu kullanır. Tek Çizim ve BazKoru kopyalarını otomatik çalıştırmaz. Atölye kurulu olmadığında doctor için cadAvailable doğru ve allPresent yanlış olabilir.

## Sonuçları yorumlama

- ok sadece komut çalışmasını gösterir. productionApproved her zaman false kalır. report, geçmiş bir C# 2.2.1, 2.3.0 veya 2.3.1 sonucunu okur.
- match, yerel pafta düzeninde sıralı DXF geometrisini kalip.json ile karşılaştırır. Çizgi yolu sayısı kesim adedinden ayrıdır. Arşivdeki yöntem ve kat işaretleri ayrıca kontrol edilir. 0,000001 mm yalnız bu sayısal serileştirmenin eşiğidir.
- Kaynak kaydı eksikse no_manifest gösterilir. Var olan kayıtta iki dosya özeti uyuşmazsa işlem reddedilir. paired_hashes dosyaların kayıtla uyuştuğunu bildirir. Kimlik, dikiş ve üretim doğrulaması sağlamaz. CAD alanlarına geri yazma yapılmaz.
- Testler için Python ile python -m unittest discover -s tools/cli-anything-sartoria/tests -v çalıştırın. Katalog testi güvenilir SARTORIA_WORKSPACE sağlanmadığında atlanır.

## Kaynak

[CLI-Anything kılavuzu](https://github.com/HKUDS/CLI-Anything/blob/34f519533bc175d2fe287ab8316b0dd99bb9cc43/cli-anything-plugin/HARNESS.md) ve [REPL arayüzü](https://github.com/HKUDS/CLI-Anything/blob/34f519533bc175d2fe287ab8316b0dd99bb9cc43/cli-anything-plugin/repl_skin.py) kullanıldı. Özgün repl_skin.py ve Apache 2.0 lisansı utils altında korunur. PyMuPDF isteğe bağlıdır ve Windows yayın paketine gömülmez.

## Eski TCAD kayıtlarını inceleme

    & $cli --json recover-copy C:/Test/eski.tcad C:/Test/yeni-inceleme

Hedef klasör daha önce var olmamalıdır. Komut yalnız kimliksiz v5 seçimleri, eski deneysel A-04 kaydı bulunan v10 örnekleri ve tanımlı v11 iş emri biçimine yönelik bir kurtarma yoludur. Güncel pensli v10 için normal açma yolunu kullanın.

- original.tcad özgün dosyanın bayt kopyasıdır. Önce bu dosyanın özetini kontrol edin.
- review.tcad yalnız desteklenen etkin parçaları içerir. Seçim dosyalarında üretilen yeni kimlikler kaynak kimliği yerine geçmez. Geçmiş yerleşim, iş emri ve deneysel yöntem alanları etkinleştirilmez. Bu kopyayı üretimde kullanmayın.
- review.json dönüştürülen alanları ve arşivde bırakılan bilgilerin yollarını listeler. Dönüştürücü Windows okuyucusuyla kimlikleri ve sıralı koordinatları doğrulamadan klasörü teslim etmez.

## Kayıtlı paftadan inceleme projesi

    & $cli --json sheet-review C:/Test/kalip.json C:/Test/kalip.dxf C:/Test/yeni-pafta

Aynı klasörde kayit.json gerekir. JSON ve DXF özetleri, beden, model veya önceki elbisenin çalışma kimliği ve toplamlar eşleşmelidir. Kayıtlı dosyalar birbirleriyle tutarlı olsa da kaydın sahibini ve fiziki kumaş yüzünü doğrulamaz. Kayıtsız pafta ile yalnız match kullanılabilir.

- Çıktı klasöründe review.tcad ve review.json birlikte saklanır. İkinci dosyanın reviewSha256 değeri ilk kayıt içindir. Düzenleme sonrası otomatik güncellenmez. Kaynak paftayı ve özgün kaydı koruyun.
- İnceleme projesinde CUT her şablon için bir kapalı konturdur. Beden, adet, malzeme ve kontrol bekleyen iplik çizgisi korunur. V uçları yalnız benzersiz mevcut köşe konumlarına bağlanır. Aynı kontura ikinci bir kesim veya pay eklenmez.
- NET, kat kenarı ve pens çizgileri açık yardımcı yollardır. Pensler düzenlenebilir parametrik pense çevrilmez. ÖN gibi metinler ek kayıtta saklanır. Kalıpçının çizim ve baskıda konumu doğrulaması gerekir.
- Şablonlar JSON düzleminde yalnız ötelenir. sourceIndex ve translationMm ilişkiyi kaydeder. Kopya numaraları inceleme kimlikleridir. Kat ve ayna kararları review.json içindedir. TCAD tek başına bunları uygulamaz. Bu dosyayı pastal, makine veya üretim için kullanmayın.
