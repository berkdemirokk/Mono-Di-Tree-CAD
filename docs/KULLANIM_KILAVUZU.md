# Kısa kullanım kılavuzu — yazarak kalıp çizmek

Mono Di Tree CAD 0.4.0 Windows önizlemesi için. Bu bir üretim onayı kılavuzu değildir; çizimler kesimden önce ölçülerek kontrol edilmelidir.

## Komut kutusu nasıl çalışır

1. **Ctrl+K** ile üstteki komut kutusuna gidin ve Türkçe yazın.
2. Yazdığınız iş tuvalde **önizlenir**; henüz hiçbir şey değişmez. Önizleme metni ölçüyü milimetre ve santimetre olarak söyler.
3. Önizleme görünürken **Enter** ya da **Uygula** ile uygulayın, **Vazgeç** ile bırakın. Önizleme henüz çıkmadıysa ilk Enter önizlemeyi gösterir, ikinci Enter uygular.
   - Riskli işlerde (silme; kaydedilmemiş değişiklik varken `yeni proje` ya da `proje aç`) Uygula yerine kırmızı **“Evet, parçayı sil”** / **“Evet, devam et”** düğmesi çıkar; Enter önce Vazgeç'e gider.
   - Pencere ya da dosya penceresi açan işlerde (kaydet, PDF, DXF) düğmenin adı **“Pencereyi aç”**dır; asıl işlem o pencerede yapılır.
4. Tuvalde uygulanan her komut **tek adımda** geri alınır: `geri al` ya da Ctrl+Z; yinelemek için `yinele` ya da Ctrl+Y.

**Birim kuralı:** birim yazmazsanız sayı **santimetre** sayılır. `12 x 8 dikdörtgen` = 120 × 80 mm. Milimetre için `mm` yazın: `120 x 80 mm dikdörtgen`. Ondalık virgül kullanabilirsiniz: `12,5 cm`. Çizim ve ölçü komutlarında 300 ve üzeri birimsiz sayı yazarsanız program “milimetre mi, santimetre mi?” diye sorar. Ekrandaki ölçüler, ölçü kutuları ve kaydedilen dosyalar milimetredir.

## İlk yolculuk: çizimden çıktıya

| Adım | Yazın | Ne olur |
|---|---|---|
| Yeni proje | `yeni proje` | Boş proje açılır. |
| Dikdörtgen çiz | `12 x 8 cm dikdörtgen` | 120 × 80 mm parça. |
| Yamuk çiz | `yamuk alt 60 cm üst 40 cm yükseklik 50 cm` | Alt 600, üst 400, yükseklik 500 mm yamuk. |
| Ad ver | `adı ön beden olsun` | Yeni çizilen (seçili) parçanın adı değişir. |
| Parça seç | Parçaya tıklayın ya da adıyla: `ön bedeni seç` | Seçili parça sağdaki kartta görünür. |
| Ölçü değiştir | `genişliği 30 yap`, `boyu 25 cm yap`, `30 x 25 cm yap` | Parça ölçeklenir; sol üst köşe yerinde kalır. Sağdaki Genişlik/Yükseklik kutusuna tıklamak kutuya ölçüyü mm ile yazar. |
| Taşı | `25 sağa taşı`, `1 cm sola kaydır`, `20 sağa 10 yukarı` | Seçili parça kaydırılır (25 = 25 cm). |
| Döndür | `90 sağa döndür`, `sola döndür`, `180 derece` | Yalnız 90, 180 ve 270 derece. |
| Aynala | `aynala` (sağ-sol), `alt üst aynala` | Seçili parça aynalanır. |
| Dikiş payı | `1 cm dikiş payı` | Seçili kapalı parçanın çevresine 10 mm pay tuvalde önizlenir; Uygula ile **ayrı yeni bir parça** olarak eklenir, asıl parça değişmez, Ctrl+Z tek adımda geri alır. 256 noktadan fazla, pens ya da çentikli ya da hesaplanamayan parçada Tekstil araçları penceresini açan düğme çıkar. |
| Geri al / yinele | `geri al`, `3 adım geri`, `yinele` | |
| Projeye ad ver | `projenin adı Yaz Koleksiyonu olsun` | Projenin adı değişir; ilk kayıtta dosya adı olarak önerilir. (Adı verilmemiş proje, ilk kayıtta seçtiğiniz dosya adını alır.) |
| Kaydet | `kaydet` | İlk kayıtta dosya adı sorulur (`.tcad`). Başka adla: `farklı kaydet`. |
| Yeniden aç | `proje aç` | Kaydettiğiniz dosyayı seçin. |
| A4 PDF | `a4 pdf yap` | Seçili parçanın A4 sayfalı PDF'i için pencere açılır. |
| DXF | `seçili parçayı dxf yap` | Parça seçme penceresi açılır; parçaları işaretleyip kaydedin. Tüm proje için: `dışa aktar`. |

Bilmediğiniz bir şeyi bulmak için **Tüm araçlar**'a basıp arayın (ör. “pastal”, “beden”, “iplik”) ya da `örnekleri göster` yazın.

## Sık karşılaşılan iletiler

- **“Birim yazmadınız; santimetre sayıldı.”** — Doğruysa uygulayın; milimetre demek istediyseniz önizlemenin altındaki mm'li seçeneğe basın (ör. `120 x 80 mm dikdörtgen`).
- **“… milimetre mi, santimetre mi?”** — 300 ve üzeri birimsiz bir çizim ya da ölçü yazdınız; doğru birimi seçin.
- **“Önce bir parça seçin.”** — Taşıma, döndürme, ölçü gibi işler için önce parçaya tıklayın.
- **“Ölçü 1 ile 20000 mm arasında olmalı.”** — Çok küçük ya da çok büyük ölçü; birimsiz sayının santimetre olduğunu unutmayın (`3000 cm` = 30 m, sınırın üstünde).

## Verileriniz

Projeler kaydettiğiniz yerde `.tcad` dosyası olarak durur; kayıt penceresi varsayılan olarak **Belgeler\Kalıplarım** klasörünü açar. Kurtarma kayıtları, günlükler ve ayarlar `%LOCALAPPDATA%\TekstilCAD\Studio` altındadır. Program dosya göndermez: internet bağlantısı kullanmaz ve makineye iş göndermez (makine dosyaları yalnız yerel simülatöre yazılır). Win+H dikte özelliği Windows'un kendi hizmetidir ve çevrim içi çalışabilir.
