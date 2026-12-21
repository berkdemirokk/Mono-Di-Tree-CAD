# Mono Di Tree CAD · Windows x64 önizlemesi

Güncel Windows paketi, iPhone dosyaları ve ölçülen kapsam [atölye teslim raporunda](TESLIM-20261221.md) bulunur. Aşağıdaki kayıt ilk önizleme sürümüne aittir.

Bu aday [21 Aralık çalışma listesindeki](YAYIN-PLANI-20261221.md) veri kaybı ve yanlış kabul risklerine odaklanır. Her arşiv kendi kaynak kimliği ile birlikte değerlendirilir.

## Uygulamadaki düzeltmeler

- **K11**. Seçilen DXF işaretleri uygulanamazsa mevcut proje, seçim ve kayıt geçmişi korunur. POINT ve iplik çizgilerinin kaynak kayıtları, iç içe INSERT yolları ve parça bağlantıları içe aktarım geçmişinde saklanır.
- **K13**. Okuyucu 2.3.1 raporlarını kabul eder. Arayüzde ilgili DXF kaynaklarının her biri kayıtlı uzunluk ve SHA-256 ile eşleşmelidir. Uyuşmazlık eski başarıyı engeller. Çizim değişince açık rapor temizlenir. Yeniden açılan rapor tarihsel sonuç gösterir. DXF eşleşmesi açık çizimin tüm geometrisini, modelini, bedenini ve revizyonunu doğrulamaz.
- **K14**. Bir pens kolu parça dışına taşıyorsa ekleme, serileme ve dosya işlemlerinde reddedilir.
- **K46**. PDF kontrol cetvelinde iki uç ve aradaki çizginin sürekliliği sınanır. Basılı ölçü ayrıca kontrol edilir.

## Ayrı çalışan araçlar

[Komut aracı](../tools/cli-anything-sartoria/README.md) kaynak arşivinde bulunur. Desteklenen eski projeler için ayrı inceleme kopyası üretir. Tarihî pastal ve iş emirlerini etkinleştirmez. Eşleştirilmiş paftalarda kaynak ve kontrol kayıtları proje kopyasıyla birlikte saklanır. Aynalama, kat payı, işaretlerin üretim anlamı ve yazılar için yalnız TCAD dosyası yeterli değildir. Komut aracı Windows programının içine otomatik kurulmaz.

## Deneme sırası

1. [Kontrol listesini](RELEASE_CHECKLIST.md) uygulayın. Yalnız aynı kaynak sürümünden üretilen iki arşiv ve bildirimi kullanın.
2. Yeni bir klasöre açın. İlk denemede ayrı proje kopyasıyla çizim, kaydetme, yeniden açma ve DXF karşılaştırması yapın. Önceki çalışmanızı koruyun.
3. [Operatör kabul formunda](OPERATOR_KABUL_FORMU.md) makine, gerçek kumaş yönü ve fiziksel ölçek sonuçlarını ayrı kaydedin. Hata halinde adayın kullanımını durdurun, önceki sürüm ve özgün çalışma kopyasına dönün.

Bu sürümde otomatik fotoğraf modellemesi, tüm kat ve çıtların kapalı montajda uygunluğu, imzalı kurulum, fiziksel prova, cihazlar, mobil ve web yayını onaylanmış değildir.
