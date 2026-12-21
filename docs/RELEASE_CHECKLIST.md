# Önizleme yayını kontrol listesi

Bu belge yalnız **Windows x64 geliştirme önizlemesinin** GitHub'da ön sürüm (pre-release) olarak yayımlanmasını anlatır. Ticari yayın koşulları `docs/PRODUCT_RELEASE_PLAN.md` içindedir; bu liste onların yerine geçmez.

## Önizleme yayını nasıl çıkar

1. `src/TekstilCAD.Desktop/TekstilCAD.Desktop.csproj` içindeki `Version` değerini belirleyin (ör. `0.4.0`).
2. Aşağıdaki kapıların tümü `main` üzerinde geçmiş olmalı.
3. `main` üzerindeki bir commit'e sürümle eşleşen etiketi gönderin: `v0.4.0` ya da `v0.4.0-preview.1`. Etiket sürümle eşleşmezse ya da etiketli commit `main` üzerinde değilse iş akışı durur.
4. `.github/workflows/windows-release.yml` derler, birim testlerini ve penceresiz masaüstü doğrulamasını (varsayılan kültür ve `tr-TR`) çalıştırır, `scripts/Package.ps1` ile paketleri üretir. Doğrulama iki kültürde de `PASS` değilse paket üretilmez. Yayın ayrı bir işte, yalnız etiket gönderiminde yapılır; depoya yazma yetkisi yalnız o iştedir.

Etiket göndermeden denemek için iş akışını elle başlatın (`workflow_dispatch`): paketler yalnız iş akışı çıktısı olarak yüklenir. Elle başlatma, hangi dal ya da etiket üzerinde çalıştırılırsa çalıştırılsın yayın oluşturmaz.

Yerelde paket: `.\scripts\Package.ps1` (çıktı `work\packages`). Windows PowerShell 5.1 ve PowerShell 7 ile çalışır; çalışma kopyası temiz olmalıdır.

`Package.ps1` çıktıları; `<sürüm>` `src/TekstilCAD.Desktop/TekstilCAD.Desktop.csproj` içindeki `Version`, `<commit>` commit kimliğinin ilk 12 karakteridir:

| Dosya | İçerik |
| --- | --- |
| `TekstilCAD-<sürüm>-Windows-x64-<commit>.zip` | Kendi .NET çalışma zamanını taşıyan uygulama, kökte Türkçe `OKUBENI.txt` (kaynağı `scripts/runtime-README.tr.txt`) ve çökme günlüklerinde satır bilgisi için `TekstilCAD*.pdb` dosyaları. |
| `TekstilCAD-<sürüm>-source-<commit>.zip` | Aynı commit'in `git archive` kaynağı. |
| `TekstilCAD-<sürüm>-manifest-<commit>.json` | Sürüm, commit, iki arşivin SHA-256 özeti ve `VerifyArchive.ps1` üye özetleri. |

## Yayın öncesi kapılar

| Kapı | Nasıl denetlenir |
| --- | --- |
| Derleme 0 hata | `dotnet build TekstilCAD.slnx -c Release` |
| Birim testleri | `dotnet test tests/TekstilCAD.Tests/TekstilCAD.Tests.csproj -c Release --no-build` |
| Penceresiz masaüstü doğrulaması `PASS` | `TekstilCAD.Studio.exe --verify <depo>\work\<ad>.json` |
| Paket içeriği | `scripts/VerifyArchive.ps1` (Package.ps1 çağırır): zorunlu dosyalar, dolu ve bağlantısız `OKUBENI.txt`, `TekstilCAD.Studio.pdb` ve her `.pdb` için paketlenmiş bir dll/exe, lisans bildirimlerinin kaynakla aynı olması |
| Paketten çalıştırma | ZIP'i ayrı klasöre açıp `--verify` ve elle açılış |

Penceresiz masaüstü doğrulaması CI'da da çalışır: `windows-ci.yml` her `main` hedefli PR'da ve `main`'e her gönderimde, `windows-release.yml` ise paketlemeden önce çalıştırır; `PASS` değilse iş başarısız olur ve rapor ile ekran görüntüleri `desktop-verification` çıktısı olarak yüklenir. Yayın öncesi yine de etiketli commit için bu çıktının yeşil olduğuna bakın. Depo yolu uzunsa (yaklaşık 190 karakterden fazla) sabit bağlantı (hard link) kontrolü Windows yol sınırı yüzünden başarısız olur; kısa bir yolda çalıştırın.

## Paket içinden ek doğrulama

Windows CI ayrıca ayrı süreçlerde kaydetme, dışa aktarma ve çökme sonrası kurtarma için yedi senaryoyu çalıştırır.

Paketlemenin hemen ardından aynı temiz kaynak ağacında PowerShell 7.5 veya üzeri ile `./scripts/TestPreviewPackage.ps1` çalıştırın. Yalnız o çalışma alanında yeni oluşturduğunuz paketleri kullanın. Araç HEAD, sürüm ve iki ZIP özetini karşılaştırır. Kaynak ZIP yorumundaki tam kimlik ve OKUBENI içindeki kısa kimlik güncel commit ile eşleşmelidir. Windows paketini boş bir çalışma dizinine açar, her dosyayı doğrular ve içindeki uygulamayı görünmez olarak `--verify` ile sınar. Uyuşmazlıkta yükleme durur. Sonuç `work/zip-*/result.json` dosyasındadır. Özetler imza veya kaynağın güvenilirliğini kanıtlamaz.

Bu kontrol aynı makinede çalışır ve raporlar için depo kökünü kullanır. Temiz bilgisayarda kurulum, elle kullanım, fiziksel çıktı ve cihaz uyumluluğu ayrı denemelerdir. Windows PR akışı ayrıca özel atölye kurmadan CLI regresyonlarını çalıştırır.

## Durum notları

5 Aralık adayında aynı asimetrik TCAD örneği Apple'ın dışa aktarımı ve Windows'un açma/kaydetme döngüsü için kullanılır. PDF kontrolü üst omuz yönünü, 140 × 80 mm dış ölçüyü ve 50 mm cetveli sınar. Windows önizlemesinde dört kenar payı ve denetim raporundaki beden değişimi gerçek WPF kontrolleri üzerinden denenir. Windows ve iPhone sonuçları birlikte [#93 kontrollerinde](https://github.com/berkdemirokk/Mono-Di-Tree-CAD/pull/93/checks) izlenir. Gerçek cihaz ve kâğıt ölçümü [kabul formuna](OPERATOR_KABUL_FORMU.md) kaydedilir.

**Önceki karşılaştırma, 1 Aralık 2026.** Aşağıdaki tablo `bad8bba` (#78, K4) çalıştırmasına aittir. O tarihte yerel Windows makinesindeki Akıllı Uygulama Denetimi yeni derlemeleri engellediği için sayımlar CI'dan alındı.

| Kapı | `main` `bad8bba` sonucu | Kanıt |
| --- | --- | --- |
| Derleme | 0 hata, **39 uyarı** (nullable ve xUnit analizörü; #80 ile 0'a indi) | [Windows CI 46258938259](https://github.com/berkdemirokk/Mono-Di-Tree-CAD/actions/runs/46258938259) |
| Birim testleri | 5849 başarılı, 0 başarısız, 2 atlanan (boş katalog testi — #81 ile gerçek testle değiştirildi; isteğe bağlı benchmark) | aynı çalışma |
| Penceresiz masaüstü doğrulaması | Varsayılan kültür ve tr-TR: `PASS`, her biri 2805 kontrol | aynı çalışma, `desktop-verification` çıktısı |
| iPhone simülatör | 136 birim, 90 UI testi başarılı (son çalışma #79 dalında, `942da91`) | [iPhone CI 46443845560](https://github.com/berkdemirokk/Mono-Di-Tree-CAD/actions/runs/46443845560) |
| Paket | `workflow_dispatch` ile üretildi; yayın oluşturulmadı. Manifest SHA-256'ları iki ZIP ile, 966 kaynak + 415 çalışma dosyasının üye hash'leri manifestle birebir; zorunlu dosyalar mevcut; yasaklı içerik yok; Clipper2 bildirimleri kaynakla aynı (1 Aralık'ta bağımsız olarak yeniden doğrulandı). | [Windows preview release 46344226843](https://github.com/berkdemirokk/Mono-Di-Tree-CAD/actions/runs/46344226843) |

Paket gözlemleri (`bad8bba` paketi için; #87 ile giderildi): dosya adları sürüm taşımıyordu, ZIP'te OKUBENI yoktu, yayın doğrulaması tek kültürdeydi. Yeni adlar yukarıdaki tabloda; yeni paket `main` üzerinde iş akışı elle başlatılınca doğrulanacak.

Tarihsel notlar (15–16 Kasım 2026, yay aracı kontrolleri ve #47) artık güncel değildir; yay aracı kontrolleri yeni adlarıyla (ör. “Arc keeps one analytic arc whose preview starts within 1e-9 mm of the chosen start”) bugün `main` doğrulamasında geçmektedir.

## Önizleme için açık kararlar

- **Ürün lisansı:** depoda `LICENSE` yok ve depo herkese açık. İndirilebilir paket yayımlanmadan önce kullanım koşulu belirlenmeli.
- **Kod imzası:** paketler imzasızdır. Windows SmartScreen uyarı verir; Akıllı Uygulama Denetimi (Smart App Control) açık bilgisayarlarda imzasız dosyalar hiç çalışmayabilir. İmza sertifikası alınana kadar bu, sürüm notlarında açıkça yazılmalıdır.
- **Kurulum ve güncelleme:** yalnız ZIP vardır; yükleyici, kaldırma ve güncelleme yoktur.
- **Gerçek kullanıcı kabulü:** görünür pencereyle fare/klavye kabulü, DPI/çoklu ekran ve ekran okuyucu denemesi yapılmadı.
- **Microsoft Store / MSIX:** depoda MSIX paketleme projesi ya da `Package.appxmanifest` yoktur; Store hesabının açıldığı ve Türkiye'den bireysel hesabın uygunluğu doğrulanmadı (K3). Store yolu seçilirse paket kimliği, yayıncı adı ve veri klasörü (`%LOCALAPPDATA%\TekstilCAD\Studio`) MSIX sanallaştırmasıyla birlikte ayrıca denenmelidir. Ayrıntı: [Sürüm notları ve yayın engelleri](RELEASE_NOTES.md).
