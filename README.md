# Deney Tasarla Vi / Design Your Experiment Vi

Deney tasarımı (DoE) için masaüstü uygulaması ve Python aracı / A desktop app and Python toolkit for
Design of Experiments.

- [Türkçe](#türkçe)
- [English](#english)

---

## Türkçe

### Amaç
`doe`, deney tasarımı (DoE) için yazılmış bir Python aracıdır: tasarım üretir, yanıtlara model
uydurur ve istenebilirlik (desirability) fonksiyonuyla en iyi faktör ayarlarını ve o ayarlardaki hata
olasılığını hesaplar. Algoritmalar yayımlanmış DoE literatüründen uygulanmıştır (aşağıda
*Kaynaklar*).

### Kurulum
Python 3.11+ (3.13 ile test edildi), numpy ve scipy gerekir; testler için pytest.

```
python -m pip install -e .[test]
python -m pytest -q
```

Kurulum yapmadan depo kökünden `python -m doe ...` ile de çalışır.

### Masaüstü uygulaması: Deney Tasarla Vi
Programlama bilmeden kullanmak için bir Windows uygulaması vardır: başlangıç ekranı,
5 adımlı tasarım sihirbazı, solda proje ağacı ve sekmeli pencereler (Faktörler, Yanıtlar, Çalışma
Tablosu, Analiz, Optimizasyon, Notlar). Tüm hesaplar aşağıdaki `doe` motoruyla yapılır, sonuçlar komut
satırıyla aynıdır.

**Kurulum (kullanıcı):** `DeneyTasarlaVi-Setup-2.0.0.exe` dosyasını çalıştırın. Yönetici izni gerekmez;
program `%LOCALAPPDATA%\Programs\Deney Tasarla Vi` klasörüne kurulur, Başlat menüsüne (isteğe bağlı
masaüstüne) kısayol eklenir ve `.doeproj` proje dosyaları çift tıklamayla açılır. Kaldırmak için
Windows *Ayarlar → Uygulamalar* bölümünden "Deney Tasarla Vi"yi kaldırın. 2.0, eski adla kurulmuş
sürümün yanına ayrı bir uygulama olarak kurulur; ayarlar yeni adla sıfırdan başlar.

**Başlangıç ekranı (1.3):** üç büyük kutu: **Yeni tasarım (sihirbaz)**, **Proje aç** ve **Örnek
proje**; altında son kullanılan projeler. Örnek
proje 3 faktörlü kimyasal reaksiyonu (tasarım ve simüle ölçümlerle) yükler; *Analiz*'de **Modeli
uydur**, *Optimizasyon*'da **Optimize et** düğmesine basın. Uygulama içi yardım: *Yardım → Hızlı
başlangıç*. Ekran görüntüleri: `packaging/screenshots/`.

**Tasarım sihirbazı (1.3):** 5 adım, üstte ok biçimli adım çubuğu (yeşil: geçerli
adım, koyu gri: tamamlanan, açık gri: henüz değil) ve Geri / İleri / Bitir / Kapat / Yardım düğmeleri.
1. **Amaç**: Tarama, Sistem karakterizasyonu, Optimizasyon (RSM), Sağlamlık doğrulama kutuları ve
seçilenin açıklaması. 2. **Yanıtlar**: Ad, Kısaltma, Birim, Koşul, Amaç, Min, Hedef, Maks tablosu
("Ekle..." satırına ad yazmak yeni yanıt ekler; Yeni / Düzenle / Sil). 3. **Faktörler**: Ad,
Kısaltma, Birim, Tür (Nicel/Nitel), Ayarlar ("40 – 60" veya "A, B, C"); isteğe bağlı doğrusal deney
bölgesi kısıtları (aşağıya bakın). 4. **Tasarım seç**: amaca uyan tasarımlar
(Önerilen / Alternatif / Kriter karşılanmadı gruplarında) toplam ve tasarım deneyi, artık SD,
**Güç (%)**, I-optimallik ve koşul sayısıyla karşılaştırılır; sağdaki panelde filtre (maks. deney,
min. SD, min. güç),
merkez noktası, tasarım tekrarı ve model, altta seçilen tasarımın serbestlik dereceleri (model,
artık, uyum eksikliği, saf hata). 5. **Özet**. **Bitir** tasarımı oluşturur (tek bir Geri al adımı) ve
çalışma tablosunu açar. Sihirbaz projenin bir kopyası üzerinde çalışır: **Kapat** hiçbir şeyi
değiştirmez; bir şey değiştirdiyseniz Kapat, Esc veya pencerenin X'i önce sorar (**Vazgeç** sihirbazda
kalır, **Kapat** girilenleri atar). Yeniden açıldığında mevcut projeyle dolu gelir ve ölçüm girilmişse
silinmeden önce sorar.

**Deney bölgesi kısıtları (1.5):** bazı faktör kombinasyonları yapılamıyorsa *Faktörler* penceresinin
altındaki **Kısıtlar** tablosuna (veya sihirbazın Faktörler adımına) doğrusal kısıt girin: her nicel
faktörün katsayısı, ≤ veya ≥ ve sınır, gerçek birimlerle; "Kısıt" sütunu kısıtı yazıyla gösterir
(ör. "Sıcaklık + 2 × Süre ≤ 200"). En çok 20 kısıt; nitel faktör kısıta girmez. Kısıtlar tasarımı ve
optimizasyonu birlikte sınırlar: D-Optimal/I-Optimal yalnızca kısıtlara uyan aday noktalardan seçer
(ızgaranın uygun noktaları ve kısıt düzleminin ızgara çizgilerini kestiği noktalar; kutunun merkezi
kısıt dışındaysa merkez noktaları uygun adayların ortalamasına taşınır). Deneylerinden biri kısıt
dışında kalan klasik tasarım (faktöriyel, CCD, Box-Behnken...) kullanılamaz; sihirbaz bunu nedeniyle
gösterir. Optimum ve tüm başlangıç noktaları kısıtların içindedir (kısıt sınırına geri çekme + ceza,
bizim seçimimiz). Monte Carlo'da kısıt dışına düşen simülasyonlar hata sayılır ve oranları ayrıca
gösterilir. Rapor kısıtları ve optimumdaki değerlerini (sınırda / içinde) listeler.
1.6'dan itibaren kısıtlı bölgenin köşeleri (en az iki kısıt düzleminin kesiştiği noktalar) de
D-Optimal/I-Optimal adayıdır: D-optimal tasarımlar deneylerini bölgenin köşelerine koyar. Köşe sayımı
10 000 doğrusal sistemi aşarsa (ör. 6 faktörde 10'dan çok kısıt) köşeler eklenmez; "Tasarım
oluşturuldu" notu bunu ve aday sınırı yüzünden dışarıda kalan köşeleri söyler. Kontur ve Sweet spot
grafiklerinde (raporda da) kısıt dışındaki bölge taralı gösterilir; eksen dışındaki faktörler sabit
tutulan değerlerindedir. '=' (eşitlik) kısıtı desteklenmez ve nedeniyle reddedilir (bizim seçimimiz:
eşitlik bölgeyi bir doğruya veya düzleme indirir, doğrusal model orada desteklenemez).

**Çok seviyeli nitel faktörler (1.5):** nitel bir faktör 2'den 50'ye kadar seviye alabilir (Ayarlar:
"Su, Etanol, Aseton"). Modelde k seviyeli faktör k - 1 sütunla, toplamı sıfır ("regular") kodlamayla
yer alır; ilk seviye referanstır ve etkisi diğerlerinin toplamının eksisidir (bizim seçimimiz: 2
seviyede eski -1/+1 kodlamanın aynısı). ANOVA'da nitel ana etki k - 1 serbestlik derecesi alır.
*Analiz*'in katsayı tablosunda her referans olmayan seviye bir satırdır ("Çözücü[Etanol]"), ardından
"Çözücü[Su] (referans)" satırı gelir. Tam faktöriyel tüm seviye kombinasyonlarını, D-Optimal tüm
seviyeleri kullanır; iki seviyeli tasarımlar (kesirli faktöriyel, Plackett-Burman) ve CCD/BBD 2'den
fazla seviyeli nitel faktörü kabul etmez, sihirbaz bunları gerekçesiyle "uygun değil" listeler.
Optimizasyon her seviye kombinasyonunu dener ("Sabit" sütununa bir seviye yazarak sabitlenebilir);
çalışma tablosu başlığının ipucu seviyeleri listeler ve tanımsız bir seviye yazılırsa uyarır.
1.6'dan itibaren referans satırı da standart hata, güven aralığı ve p değeri gösterir (raporda ve
katsayı grafiğinde de). Seviye listesini düzenlerken (bizim seçimimiz): iki listede de bulunan bir
metin deneylerini korur, yani yalnızca sırayı değiştirmek hiçbir hücreyi taşımaz, yalnızca referans
seviyeyi (ilk seviye) değiştirir; eski bir seviyenin yerine yeni bir metin yazmak o seviyeyi yeniden
adlandırır ve çalışma tablosundaki hücreler, optimizasyonun sabit seviyesi ve Sweet spot'un sabit
değeri de yeni adı alır (bir notla, tek Geri al adımı). Deneylerin kullandığı bir seviye silinebilir:
hücreler metnini korur ve not onları listeler. CSV/Excel içe aktarmada boş bir nitel faktör hücresi
satır numarası ve tanımlı seviyelerle reddedilir.

**Türetilmiş yanıtlar ve yanıta özel hariç deneyler (1.6):** *Yanıtlar* penceresinin **Formül**
sütununa bir formül yazın, ör. `[Yield] / [Purity] * 100` (sayılar, `[ad]` veya tek kelimelik ad,
`+ - * /` ve parantez). Sütun, girdilerinden biri her değiştiğinde yeniden hesaplanır (aynı Geri al
adımında); başlığı "= ad" olur, rengi farklıdır ve elle değiştirilemez (yazma, yapıştırma ve Delete onu
atlar). Hatalı bir formül, bilinmeyen bir ad, nitel bir faktör veya döngü nedeniyle reddedilir; bir
girdisi silinen formülün sütunu boşalır (eski değerler tutulmaz). Eksik girdi veya sıfıra bölme boş
hücre verir. Bir deneyi yalnızca bir yanıtın modelinden çıkarmak için o yanıtın hücresine sağ tıklayın
veya Ctrl+H'ye basın: hücre o yanıtın modelinde eksik sayılır, diğer yanıtlar deneyi kullanmaya devam
eder. Komut satırında `fit.json`'daki `derived` ve `exclude` anahtarlarına karşılık gelir (sayılar
GUI ile aynıdır).

**Uzun hesaplamalar ve PDF rapor (1.6):** D-Optimal tasarım, sihirbazın tasarım karşılaştırması, model
inceltme, Monte Carlo'lu optimizasyon ve rapor hazırlama durum çubuğunda bir ilerleme çubuğu ve
**İptal** düğmesi (Esc) gösterir. İptal pencereyi hemen serbest bırakır ve "Hesaplama iptal edildi;
proje değişmedi." yazar; sihirbazın kendi İptal ve **Yeniden hesapla** düğmeleri vardır. PDF rapor
sayfa sayfa yazılır, pencere donmaz; her sayfanın üstünde rapor başlığı (proje adı) ve tarih, altında
"Sayfa n / N" yazar. Tema değişimi daha hızlıdır.

**Modeli düzenle (1.3):** *Analiz*'deki **Modeli düzenle...** düğmesi her yanıt için terim listesini
açar: kalacak terimleri işaretleyin (Tümünü seç, Yalnızca ana etkiler, **Tümünü geri al** = bütün
yanıtlar 'Model:' ayarına döner). Alt terimi olmayan bir etkileşim/kare (A*B varken A yok) uyarı verir.
Değişiklik tek bir Geri al adımıdır ve projeyle kaydedilir; komut satırında `fit.json`'daki `models`
anahtarına karşılık gelir.

**Güç (1.3, bizim tanımımız):** her katsayının iki yönlü t-testinin, katsayı kodlu birimde bir artık
standart sapma kadar büyükken α = 0,05 düzeyinde anlamlı çıkma olasılığı (merkezi olmayan t, tasarımın
artık SD'si); sihirbaz sabit dışındaki terimlerin en küçüğünü gösterir.

**Çalışma tablosu (1.3):** Deney No, Deney Adı (N1..Nn, değiştirilebilir), Çalışma Sırası,
Dahil/Hariç, ardından mavi başlıklı faktör ve yeşil başlıklı yanıt sütunları. **Hariç** seçilen deney
gri görünür ve modele katılmaz (komut satırındaki `include` sütunu gibi). Excel/CSV içe ve dışa
aktarma yeni sütunları da taşır. Nitel seviyeler ve deney adları metin olarak gidip gelir ('01', '1,5',
'001' olduğu gibi kalır); tanımlı olmayan bir seviye veya boş bir faktör hücresi içe aktarmada satır
numarasıyla reddedilir; Deney No veya Çalışma Sırası sütununda 1 veya daha büyük bir tam sayı
olmayan değer de öyle. Türkçe Excel'in kaydettiği CSV (Windows-1254, ';' ayraçlı) ve UTF-16 metin de
okunur; bozuk bir .xlsx Türkçe bir mesajla reddedilir. Bir yanıt hücresinde sayı yerine metin varsa
(ör. '12,3 (tekrar)') o hücre modele katılmaz ve Analiz penceresi hangi yanıtın hangi satırı olduğunu
uyarıyla bildirir. Yapıştırma seçtiğiniz sütundan başlar: Deney Adı metin, Dahil/Hariç ise
Dahil/Hariç, evet/hayır, yes/no veya 1/0 alır; Deney No ve Çalışma Sırası değiştirilemez. Bir faktörün
adını değiştirince 'Modeli düzenle' ile seçilen terimler de yeni adı alır.

**Küçük ekran ve uzun adlar:** her pencere 1024 x 700 ekranda kullanılabilir: kontrol satırları
alt satıra geçer, pencere sığmazsa kaydırılır, *Optimize et* başlık satırındadır, proje ağacı en az
160 piksel kalır. Uzun adlar tablolarda ve grafiklerde ortadan kısaltılır (tam ad
ipucunda), 'Modeli düzenle' terimleri faktör kısaltmalarıyla gösterir. PDF raporun tablolarında sayılar
ve kelimeler bölünmez.

**Adlar, tür değişimi, dosyalar ve büyük tablolar:** bir faktör veya yanıt, başka bir faktörün veya
yanıtın ya da ayrılmış bir sütunun adını alamaz; yazılırsa nedeni söylenir ve eski ad geri gelir
(veriler hiçbir zaman sütun değiştirmez). Bir faktör Nicel'den Nitel'e çevrilince çalışma
tablosundaki farklı değerleri seviye olur (ör. 40, 60, 80; 2'den az veya 50'den fazla farklı değer
varsa A, B) ve hücreler seviye metnine döner; tersinde sayısal seviyeler sayıya döner. Hiçbir seviyeye
uymayan değerler listelenir, nitel faktörün kare terimleri 'Modeli düzenle' modellerinden çıkarılır;
hepsi tek bir Geri al adımıdır. Yapıştırma ve içe aktarma binlik ayraçlı sayıları okur ("1.234,5" ve
"1,234.5" = 1234,5); tek ayraç ondalıktır ("1,5"), iki türlü okunabilen yazım ("12.34,5") nedeniyle
reddedilir. Kaydetme veya dışa aktarma başarısız olursa (dosya salt okunur ya da Excel'de açık,
sürücü yok) Türkçe neden gösterilir, eski dosya olduğu gibi kalır ve geçici dosya bırakılmaz; Kaydet
pencereleri geçerli bir dosya adı ("Örnek - Kimyasal ...") ve projenin ya da son kullanılan klasörü
(ilk kez Belgeler) önerir. UTF-8 BOM'lu .doeproj dosyası açılır. Çalışma tablosu 5000 deney x 30
yanıtta yaklaşık 1 saniyede açılır; hücre düzenleme, geri alma, yapıştırma ve Dahil/Hariç anında
uygulanır. Grafikler en az 300 piksel (kontur ve Sweet spot 380) yüksekliktedir, pencere küçükse sayfa
kaydırılır; başlıklar tek satırdır, katsayı grafiği terimleri faktör kısaltmalarıyla ve '*' korunarak
yazar. Proje ağacında uzun adlar ortadan kısaltılır (tam ad ipucunda). 1.6'dan itibaren yalnızca
büyük/küçük harf veya Türkçe harflerle ayrılan iki ad aynı sayılır ('Yield' varken 'yield', 'İz' varken
'iz', 'I' varken 'ı', 'Sıcaklık' varken 'SICAKLIK' reddedilir); böyle bir çift içeren eski projeler açılır,
yalnızca yeni yazılan veya değiştirilen ad denetlenir. Eski dosyalarda adın başında veya sonunda kalan
boşluklar açılırken silinir ve ad kullanıldığı her yerde (çalışma tablosu, modeller, formüller, yanıta
özel hariçler, hedefler, sınırlar, dağılımlar, kısıtlar) yeni adı alır; silme başka bir adla çakışacaksa
o ad olduğu gibi kalır ve doğrulama yinelenen adı bildirir. Ctrl+C sayıları tam duyarlıkla kopyalar;
kopyalanan bir blok tabloya geri yapıştırılınca değerler birebir aynı kalır.

**Veri güvenliği ve büyük tablolar (QA4):** bir faktörün veya yanıtın adı boş bırakılamaz (eski ad
geri gelir, veriler kaybolmaz); Tür, Dahil, Deney No, Deney Adı, Çalışma Sırası ve Std No (büyük/küçük
harf ve Türkçe harflerden bağımsız) yeni bir ad olarak alınamaz (eski projelerdeki bu adlar çalışmaya devam eder). İçe aktarmada hiçbir sütun sessizce atılmaz:
eşleşmeyen sütunlar ve tabloda olmayan yanıtlar bir notla bildirilir, aynı sütunu gösteren iki başlık
reddedilir. Nitel faktör seviyeleri yazarken, yapıştırırken, içe aktarırken ve Nicel'den Nitel'e
geçişte aynı kuralla eşlenir ('1,5' ve '2.50' = '2.5'; 100/3 kendi seviyesine). Ctrl+C sayıları tam
duyarlıkla kopyalar (yerine yapıştırmak değerleri değiştirmez); Geri al / Yinele seçili hücreyi korur;
hiçbir şeyi değiştirmeyen bir işlem (boş hücrede Delete, reddedilen değer) modeli silmez ve projeyi
değişmiş saymaz; Delete bir Deney Adı hücresini de temizler. Nitel faktörün Monte Carlo dağılımı
yalnızca 'Sabit'tir. Aynı proje dosyası başka bir pencerede kaydedilmişse Kaydet sorar (Üzerine yaz /
Farklı kaydet / Vazgeç). 50'den fazla noktalı grafiklerde noktalar numaralanmaz; kaydetmek grafikleri
yeniden çizmez. Rapor çalışma tablosunun ilk 100 deneyini gösterir (tamamı için Dışa aktar). LOO
çapraz doğrulamada kaldıracı 1 olan bir deney dışarıda bırakılınca kalanlardan tahmin edilemiyorsa Q2 tanımsızdır ('-') ve bir
uyarı gösterilir (önceki sürüm faktör kodlamasına bağlı bir sayı veriyordu).

**Yönlendirme ve yardım (1.1):** her pencerenin altındaki **Sonraki adım** çubuğu ne yapılacağını söyler;
henüz çalışamayacak düğmeler (Modeli uydur, Optimize et) devre dışıdır ve nedenleri altında yazar.
Bir yanıt için amaç seçince sınırlar ölçümlerden önerilir. Her ölçütün (R2, Q2, SD, istenebilirlik...)
üzerine gelince "ne anlama gelir / iyi değer" açıklaması çıkar; **?** düğmesi veya F1 pencerenin
kısa yardımını açar. Ctrl+Z / Ctrl+Y düzenlemeleri, yapıştırmayı, içe aktarmayı ve sihirbazı geri alır /
yineler. *Optimizasyon*'daki **Sweet spot** sekmesi iki faktör üzerinde tüm hedeflerin karşılandığı
bölgeyi yeşil gösterir; grafikte görünmeyen faktörlerin sabit tutulan değerleri projeyle kaydedilir
(1.6) ve Geri al ile geri alınır. **Rapor** (Ctrl+R) projeyi, tasarımı, modelleri, grafikleri ve optimumu Türkçe
bir HTML veya PDF raporuna yazar.

**Görünüm (2.0):** koyu bir zemin üzerinde canlı renkler: menü çubuğu, araç çubuğu, proje ağacı ve
durum çubuğu pencere yüzeyinden bir ton koyu; 1 piksellik ince kenarlıklar, köşe yarıçapı 2-4 piksel.
Her pencere türünün kendi rengi vardır (Faktörler camgöbeği, Yanıtlar turuncu, Çalışma tablosu yeşil,
Analiz mor, Optimizasyon pembe, Notlar sarı): sekmenin üst çizgisinde, sayfa başlığının yanındaki
şeritte ve simgesinde görünür. Ana düğmeler mordan camgöbeğine geçişlidir; odak, seçim ve etkin sekme
çizgisi mordur. Grafikler aynı canlı renk ailesini, kontur grafikleri algısal ve renkli `plasma`
ölçeğini kullanır. Etiketli araç çubuğu (Yeni tasarım, Aç, Kaydet, Çalışma tablosu, Analiz,
Optimizasyon, Rapor), solda proje ağacı, sekmeli pencereler ve altta durum çubuğu. Eski ayarlarda
kayıtlı tema adı ne olursa olsun bu tema açılır. Renkler
Windows'un açık/koyu ayarından bağımsızdır; tüm yazılar WCAG AA kontrast oranını (en az 4,5:1)
sağlar. Grafikler koyu temaya uyar, rapor her zaman beyaz kağıda basılır.

**Proje dosyası:** biçim 6'dır (Deney Adı, Dahil/Hariç, kısaltmalar, amaç; 1.5'ten itibaren nitel
faktörün seviye listesi `levels` ve projenin `constraints` listesi; 1.6'dan itibaren türetilmiş yanıtın
`formula`'sı, deney satırının yanıta özel `excluded_for` listesi ve Sweet spot'un sabit değerleri
`optimizer.held`; 2.0'da varsayılan istenebilirlik şemasının adı `distance` oldu). 1.0-1.6 projeleri
açılırken otomatik dönüştürülür (eski `design.constraints` projeye taşınır, eski şema adı `distance`
olur). 2.0 ile kaydedilen proje 1.6 ve öncesinde açılmaz. Komut satırı kullananlar için 2.0 notu:
eski `optimize` yapılandırmalarında `scheme` anahtarı varsa değeri `"distance"` (veya `"derringer"`)
olmalıdır; anahtar yazılmazsa varsayılan `distance`'tır.

**Kaynaktan çalıştırma / derleme (geliştirici):**

```
python -m pip install -e .[gui,test]      # PySide6, matplotlib, openpyxl
python -m doe_gui                         # uygulamayı başlat
powershell -ExecutionPolicy Bypass -File packaging/build.ps1          # dist/DeneyTasarlaVi-Setup-2.0.0.exe
powershell -ExecutionPolicy Bypass -File packaging/test_installer.ps1 # sessiz kur/başlat/kaldır testi
```

Derleme için PyInstaller ve Inno Setup 6 gerekir (`winget install --id JRSoftware.InnoSetup -e --scope user`).
`DeneyTasarlaVi.exe --selftest sonuc.json` örnek iş akışını kurulu programın içinde çalıştırıp komut
satırı sonuçlarıyla karşılaştırır.

### Komut satırı
Girdiler JSON, çıktılar CSV/JSON'dur. Dosyalardaki faktör değerleri doğal birimlerdedir; kodlama
(-1..+1) içeride yapılır.

```
python -m doe design   --config examples/design.json --out out/design.csv --info out/design_info.json
python -m doe designs  --config designs.json --out out/candidates.json
python examples/make_responses.py examples/design.json out/design.csv out/responses.csv
python -m doe fit      --config examples/fit.json --data out/responses.csv --out out/model.json
python -m doe optimize --model out/model.json --config examples/optimize.json --out out/result.json
```

Tüm adımları tek seferde çalıştırmak için: `python examples/run_example.py out` (dizin verilmezse
geçici bir dizin kullanılır). `out/` dizinini önce oluşturun ya da `run_example.py`'nin oluşturmasına
izin verin.

- `design`: `type` = `full_factorial`, `fractional_factorial` (`p`, isteğe bağlı `generators`),
  `plackett_burman` (`runs`), `ccd` (`variant` ccc/ccf/cci, `alpha`, `fraction_p`), `box_behnken`,
  `d_optimal` / `i_optimal` (`runs`, `model`, `levels`, `candidates`, `constraints`, `starts`, `seed`).
  Kategorik (nitel) faktörler 2-50 seviye alır (`"kind": "categorical", "levels": ["a", "b", "c"]`).
  Tam faktöriyel (karışık seviye) ve optimal tasarımlar her seviye sayısını, kesirli faktöriyel ve
  Plackett-Burman yalnızca 2 seviyeli kategorik faktörü kabul eder; CCD ve Box-Behnken yalnızca
  sürekli faktör kabul eder. k seviyeli faktör modelde k - 1 toplamı sıfır kontrast sütunudur
  (referans: ilk seviye); `fit` çıktısı bu durumda `column_names`, `level_effects` (her seviyenin
  etkisi) ve `reference_coefficients` (ilk seviyenin etkisi, SE, güven aralığı, p; 1.6) içerir. Ortak: `center_points`, `replicates`, `foldover`, `randomize`, `seed`, `model`,
  `constraints`: `[{"coefficients": {"Temperature": 1, "Time": 2}, "type": "<=", "rhs": 100}]` (gerçek
  birimler, yalnızca nicel faktörler, en çok 20). Optimal tasarımlar yalnızca uygun noktaları seçer;
  bir deneyi kısıt dışında kalan klasik tasarım hata verir. Hatalı kısıt ve `"type": "="` (eşitlik,
  desteklenmez) çıkış kodu 2 verir. Kısıtlı bölgenin köşeleri optimal tasarımların adaylarına eklenir;
  `--info` çıktısındaki `vertices` eklenen, aday sınırı yüzünden atılan ve sayım sınırı (10 000
  doğrusal sistem) yüzünden atlanan köşeleri bildirir (1.6). Kısıtlı
  bölgede aday ızgara modeli tahmin etmeye yetmezse 3, 5, 9 seviyeye inceltilir. Bölge, faktör
  aralıklarına göre model için çok küçükse (terimler tahmin edilebilir ama koşul sayısı 1e5'i aşar)
  hata bunu söyler ve aralıkları daraltmanızı önerir.
- Girdi denetimi: her ayarın türü denetlenir; metin olarak yazılmış sayılar (`"cv_groups": "5"`,
  `"low": "70"`) 1.5.0'daki gibi kabul edilir (sayı ise tam sayı olmalı; `"abc"`, `"nan"`, `true` hata
  verir; kısıt katsayıları sayı olmalıdır); boyutlar sınırlıdır (`doe/limits.py`: tasarım en çok
  10 000 deney, 20 merkez noktası, 10 tekrar, 100 000 aday nokta, 100 başlangıç, Monte Carlo en çok
  1 000 000 örnek; `designs` 1000 deneyden büyük adayı önermez). Hatalı veya fazla büyük girdi tek
  satırlık `error:` ve çıkış kodu 2 verir; beklenmeyen bir iç hata çıkış kodu 3 verir
  (`DOE_TRACEBACK=1` ayrıntıyı gösterir).
- `designs`: `{"factors": [...], "objective": "screening|characterization|rsm|robustness",
  "options": {...}}` amaca uyan aday tasarımları kurar ve karşılaştırır (toplam/tasarım deneyi, SD
  dağılımı: model, artık, saf hata, uyum eksikliği; I-optimallik; koşul sayısı) ve
  önerilen / alternatif / kriter karşılanmadı olarak gruplar (`doe/design/select.py`). Seçenekler:
  `center_points`, `replicates`, `model`, `max_runs`, `min_df`, `min_power` (%), `constraints`, `seed`,
  `starts` (kısıt dışında deneyi olan tasarım `skipped` listesine nedeniyle girer). Her adayın `request` alanı `design` komutuna verilince aynı tasarımı üretir; `power` en küçük
  terim gücüdür (%).
- `fit`: `responses`, `model` (linear/interaction/quadratic veya `["A","B","A*B","A^2"]`),
  isteğe bağlı `models` (yanıt başına terim listesi, ör. `{"Yield": ["A", "B", "A*B"]}`; listesi
  olmayan yanıt `model`'i kullanır), `method` (mlr/pls), `n_components`, `cv` (loo/kfold), `cv_groups`,
  `refine`. Veri CSV'sinde
  isteğe bağlı `include` sütunu: 0/false/no/excl/hariç olan satırlar modele katılmaz (boş = dahil).
  İsteğe bağlı `derived` (1.6): `{"Oran": "[Yield] / [Purity] * 100"}`, listelenen bir yanıtı faktör ve
  yanıt sütunlarından fitten önce hesaplar (veride sütunu gerekmez; aynı adlı bir sütun formülün
  değerleriyle değiştirilir, farklıysa stderr'e bir not yazılır). İsteğe bağlı `exclude` (1.6):
  `{"Yield": [3, 7]}`, 1'den başlayan veri satırlarını yalnızca o yanıtın fitinden çıkarır; çıktı bunu
  `excluded_for` olarak tekrarlar.
- `optimize`: `goals` (her yanıt için `goal` maximize/minimize/target, `low`, `target`, `high`,
  `weight`, `critical`, `shape`), `scheme` (distance/derringer; 2.0'dan önceki adı farklıydı), `bounds`
  (clip/penalty), `lower`, `upper`, `fixed`, `constraints` (design ile aynı biçim: optimum ve her başlangıç noktası içinde
  kalır; çıktıda her kısıtın optimumdaki `value` değeri), `monte_carlo` (`n`, `seed`, `residual_noise`,
  `distributions`; kısıtlar varsa kısıt dışı simülasyon hata sayılır, oranı `outside_constraints`).

### Algoritmalar
- **Tasarım**: tam faktöriyel; 2^(k-p) kesirli faktöriyel. Minimum
  aberasyonlu üreteçler, bit maskeli kelimeler üzerinde dal-sınır aramasıyla çevrimdışı üretilmiş
  bir tablodan okunur (`doe/design/ff_table.json`, yeniden üretmek için
  `python -m doe.design.gen_ff_table`). Tabloda olmayan boyutlar için süre sınırlı arama yapılır.
  Çözünürlük, tanım bağıntısı, kelime uzunluğu deseni ve üreteç kaynağı raporlanır; Plackett-Burman N=8..36
  (Sylvester, Paley I, Paley II; X'X = N I denetlenir); CCD CCC/CCF/CCI, varsayılan dönebilir alfa
  (2^(k-p))^(1/4); Box-Behnken; D- ve I-optimal: aday kümesi üzerinde en iyi iyileştirmeli nokta
  değişimi, %0,1 göreli kazanç durdurma kuralı, SVD ile log det, tekillik koruması
  (min özdeğer < 1e-17 veya koşul > 1e5) ve tohumlu yeniden başlatmalar. Tanılar: log det,
  D-verimliliği, G-verimliliği, koşul sayısı, serbestlik derecesi dağılımı (model = p-1, artık = n-p,
  saf hata = n - farklı nokta sayısı, uyum eksikliği = artık - saf hata).
- **Model**: MLR (SVD), PLS NIPALS (1e-10 yakınsama), çapraz doğrulamalı
  Q2 ile bileşen seçimi; ANOVA (uyumsuzluk ve saf hata); R2, R2adj, Q2 (LOO ve 7 gruplu k-katlı,
  tekrarlar aynı grupta); model geçerliliği = max(-0,2; 1 + 0,57647 log10 p_LOF);
  tekrarlanabilirlik = max(-0,2; 1 - MS_pe/MS_toplam); t tabanlı katsayı güven aralıkları, VIP,
  kaldıraç; hiyerarşiye uyan, Q2 ile geriye doğru eleme.
- **Optimizasyon**: uzaklık ölçekli istenebilirlik ([-100, 0] ölçeği,
  sınırların dışında doğrusal kuyruk, ağırlıklı aritmetik ortalama) ve klasik geometrik
  Derringer-Suich seçeneği; Numerical Recipes Nelder-Mead (1; 2; 0,5; 0,5), en fazla 5000
  değerlendirme; tasarım koşularından ve merkezden çoklu başlangıç; MT19937 ile Monte Carlo hata
  olasılığı (uniform/normal/üçgen/sabit faktör dağılımları, model serbestlik dereceli t gürültüsü).

Literatürün açık bıraktığı her nokta kodda "our choice" olarak belgelenmiştir.

### Kaynaklar
Box, Hunter & Hunter, *Statistics for Experimenters*; Montgomery, *Design and Analysis of
Experiments*; Box & Behnken 1960; Fries & Hunter 1980 (minimum aberasyon); Plackett & Burman 1946;
Fedorov 1972 (nokta değişimi); Atkinson, Donev & Tobias 2007 (optimal tasarım); Wold 1978 ve Wold
vd. 1984 (PLS, çapraz doğrulama); Derringer & Suich 1980 (istenebilirlik); Nelder & Mead 1965 ve
*Numerical Recipes* (simpleks).

### Yazar
**Fırat Tekmanlı** · [toklutimur@gmail.com](mailto:toklutimur@gmail.com) ·
[GitHub](https://github.com/toklutimur) · [LinkedIn](https://www.linkedin.com/in/tekmanli) ·
[YouTube](https://www.youtube.com/@toklutimuur)

Proje deposu: <https://github.com/toklutimur/deney-tasarla-vi>. Uygulamada *Yardım → Hakkında* aynı
bilgileri ve bağlantıları gösterir; başlangıç ekranının altında ve raporun her sayfasında
"Deney Tasarla Vi 2.0 — Fırat Tekmanlı" yazar.

### Lisans
MIT, Copyright (c) 2026 Fırat Tekmanlı (`LICENSE`). Akademisyenler ve öğrenciler dahil herkes
ücretsiz kullanabilir, değiştirebilir ve dağıtabilir; telif ve lisans notu korunmalıdır.

### Nasıl atıf yapılır
Ders veya araştırmada kullandıysanız lütfen şöyle atıf yapın (GitHub'daki *Cite this repository*
düğmesi `CITATION.cff` dosyasından aynı bilgiyi verir):

> Tekmanlı, F. (2026). *Deney Tasarla Vi (Design Your Experiment Vi)* (Sürüm 2.0.0) [Bilgisayar
> yazılımı]. https://github.com/toklutimur/deney-tasarla-vi

```bibtex
@software{tekmanli_deney_tasarla_vi_2026,
  author  = {Tekmanlı, Fırat},
  title   = {Deney Tasarla Vi (Design Your Experiment Vi)},
  version = {2.0.0},
  year    = {2026},
  license = {MIT},
  url     = {https://github.com/toklutimur/deney-tasarla-vi}
}
```

---

## English

### Purpose
`doe` is a Python Design-of-Experiments tool. It generates designs, fits models to the responses,
and uses desirability functions to find the best factor settings and the probability of failure at
those settings. The algorithms come from the published DoE literature (see *References* below).

### Install
You need Python 3.11+ (tested on 3.13), numpy and scipy, plus pytest for the tests.

```
python -m pip install -e .[test]
python -m pytest -q
```

It also runs without installing: call `python -m doe ...` from the repository root.

### Desktop application: Design Your Experiment Vi (Deney Tasarla Vi)
A Windows application for people who do not program: a start screen, a 5-step design
wizard, a project tree on the left and tabbed document windows (Factors, Responses, Worksheet,
Analysis, Optimisation, Notes). Every computation goes through the `doe` engine below, so results
equal the CLI's. The UI is Turkish.

**Install (user):** run `DeneyTasarlaVi-Setup-2.0.0.exe`. No admin rights are needed: it installs to
`%LOCALAPPDATA%\Programs\Deney Tasarla Vi`, adds a Start-menu (optionally desktop) shortcut and opens
`.doeproj` project files on double-click. Uninstall via Windows *Settings → Apps*. 2.0 installs side by
side with a version installed under the old name; its settings start fresh under the new name.

**Start screen (1.3):** three big tiles: **Yeni tasarım (sihirbaz)** (new design, wizard), **Proje aç**
(open) and **Örnek proje** (example); the recent projects below. The example loads the 3-factor chemical reaction (design and simulated measurements included);
press **Modeli uydur** on *Analiz* and **Optimize et** on *Optimizasyon*. In-app help: *Yardım → Hızlı
başlangıç*. Screenshots: `packaging/screenshots/`.

**Design wizard (1.3):** 5 steps, a chevron step bar on top (green: current, dark grey:
done, light grey: not yet) and Geri / İleri / Bitir / Kapat / Yardım (back / next / finish / close /
help). 1. **Amaç** (objective): Screening, System characterization, Optimization (RSM), Robustness
verification tiles with an explanation. 2. **Yanıtlar** (responses): name, abbreviation, unit,
condition, goal, min, target, max ("Ekle..." row, New / Edit / Delete). 3. **Faktörler** (factors):
name, abbreviation, unit, type (quantitative/qualitative), settings ("40 – 60" or "A, B, C"); optional
linear constraints on the experimental region (see below). 4. **Tasarım seç** (select
design): the designs that fit the objective, grouped Recommended / Alternative / Criteria not met,
compared by total and design runs, residual DF, **power (%)**, I-optimality and condition number; on the
right a filter (max runs, min DF, min power), centre points, design replicates and model; the DF breakdown (model,
residual, lack of fit, pure error) of the selected design. 5. **Özet** (summary). **Bitir** builds the
design (one undo step) and opens the worksheet. The wizard edits a copy of the project: **Kapat**
changes nothing; once you changed something, Kapat, Esc or the window's X ask first (**Vazgeç** stays in
the wizard, **Kapat** discards the input). Re-opened it is pre-filled from the project and asks before
measured data is discarded.

**Constraints on the experimental region (1.5):** when some factor combinations cannot be run, enter
linear constraints in the **Kısıtlar** table under the *Faktörler* window (or in the wizard's factor
step): a coefficient per quantitative factor, ≤ or ≥ and a limit, in natural units; the "Kısıt"
column shows the inequality as text (e.g. "Sıcaklık + 2 × Süre ≤ 200"). At most 20; a qualitative
factor cannot take part. The constraints restrict design and optimisation alike: D-/I-optimal designs
pick only feasible candidates (the feasible grid points plus the points where a constraint plane cuts
a grid line; when the box centre is outside, centre points move to the mean of the feasible
candidates). A classical design (factorial, CCD, Box-Behnken...) with a run outside a constraint
cannot be used; the wizard shows why. The optimum and every start lie inside the constraints
(retraction to the boundary plus a penalty, our choice). In Monte Carlo a sample outside the
constraints counts as a failure and their share is shown. The report lists the constraints and their
value at the optimum (on the boundary / inside). From 1.6 the vertices of the constrained region (points
where at least two constraint planes meet) are D-Optimal/I-Optimal candidates too: D-optimal designs put
their runs in the corners of the region. When counting them would take more than 10 000 linear systems
(e.g. more than 10 constraints on 6 factors) no vertex is added; the "Tasarım oluşturuldu" note says so,
and names vertices left out at the candidate cap. Contour and sweet-spot plots (in the report too)
hatch the region outside the constraints, the factors off the axes at their held values. An '='
(equality) constraint is not supported and is refused with the reason (our choice: an equality shrinks
the region to a line or plane where a linear model cannot be supported).

**Multi-level qualitative factors (1.5):** a qualitative factor takes 2 to 50 levels (settings:
"Water, Ethanol, Acetone"). A k-level factor enters the model as k - 1 sum-to-zero ("regular")
contrast columns; the first level is the reference and its effect is minus the sum of the others
(our choice: with 2 levels it is exactly the old -1/+1 coding). In ANOVA a qualitative main effect
has k - 1 degrees of freedom. The *Analiz* coefficient table has one row per non-reference level
("Solvent[Ethanol]") followed by "Solvent[Water] (referans)". The full factorial uses every level
combination and D-optimal every level; 2-level designs (fractional factorial, Plackett-Burman) and
CCD/BBD reject a qualitative factor with more than 2 levels and the wizard lists them as not
applicable with the reason. The optimiser tries every level combination (the "Sabit" column fixes a
level); the worksheet header tooltip lists the levels and an unknown level is rejected. From 1.6 the
reference row shows its standard error, confidence interval and p value too (also in the report and
the coefficient chart). Editing the level list (our choice): a text that is in both the old and the
new list keeps its runs, so a reorder moves no cell and only changes the reference (first) level; a
new text written in an old level's place renames that level, and its worksheet cells, the optimiser's
fixed level and the sweet spot's held value follow (with a note, one undo step). A level that runs
still use can be removed: the cells keep their text and the note lists them. In a CSV/Excel import an
empty qualitative cell is refused with the row number and the defined levels.

**Derived responses and per-response exclusions (1.6):** write a formula in the **Formül** column of
the *Yanıtlar* window, e.g. `[Yield] / [Purity] * 100` (numbers, `[name]` or a one-word name,
`+ - * /` and parentheses). The column is recomputed whenever one of its inputs changes (in the same
undo step); its header reads "= name", it is tinted and read-only (typing, paste and Delete skip it). A
broken formula, an unknown name, a qualitative factor or a cycle is refused with the reason; when an
input is deleted the column empties (no stale values are kept). A missing input or a division by zero
gives an empty cell. To leave a run out of one response's model only, right-click that response's cell
or press Ctrl+H: the cell counts as missing in that response's fit, the other responses keep the run.
On the command line these are the `derived` and `exclude` keys of `fit.json` (the numbers equal the
GUI's).

**Long runs and the PDF report (1.6):** D-Optimal designs, the wizard's design comparison, model
refinement, optimisation with Monte Carlo and building the report show a progress bar and an **İptal**
(cancel) button (Esc) in the status bar. Cancelling frees the window at once and says "Hesaplama iptal
edildi; proje değişmedi." (cancelled; the project is unchanged); the wizard has its own İptal and
**Yeniden hesapla** (recompute) buttons. The PDF report is written page by page without freezing the
window; every page has the report title (project name) and the date at the top and "Sayfa n / N"
(page n of N) at the bottom. Switching the theme is faster.

**Edit model (1.3):** **Modeli düzenle...** on *Analiz* opens a term checklist per response: tick the
terms to keep (select all, main effects only, **Tümünü geri al** = every response back to the 'Model:'
setting). An interaction or square without its lower terms (A*B without A) gives a warning. The change
is one undo step and is saved with the project; on the command line it is the `models` key of
`fit.json`.

**Power (1.3, our definition):** power of the two-sided t-test of each coefficient at alpha = 0.05 for
a coefficient of one residual SD in coded units (noncentral t, residual DF of the design); the wizard
shows the smallest value over the non-constant terms.

**Worksheet (1.3):** Exp No, Exp Name (N1..Nn, editable), Run Order, Incl/Excl, then factor columns
(blue headers) and response columns (green headers). An excluded run is grey and left out of the fit
(like the CLI's `include` column). Excel/CSV import and export carry the new columns. Qualitative levels
and experiment names round-trip as text ('01', '1,5', '001' stay as they are); an undefined level or an
empty factor cell is rejected at import with the row number, and so is an Exp No or Run Order value
that is not a whole number of 1 or more. A CSV saved by Turkish Excel (Windows-1254, ';'-separated) and
UTF-16 text are read too; a damaged .xlsx is refused with a Turkish message. A response cell holding
text instead of a number (e.g. '12,3 (tekrar)') is left out of the fit, and the Analiz window warns
which response and row it was. Paste starts in the column you selected: Exp Name takes text, Incl/Excl
takes Dahil/Hariç, evet/hayır, yes/no or 1/0; Exp No and Run Order cannot be changed. Renaming a factor
also renames it in the terms chosen with 'Modeli düzenle'.

**Small screens and long names:** every window is usable on a 1024 x 700 screen: control rows
wrap, a window that does not fit scrolls, *Optimize et* sits in the title row, and the project tree
keeps at least 160 pixels. Long names are shortened in the middle in tables and charts (the
full name is in the tooltip), and 'Modeli düzenle' shows terms with the factor abbreviations. Numbers
and words in the PDF report's tables are never split.

**Names, kind switches, files and large tables:** a factor or response cannot take the name of another
factor or response or of a reserved column; the edit is refused with the reason and the old name comes
back (data never moves between columns). Switching a factor from Nicel to Nitel turns the distinct
values of its worksheet column into its levels (e.g. 40, 60, 80; A, B when there are fewer than 2 or
more than 50) and the cells into level text; the reverse switch turns numeric levels into numbers.
Values that fit no level are listed, squares of a qualitative factor are dropped from the 'Modeli
düzenle' models; all of it is one undo step. Paste and import read numbers with thousands separators
("1.234,5" and "1,234.5" = 1234.5); a single separator is decimal ("1,5"), and a text that reads two
ways ("12.34,5") is refused with the reason. A failed save or export (read-only file, file open in
Excel, missing drive) gives a Turkish reason, leaves the old file untouched and no temporary file
behind; the save dialogs suggest a valid file name ("Örnek - Kimyasal ...") in the project's or the
last used folder (Documents at first). A .doeproj with a UTF-8 BOM opens. The worksheet opens in about
a second with 5000 runs x 30 responses; cell edits, undo, paste and Dahil/Hariç apply at once. Charts
are at least 300 px high (contour and sweet spot 380) and the page scrolls in a small window; titles
are one line, the coefficient chart writes terms with the factor abbreviations and keeps the '*'. Long
names in the project tree are shortened in the middle (full name in the tooltip). From 1.6 two names
that differ only in case or Turkish letters count as one ('yield' next to 'Yield', 'iz' next to 'İz',
'ı' next to 'I', 'SICAKLIK' next to 'Sıcaklık' are refused); older projects with such a pair still open,
only a new or edited name is checked. Leading or trailing spaces in names from older files are removed
on load, and the name changes everywhere it is used (worksheet, models, formulas, per-response
exclusions, goals, limits, distributions, constraints); when the stripped name would collide with
another, that name keeps its spaces and validation reports the duplicate. Ctrl+C copies numbers in full
precision; a copied block pasted back into the sheet keeps every value bit for bit.

**Data safety and large tables (QA4):** a factor or response name cannot be emptied (the old name comes
back, no data is lost); Tür, Dahil, Deney No, Deney Adı, Çalışma Sırası and Std No (in any case, with
or without Turkish letters) cannot be given as a new name (projects that already use them keep working). Import never drops a column silently: unmatched
columns and responses missing from the table are reported in a note, and two headers that mean the
same column are refused. Qualitative levels are matched by one rule when typing, pasting, importing
and switching Nicel to Nitel ('1,5' and '2.50' = '2.5'; 100/3 maps to its own level). Ctrl+C copies
numbers in full precision (pasting them back in place changes nothing); undo/redo keep the current
cell; an action that changes nothing (Delete on an empty cell, a refused value) keeps the fitted model
and the saved state; Delete also clears a Deney Adı cell. A qualitative factor's Monte Carlo
distribution is always 'Sabit'. Kaydet asks (Üzerine yaz / Farklı kaydet / Vazgeç) when another window
saved the same project file. Charts with more than 50 points do not number them, and saving does not
redraw the charts. The report shows the first 100 runs of the worksheet (export it for all). With LOO
cross-validation, when a left-out run with leverage 1 cannot be predicted from the others, Q2 is undefined ('-') with a warning
(the previous version gave a number that depended on the factor coding).

**Guidance and help (1.1):** the **Sonraki adım** (next step) bar at the bottom of every window says
what to do; buttons that cannot work yet (Modeli uydur, Optimize et) are disabled with the reason
underneath. Choosing a goal for a response suggests limits from the measurements. Every metric (R2, Q2,
DF, desirability...) has a "what it means / what is good" tooltip; the **?** button or F1 opens a short
window help. Ctrl+Z / Ctrl+Y undo/redo edits, paste, import and the wizard. The **Sweet spot** tab on
*Optimizasyon* colours the region of two factors where all goals are met; the held values of the
factors off the plot are saved with the project (1.6) and undo covers them. **Rapor** (Ctrl+R) writes
project, design, models, charts and optimum to a Turkish HTML or PDF report.

**Look (2.0):** vivid colours on a dark base: menu bar, toolbar, project tree and status bar a shade
darker than the window surface, 1 px borders, 2-4 px corner radii. Every window type has its own hue
(factors cyan, responses orange, worksheet green, analysis violet, optimisation pink, notes yellow),
shown as the top line of its tab, the bar beside its page title and its icon. Primary buttons are a
violet-to-cyan gradient; focus, selection and the active tab line are violet. Charts use the same vivid
family, contour plots the perceptual, colourful `plasma` map. A labelled toolbar (new design, open,
save, worksheet, analysis, optimisation, report), the project tree, tabbed windows and a status bar.
Whatever theme name older settings hold, this theme opens. Colours do not depend on the Windows light/dark setting; all
text meets WCAG AA contrast (at least 4.5:1). Charts follow the dark theme; the report is always
printed on white.

**Project file:** format 6 (exp name, incl/excl, abbreviations, objective; from 1.5 the level list
`levels` of a qualitative factor and the project's `constraints` list; from 1.6 a derived response's
`formula`, a run's per-response `excluded_for` list and the sweet spot's held values `optimizer.held`;
in 2.0 the default desirability scheme was renamed `distance`). 1.0-1.6 projects are converted on load
(an old `design.constraints` moves to the project, the old scheme name becomes `distance`). A project
saved by 2.0 does not open in 1.6 or earlier. A 2.0 note for CLI users: an old `optimize` config that
sets the `scheme` key must now say `"distance"` (or `"derringer"`); without the key the default is
`distance`.

**Run from source / build (developer):**

```
python -m pip install -e .[gui,test]      # PySide6, matplotlib, openpyxl
python -m doe_gui                         # start the app
powershell -ExecutionPolicy Bypass -File packaging/build.ps1          # dist/DeneyTasarlaVi-Setup-2.0.0.exe
powershell -ExecutionPolicy Bypass -File packaging/test_installer.ps1 # silent install/start/uninstall test
```

Building needs PyInstaller and Inno Setup 6 (`winget install --id JRSoftware.InnoSetup -e --scope user`).
`DeneyTasarlaVi.exe --selftest out.json` runs the example workflow inside the installed program and
compares it with the CLI path.

### Command line
Config goes in as JSON, results come out as CSV/JSON. Factor values in files are natural units;
the -1..+1 coding happens internally.

```
python -m doe design   --config examples/design.json --out out/design.csv --info out/design_info.json
python -m doe designs  --config designs.json --out out/candidates.json
python examples/make_responses.py examples/design.json out/design.csv out/responses.csv
python -m doe fit      --config examples/fit.json --data out/responses.csv --out out/model.json
python -m doe optimize --model out/model.json --config examples/optimize.json --out out/result.json
```

To run every step at once: `python examples/run_example.py out`. Without a directory argument it
uses a fresh temporary directory. For the manual commands above, create `out/` first.

- `design`: `type` = `full_factorial`, `fractional_factorial` (`p`, optional `generators`),
  `plackett_burman` (`runs`), `ccd` (`variant` ccc/ccf/cci, `alpha`, `fraction_p`), `box_behnken`,
  `d_optimal` / `i_optimal` (`runs`, `model`, `levels`, `candidates`, `constraints`, `starts`, `seed`).
  Categorical (qualitative) factors take 2-50 levels (`"kind": "categorical", "levels": ["a", "b", "c"]`).
  The full factorial (mixed levels) and optimal designs take any number of levels; fractional
  factorial and Plackett-Burman take 2-level categorical factors only; CCD and Box-Behnken take
  continuous factors only. A k-level factor is k - 1 sum-to-zero contrast columns in the model
  (reference: the first level); `fit` output then adds `column_names`, `level_effects` (the
  effect of every level) and `reference_coefficients` (effect, SE, CI and p of the first level; 1.6).
  Common: `center_points`, `replicates`, `foldover`, `randomize`, `seed`, `model`,
  `constraints`: `[{"coefficients": {"Temperature": 1, "Time": 2}, "type": "<=", "rhs": 100}]` (natural
  units, quantitative factors only, at most 20). Optimal designs pick feasible points only; a
  classical design with a run outside a constraint is an error. Malformed constraints and
  `"type": "="` (equality, not supported) exit with code 2. The vertices of the constrained region
  are added to the optimal designs' candidates; `vertices` in the `--info` output reports the added
  ones, those dropped at the candidate cap and those skipped at the count cap (10 000 linear
  systems; 1.6).
  In a constrained region the candidate grid is refined to 3, 5, 9 levels when it cannot estimate
  the model. A region too small for the model relative to the factor ranges (the terms are
  estimable but the condition number exceeds 1e5) gets an error that says so and suggests narrowing
  the factor ranges.
- Input checking: every setting is type-checked; numbers written as text (`"cv_groups": "5"`,
  `"low": "70"`) are accepted as in 1.5.0 (a count must be whole; `"abc"`, `"nan"`, `true` are errors;
  constraint coefficients must be numbers); sizes are capped (`doe/limits.py`: a design has
  at most 10 000 runs, 20 centre points, 10 replicates, 100 000 candidate points, 100 starts; Monte
  Carlo at most 1 000 000 samples; `designs` offers no candidate above 1000 runs). Malformed or
  oversized input gives one `error:` line and exit code 2; an unexpected internal error exits with
  code 3 (`DOE_TRACEBACK=1` shows the traceback).
- `designs`: `{"factors": [...], "objective": "screening|characterization|rsm|robustness",
  "options": {...}}` builds and compares the candidate designs for the objective (total/design runs,
  DF breakdown: model, residual, pure error, lack of fit; I-optimality; condition number) and groups
  them recommended / alternative / not_met (`doe/design/select.py`). Options: `center_points`,
  `replicates`, `model`, `max_runs`, `min_df`, `min_power` (%), `constraints`, `seed`, `starts` (a
  design with a run outside the constraints goes to `skipped` with the reason). Each candidate's `request` given to `design` rebuilds the same design; `power` is the smallest term power (%).
- `fit`: `responses`, `model` (linear/interaction/quadratic or `["A","B","A*B","A^2"]`),
  optional `models` (a term list per response, e.g. `{"Yield": ["A", "B", "A*B"]}`; a response without
  one uses `model`), `method` (mlr/pls), `n_components`, `cv` (loo/kfold), `cv_groups`, `refine`.
  Optional `include`
  column in the data CSV: rows with 0/false/no/excl/hariç are left out of the fit (empty = included).
  Optional `derived` (1.6): `{"Ratio": "[Yield] / [Purity] * 100"}` computes a listed response from the
  factor and response columns before the fit (the data needs no column for it; a column of that name
  is replaced by the formula's values, with a note on stderr when they differ). Optional `exclude`
  (1.6): `{"Yield": [3, 7]}` leaves those 1-based data rows out of that response's fit only; the
  output repeats it as `excluded_for`.
- `optimize`: `goals` (per response `goal` maximize/minimize/target, `low`, `target`, `high`,
  `weight`, `critical`, `shape`), `scheme` (distance/derringer; named differently before 2.0),
  `bounds` (clip/penalty), `lower`, `upper`, `fixed`, `constraints` (same form as in `design`: the optimum and every start stay inside;
  the output gives each constraint's `value` at the optimum), `monte_carlo` (`n`, `seed`,
  `residual_noise`, `distributions`; with constraints a sample outside them counts as a failure, share
  in `outside_constraints`).

### Algorithms
- **Designs**: full factorial. 2^(k-p) fractional factorial whose
  minimum-aberration generators are read from a table built offline by branch-and-bound search
  over bitmask words (`doe/design/ff_table.json`; rebuild with `python -m doe.design.gen_ff_table`).
  Sizes not in the table use a time-limited runtime search. It reports resolution, defining
  relation, word-length pattern and generator source. Plackett-Burman N=8..36
  (Sylvester, Paley I, Paley II, with an X'X = N I check). CCD CCC/CCF/CCI with rotatable alpha
  (2^(k-p))^(1/4) by default. Box-Behnken. D- and I-optimal designs by best-improvement point
  exchange over a candidate set: 0.1 % relative-gain stop, SVD log det, singularity guard
  (min eigenvalue < 1e-17 or cond > 1e5), seeded restarts. Diagnostics: log det, D-efficiency,
  G-efficiency, condition number, the DF breakdown (model = p-1, residual = n-p, pure error =
  n - number of distinct settings, lack of fit = residual - pure error).
- **Models**: MLR (SVD), PLS NIPALS (1e-10 convergence) with component
  selection by cross-validated Q2. ANOVA with lack of fit and pure error. R2, R2adj, Q2 (LOO and
  7-group k-fold, replicates kept together). Model validity = max(-0.2, 1 + 0.57647 log10 p_LOF).
  Reproducibility = max(-0.2, 1 - MS_pe/MS_total). t-based coefficient CIs, VIP, leverage.
  Backward elimination by Q2 that respects hierarchy.
- **Optimizer**: distance-scale desirability ([-100, 0] scale, linear tails
  beyond the limits, weighted arithmetic mean) plus a classic geometric Derringer-Suich option.
  Numerical Recipes Nelder-Mead (1, 2, 0.5, 0.5) with at most 5000 evaluations, multi-started from
  the design runs plus the centre. Monte Carlo probability of failure with MT19937
  (uniform/normal/triangular/fixed factor distributions, t noise with the model's residual df).

Every point the literature leaves open is documented in the code as "our choice".

### References
Box, Hunter & Hunter, *Statistics for Experimenters*; Montgomery, *Design and Analysis of
Experiments*; Box & Behnken 1960; Fries & Hunter 1980 (minimum aberration); Plackett & Burman 1946;
Fedorov 1972 (point exchange); Atkinson, Donev & Tobias 2007 (optimal design); Wold 1978 and Wold et
al. 1984 (PLS, cross-validation); Derringer & Suich 1980 (desirability); Nelder & Mead 1965 and
*Numerical Recipes* (simplex).

### Author
**Fırat Tekmanlı** · [toklutimur@gmail.com](mailto:toklutimur@gmail.com) ·
[GitHub](https://github.com/toklutimur) · [LinkedIn](https://www.linkedin.com/in/tekmanli) ·
[YouTube](https://www.youtube.com/@toklutimuur)

Repository: <https://github.com/toklutimur/deney-tasarla-vi>. In the app, *Yardım → Hakkında* (Help →
About) shows the same facts and links; the start screen and every report page carry
"Deney Tasarla Vi 2.0 — Fırat Tekmanlı".

### Licence
MIT, Copyright (c) 2026 Fırat Tekmanlı (`LICENSE`). Anyone, academics and students included, may use,
change and share it for free; keep the copyright and licence notice.

### How to cite
If you used it in teaching or research, please cite it as follows (GitHub's *Cite this repository*
button gives the same from `CITATION.cff`):

> Tekmanlı, F. (2026). *Deney Tasarla Vi (Design Your Experiment Vi)* (Version 2.0.0) [Computer
> software]. https://github.com/toklutimur/deney-tasarla-vi

```bibtex
@software{tekmanli_deney_tasarla_vi_2026,
  author  = {Tekmanlı, Fırat},
  title   = {Deney Tasarla Vi (Design Your Experiment Vi)},
  version = {2.0.0},
  year    = {2026},
  license = {MIT},
  url     = {https://github.com/toklutimur/deney-tasarla-vi}
}
```
