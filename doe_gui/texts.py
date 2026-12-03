"""Turkish user-facing texts: labels, design explanations, help, error messages."""

from __future__ import annotations

import re


from doe_gui import APP_NAME

# document windows of the main window, in the order of mainwindow.PAGE_CLASSES
SECTIONS = ["Başlangıç", "Faktörler", "Yanıtlar", "Çalışma Tablosu", "Analiz", "Optimizasyon", "Notlar"]
STATUS_SAVED = "Kaydedildi"
STATUS_UNSAVED = "● Kaydedilmemiş değişiklik"
STATUS_NOT_SAVED_YET = "Henüz kaydedilmedi"
STATUS_CANCELLED = "Hesaplama iptal edildi; proje değişmedi."
STATUS_STOPPING = "İptal edilen hesaplama durduruluyor; birkaç saniye sonra yeniden deneyin."
CANDIDATES_WAITING = ("İptal edilen hesaplama durduruluyor; durunca tasarım karşılaştırması kendiliğinden "
                      "başlayacak.")
CANDIDATES_CANCELLED = ("Tasarım karşılaştırması iptal edildi. Listeyi hesaplamak için 'Yeniden hesapla' düğmesine basın.")
GENERATE_CANCELLED = "Tasarım oluşturma iptal edildi; proje değişmedi."
# kontur / sweet spot: the shaded part of a plot that lies outside the project's constraints
INFEASIBLE_LABEL = "Kısıt dışı bölge (taralı)"
INFEASIBLE_NOTE = ("Taralı alan proje kısıtlarının dışında kalıyor (deney bölgesinin dışı); eksende olmayan "
                   "faktörler sabit değerlerinde alındı.")
INFEASIBLE_ALL_NOTE = ("Bu eksenler ve sabit değerlerle grafiğin tamamı kısıtların dışında kalıyor; sabit tutulan "
                       "faktörlerin değerlerini kısıtlara uyacak şekilde değiştirin.")
INFEASIBLE_ERROR_NOTE = "Kısıtlar geçersiz olduğu için kısıt dışı bölge gösterilmiyor: "
# D-Optimal / I-Optimal on a constrained region: corners of the region left out of the candidate set
VERTICES_DROPPED = ("Aday nokta sınırı ({cap}) dolduğu için kısıtlı bölgenin {n} köşe noktası aday kümeye "
                    "alınmadı.")
VERTICES_SKIPPED = ("Kısıt sayısı bu faktör sayısı için çok yüksek: kısıtlı bölgenin köşe noktaları aday kümeye "
                    "eklenmedi (sınır: {cap} denklem sistemi); tasarım ızgara ve kesim noktalarından seçildi.")

DESIGN_LABELS = {
    "full_factorial": "Tam faktöriyel",
    "fractional_factorial": "Kesirli faktöriyel",
    "plackett_burman": "Plackett-Burman",
    "ccd": "Merkezi kompozit (CCD)",
    "box_behnken": "Box-Behnken",
    "d_optimal": "D-optimal",
    "i_optimal": "I-optimal",
}

DESIGN_HELP = {
    "full_factorial": "Her faktörün alt ve üst seviyesinin tüm kombinasyonları denenir (2^k deney). "
                      "Ana etkiler ve tüm etkileşimler ayrı ayrı tahmin edilir. Az faktör (2-4) için idealdir.",
    "fractional_factorial": "Tam faktöriyelin seçilmiş bir kesri (2^(k-p) deney). Deney sayısı yarıya, dörtte "
                            "bire iner; bunun bedeli bazı etkileşimlerin birbirine karışmasıdır (çözünürlük). "
                            "Çok faktörlü tarama için uygundur.",
    "plackett_burman": "Çok sayıda faktörden önemli olanları en az deneyle ayıklamak için tarama tasarımı. "
                       "Yalnızca ana etkiler (doğrusal model) tahmin edilir.",
    "ccd": "Yanıt yüzeyi tasarımı: faktöriyel köşeler + eksenel (yıldız) noktalar + merkez noktalar. "
           "Kuadratik model ve optimizasyon için standart seçimdir. CCF: eksenel noktalar küp yüzlerinde "
           "(3 seviye); CCC: küpün dışında, dönüşlü; CCI: küpün içine sığdırılmış.",
    "box_behnken": "Yanıt yüzeyi tasarımı: her faktör 3 seviyede, köşe noktaları yok (uç kombinasyonlardan "
                   "kaçınır). Kuadratik model için CCD'ye göre genellikle daha az deney gerektirir.",
    "d_optimal": "Bilgisayarla seçilen tasarım: verilen deney sayısında model katsayılarının belirsizliğini "
                 "en aza indirir (det(X'X) en büyük). Düzensiz bölgeler, kategorik faktörler veya kısıtlı "
                 "deney bütçesi için uygundur.",
    "i_optimal": "Bilgisayarla seçilen tasarım: deney bölgesi boyunca ortalama tahmin varyansını en aza "
                 "indirir. Amaç iyi tahmin ve optimizasyon olduğunda D-optimale tercih edilir.",
}

MODEL_LABELS = {"linear": "Doğrusal", "interaction": "Etkileşimli", "quadratic": "Kuadratik"}
CCD_VARIANTS = {"ccf": "CCF (yüzey merkezli)", "ccc": "CCC (dairesel)", "cci": "CCI (iç)"}
METHOD_LABELS = {"mlr": "MLR (çoklu doğrusal regresyon)", "pls": "PLS (kısmi en küçük kareler)"}
CV_LABELS = {"loo": "Birini dışarıda bırak (LOO)", "kfold": "k-katlı gruplar"}
GOAL_LABELS = {"none": "Yok", "maximize": "Maksimize", "minimize": "Minimize", "target": "Hedef"}
DIST_LABELS = {"fixed": "Sabit", "normal": "Normal (sd)", "uniform": "Düzgün (±yarı genişlik)",
               "triangular": "Üçgen (±yarı genişlik)"}
RUN_TYPES = {"factorial": "Faktöriyel", "centre": "Merkez", "axial": "Eksenel", "edge": "Kenar",
             "optimal": "Optimal", "screening": "Tarama", "fraction": "Kesir", "imported": "İçe aktarılmış"}
KIND_LABELS = {"continuous": "Nicel (sürekli)", "categorical": "Nitel"}


def kind_label(kind: str, n_levels: int | None = None) -> str:
    """'Nicel (sürekli)' or 'Nitel (k seviye)' with the factor's real level count."""
    if kind == "categorical":
        return f"Nitel ({n_levels} seviye)" if n_levels else KIND_LABELS["categorical"]
    return KIND_LABELS.get(kind, "")

# --- design wizard ---------------------------------------------------------------------
WIZARD_STEPS = ["Amaç", "Yanıtlar", "Faktörler", "Tasarım seç", "Özet"]
OBJECTIVES = ("screening", "characterization", "rsm", "robustness")
OBJECTIVE_LABELS = {"screening": "Tarama", "characterization": "Sistem karakterizasyonu",
                    "rsm": "Optimizasyon (RSM)", "robustness": "Sağlamlık doğrulama"}
OBJECTIVE_TILES = {"screening": "Tarama", "characterization": "Sistem\nkarakterizasyonu",
                   "rsm": "Optimizasyon\n(RSM)", "robustness": "Sağlamlık\ndoğrulama"}
OBJECTIVE_HELP = {
    "screening": "Tarama, bir araştırmanın ilk aşamasıdır: amaç önemli nicel faktörleri ayıklamak ve nitel "
                 "faktörlerin en iyi ayarını bulmaktır. Tarama tasarımlarında varsayılan model doğrusaldır; "
                 "isterseniz etkileşim terimleri eklenebilir.\nTarama, sistem karakterizasyonu veya optimizasyona "
                 "geçmeden önce problemi sadeleştirir.",
    "characterization": "Sistem karakterizasyonu, tüm iki faktörlü etkileşimleri içeren modellerle sistemin "
                        "davranışını anlamayı hedefler. En etkili nicel faktörler ve nitel ayarlar incelenir; "
                        "makul bir deney sayısı için tercihen altıdan az faktör. Elde edilen modeller ayar noktası "
                        "kararlarında kullanılabilir.\nÖnce bir tarama tasarımı yapılması önerilir.",
    "rsm": "Optimizasyon / yanıt yüzeyi yöntemi (RSM), kuadratik modellerle yanıtları optimize etmeyi veya çelişen "
           "hedefler arasında en iyi uzlaşmayı bulmayı amaçlar. Tasarım, optimizasyon ve tasarım uzayı için "
           "kullanılabilecek iyi tahmin modellerine odaklanır.\nBirden çok hedef birleştirilebilir (maksimize, "
           "minimize veya bir aralıkta tutma).\nOptimizasyon çalışmaları çoğunlukla iki ile beş nicel faktörle "
           "yapılır; nitel faktörlerin en iyi ayarı genellikle taramada belirlenmiştir.",
    "robustness": "Sağlamlık doğrulama, seçilmiş bir çalışma noktasında faktörlerdeki küçük sapmaların yanıtları "
                  "şartname dışına çıkarıp çıkarmadığını sınar. Faktörler dar aralıklarda değiştirilir; doğrusal "
                  "model ve az deneyli tasarımlar (Frac Fac Res III, Plackett-Burman) kullanılır.",
}
DEFAULT_OBJECTIVE_MODEL = {"screening": "linear", "characterization": "interaction", "rsm": "quadratic",
                           "robustness": "linear"}
GROUP_LABELS = {"recommended": "Önerilen", "alternative": "Alternatif", "not_met": "Kriter karşılanmadı"}
CANDIDATE_HELP = {
    "full_fac": "Tam faktöriyel: seviyelerin tüm kombinasyonları (nicel faktör 2 seviyede, nitel faktör tüm "
                "seviyelerinde). Ana etkiler ve tüm etkileşimler birbirinden ayrı tahmin edilir.",
    "frac_fac": "Kesirli faktöriyel: tam faktöriyelin dengeli bir alt kümesi (iki seviye). Çözünürlük III'te ana "
                "etkiler iki faktörlü etkileşimlerle, IV'te etkileşimler kendi aralarında karışır. 2'den fazla "
                "seviyeli nitel faktörle kullanılamaz.",
    "frac_fac_v": "Kesirli faktöriyel, çözünürlük V veya üstü: ana etkiler ve tüm iki faktörlü etkileşimler "
                  "birbirinden ayrı (karışmasız) tahmin edilir.",
    "pb": "Plackett-Burman: çok sayıda faktörden önemli olanları en az deneyle ayıklayan tarama tasarımı; "
          "yalnızca ana etkiler, iki seviye (2'den fazla seviyeli nitel faktörle kullanılamaz).",
    "d_optimal": "D-Optimal: bilgisayarla seçilen tasarım; verilen deney sayısında katsayı belirsizliğini en aza "
                 "indirir. Nitel faktörler, kısıtlı bölgeler ve sınırlı deney bütçesi için uygundur.",
    "ccf": "CCF (yüzey merkezli kompozit): faktöriyel köşeler + küp yüzlerinde eksenel noktalar + merkez; her "
           "faktör 3 seviyede ve aralığın içinde kalır.",
    "ccc": "CCC (dairesel kompozit): eksenel noktalar küpün dışında (±α, dönüşlü); 5 seviye. Eksenel noktalar "
           "faktör aralığını aşar, bunun uygulanabilir olduğundan emin olun.",
    "bbd": "BBD (Box-Behnken): her faktör 3 seviyede, köşe noktaları yok; uç kombinasyonlardan kaçınır. En az 3 "
           "faktör gerekir.",
}
CANDIDATE_LABELS = {"full_fac": "Full Fac (2 seviye)"}
MIXED_FULL_LABEL = "Full Fac (karışık seviye)"   # a qualitative factor of more than 2 levels


def candidate_label(c: dict) -> str:
    """Technical abbreviations stay in their standard form (CCF, D-Optimal, Frac Fac Res V+)."""
    if c.get("key") == "full_fac" and "mixed" in str(c.get("label", "")):
        return MIXED_FULL_LABEL
    return CANDIDATE_LABELS.get(c.get("key"), c.get("label", ""))


_SKIP = [(r"have more than 2 levels", "2'den fazla seviyeli nitel faktörle kullanılamaz (iki seviyeli tasarım)"),
         (r"needs continuous factors", "nitel faktörle kullanılamaz"),
         (r"at least 3 factors|needs at least 3", "en az 3 faktör gerekir"),
         (r"at least 2 factors", "en az 2 faktör gerekir"),
         (r"constraints apply", "kısıt varken yalnızca D-Optimal kullanılabilir"),
         (r"outside the constraints", "bazı deneyleri kısıtların dışında kalıyor (kısıtlı bölgede D-Optimal "
                                      "kullanın)"),
         (r"no tabled", "bu faktör sayısı için uygun kesir yok"),
         (r"candidate grid|candidate set has", "aday nokta sayısı çok büyük"),
         (r"is more than|exceed|would have \d+ runs", "deney sayısı çok büyük"),
         (r"constrained region is too small relative", "kısıtlı bölge faktör aralıklarına göre çok küçük "
                                                         "(aralıkları daraltın)"),
         (r"constrained region cannot support", "kısıtlı bölge bu modeli desteklemiyor"),
         (r"singular", "model bu tasarımla tahmin edilemez"),
         (r"residual DF", "artık serbestlik derecesi yetersiz"),
         (r"runs >", "maks. deney sayısını aşıyor"),
         (r"^power ", "güç, istenen en düşük değerin altında")]


def candidate_reason(text: str) -> str:
    """Turkish reason for a skipped candidate or an unmet criterion (engine text is English)."""
    for pat, tr in _SKIP:
        if re.search(pat, text):
            return tr
    return "uygulanamaz"


def design_label(design: dict) -> str:
    """Short label of the design settings (``project.design``) for overviews and the summary."""
    if design.get("imported"):
        return f"içe aktarıldı ({design['imported']})"
    t = design.get("type")
    if t == "ccd":
        return str(design.get("variant", "ccc")).upper()
    return {"full_factorial": "Full Fac (2 seviye)", "fractional_factorial": "Frac Fac",
            "plackett_burman": "Plackett-Burman", "box_behnken": "BBD", "d_optimal": "D-Optimal",
            "i_optimal": "I-Optimal"}.get(t, str(t))


WIZARD_HELP = [
    "<p><b>Amaç</b>: çalışmanızın amacını seçin. Seçime göre önerilen model ve tasarımlar değişir: tarama "
    "(doğrusal), sistem karakterizasyonu (etkileşimli), optimizasyon (kuadratik), sağlamlık (doğrulama).</p>",
    "<p><b>Yanıtlar</b>: ölçeceğiniz sonuçları girin. 'Ekle...' satırına ad yazmak veya <b>Yeni...</b> yeni bir "
    "yanıt ekler. Amaç, Min, Hedef ve Maks optimizasyonda kullanılır; sonra da değiştirilebilir.</p>",
    "<p><b>Faktörler</b>: değiştireceğiniz ayarları girin. Ayarlar sütununa nicel faktör için alt ve üst değeri "
    "(ör. 40 – 60), nitel faktör için en az iki seviyeyi virgülle ayırarak (ör. A, B, C) yazın.</p>",
    "<p><b>Tasarım seç</b>: tablo, amacınıza uyan tasarımları karşılaştırır. <b>Önerilen</b> tasarım seçili gelir. "
    "<b>SD</b> artık serbestlik derecesidir (en az 1, tercihen 5+). <b>I-optimallik</b> ortalama tahmin "
    "varyansıdır (küçük iyi), <b>koşul sayısı</b> 1'e yakın olmalıdır. Sağdaki panelden merkez noktası ve modeli "
    "değiştirebilir, deney sayısına üst sınır koyabilirsiniz.</p>",
    "<p><b>Özet</b>: seçimlerinizi kontrol edin ve <b>Bitir</b>'e basın. Çalışma tablosu açılır; deneyleri "
    "Çalışma Sırası sütunundaki sırayla yapın.</p>",
]

# --- model editor (Analiz) -------------------------------------------------------------------
MODEL_EDITOR_HELP = ("<p>Soldan bir yanıt seçin, sağda o yanıtın modelinde kalacak terimleri işaretleyin. Her yanıtın "
                     "kendi modeli olabilir. Anlamsız terimleri çıkarmak Q2'yi genellikle "
                     "artırır; bir etkileşim veya kare terimi kalıyorsa ilgili ana etkiler de kalmalıdır. "
                     "<b>Tümünü geri al</b> bütün yanıtları 'Model:' ayarına döndürür. Değişiklik Düzen → Geri al "
                     "ile geri alınabilir.</p>")

# --- start screen ------------------------------------------------------------------------
TIPS_START = {
    "wizard": "<p><b>Yeni tasarım</b>: sihirbaz amaç, yanıtlar, faktörler ve tasarım seçimi adımlarıyla sizi "
              "yönlendirir; sonunda çalışma tablosu hazır olur.</p>",
    "open": f"<p>Kaydedilmiş bir {APP_NAME} projesini (.doeproj) açar.</p>",
    "example": "<p>Hazır bir örnek: 3 faktörlü kimyasal reaksiyon, tasarım ve (simüle) ölçümlerle. Analiz ve "
               "optimizasyonu denemek için.</p>",
}
START_STEPS = ("<ol><li><b>Yeni tasarım</b> sihirbazında amacı, ölçeceğiniz yanıtları ve faktörleri tanımlayın, "
               "önerilen tasarımı seçin.</li><li><b>Çalışma tablosu</b> açılır: deneyleri Çalışma Sırası'na göre "
               "yapın ve sonuçları yeşil başlıklı yanıt sütunlarına girin.</li><li><b>Analiz</b> penceresinde "
               "modeli uydurun, <b>Optimizasyon</b> penceresinde en iyi ayarları bulun, <b>Rapor</b> ile "
               "kaydedin.</li></ol><p>Soldaki proje ağacından her pencereye ulaşabilirsiniz. Ctrl+Z son "
               "değişikliği geri alır, F1 açık pencerenin yardımını gösterir.</p>")


def run_type_label(value: str) -> str:
    return RUN_TYPES.get(value, value)


QUICKSTART_HTML = """
<h2>Hızlı başlangıç</h2>
<ol>
<li><b>Örnek proje</b>: başlangıç ekranındaki <i>Örnek proje</i> kutusu 3 faktörlü kimyasal reaksiyon örneğini
yükler; tasarım ve (simüle) ölçümler hazırdır. Doğrudan <b>Analiz</b> ve <b>Optimizasyon</b> pencerelerine
geçebilirsiniz.</li>
<li><b>Yeni tasarım (sihirbaz)</b>: 5 adım. <b>Amaç</b> (tarama, karakterizasyon, optimizasyon, sağlamlık),
<b>Yanıtlar</b> (ad, birim, hedef), <b>Faktörler</b> (ad, birim, nicel/nitel, ayarlar ör. 40 – 60),
<b>Tasarım seç</b> (önerilen tasarım seçili gelir; deney sayısı, SD, I-optimallik ve koşul sayısı
karşılaştırılır) ve <b>Özet</b>. <b>Bitir</b> çalışma tablosunu oluşturur.</li>
<li><b>Çalışma Tablosu</b>: deneyleri <i>Çalışma Sırası</i>na göre yapın ve ölçümleri yeşil başlıklı yanıt
sütunlarına girin. Bir deneyi <i>Dahil/Hariç</i> sütunundan <b>Hariç</b> yaparsanız modele katılmaz.
Excel'den kopyala-yapıştır (Ctrl+V), .xlsx/.csv içe ve dışa aktarma desteklenir.</li>
<li><b>Analiz</b>: <b>Modeli uydur</b>. R2 (uyum), Q2 (tahmin gücü), model geçerliliği ve tekrarlanabilirlik
çubukları; katsayı grafiği, gözlenen-tahmin ve artık grafikleri ile ANOVA tablosu gösterilir.</li>
<li><b>Optimizasyon</b>: her yanıt için hedef (maksimize / minimize / hedef değer) ve sınırları girin,
<b>Optimize et</b>'e basın. En iyi ayarlar, tahminler, istenebilirlik ve hata olasılığı ile
seçtiğiniz iki faktör için kontur grafiği gösterilir.</li>
</ol>
<p>Projeyi <i>Dosya &rarr; Kaydet</i> ile <b>.doeproj</b> uzantılı bir dosya olarak saklayın;
<i>Dosya &rarr; Rapor oluştur</i> (Ctrl+R) sonuçları HTML veya PDF rapor olarak kaydeder.</p>
<p>Her pencerenin altındaki <b>Sonraki adım</b> çubuğu sizi yönlendirir. Bir değerin üzerine gelince ne anlama
geldiği görünür; <b>?</b> düğmesi veya F1 pencerenin yardımını açar. Ctrl+Z son değişikliği geri alır.</p>
"""

def _tip(title: str, meaning: str, good: str) -> str:
    """Rich-text tooltip: static Turkish text only (never project data)."""
    return f"<p><b>{title}</b></p><p>{meaning}</p><p><b>İyi değer:</b> {good}</p>"


# Tooltips for every metric and option: what it means / what is good.
TIPS = {
    "power": _tip("Güç (%) - bizim tanımımız", "Bir model katsayısı artık standart sapma kadar büyükse (kodlu "
                  "birimde 1σ), iki yönlü t-testinin bu etkiyi α = 0,05 düzeyinde anlamlı bulma olasılığı. "
                  "Sabit dışındaki terimlerin en küçüğü gösterilir; artık serbestlik derecesi yoksa '-'.",
                  "%80 veya üstü. Düşükse gerçek bir etki gözden kaçabilir: deney sayısını artırın."),
    "r2": _tip("R2 (uyum)", "Modelin ölçülen değerlerdeki değişimin ne kadarını açıkladığı (0-1).",
               "1'e yakın. 0,5'in altı zayıf bir modeldir. Tek başına yeterli değildir: Q2'ye de bakın."),
    "r2adj": _tip("R2 düzeltilmiş", "Terim sayısına göre düzeltilmiş R2; gereksiz terim eklemek onu düşürür.",
                  "R2'ye yakın olmalı. R2'den çok düşükse modelde gereksiz terimler vardır."),
    "q2": _tip("Q2 (tahmin gücü)", "Çapraz doğrulama ile ölçülür: model, görmediği bir deneyi ne kadar iyi "
               "tahmin ediyor (en fazla 1, negatif olabilir).",
               "0,5'in üzeri iyi, 0,9'un üzeri mükemmel. R2 ile farkı 0,2-0,3'ten küçük olmalı."),
    "validity": _tip("Model geçerliliği", "Uyum eksikliği testine dayanır: modelin hatası, tekrar deneylerinin "
                     "(saf hata) gösterdiği gürültüden büyük mü?",
                     "0,25'in üzeri. Altındaysa model bir şeyi kaçırıyor (eksik terim, aykırı değer). "
                     "Tekrar deneyi yoksa hesaplanamaz."),
    "reproducibility": _tip("Tekrarlanabilirlik", "Tekrar deneylerindeki (ör. merkez noktaları) dağılımın "
                            "toplam değişime oranından hesaplanır: aynı ayarda ölçüm ne kadar aynı çıkıyor?",
                            "0,5'in üzeri. Düşükse ölçüm gürültüsü büyüktür."),
    "n_terms": _tip("Model terimi sayısı", "Modelin katsayı sayısı (sabit, ana etkiler, etkileşimler, kareler).",
                    "Deney sayısından küçük olmalı; en az 3-5 deney fazlası güvenilir bir model verir."),
    "d_eff": _tip("D-verimlilik (%)", "Tasarımın model katsayılarını ne kadar kesin tahmin ettiğinin ölçüsü "
                  "(ideal ortogonal tasarıma göre).", "Yüksek olması iyi; %50'nin üzeri genellikle yeterli."),
    "g_eff": _tip("G-verimlilik (%)", "Deney bölgesindeki en kötü tahmin varyansının ideal değere oranı.",
                  "%50'nin üzeri iyi; düşükse bölgenin bir köşesinde tahminler belirsizdir."),
    "condition": _tip("Koşul sayısı", "Tasarım matrisinin ne kadar 'dengeli' olduğu; terimlerin birbirine "
                      "karışma derecesi.", "1'e yakın en iyisi. 10'un altı iyi, 100'ün üstü sorunludur."),
    "avg_pred_var": _tip("Ortalama tahmin varyansı", "Deney bölgesi boyunca tahminlerin ortalama belirsizliği "
                         "(hata varyansı biriminde).", "Küçük olması iyi; I-optimal tasarım bunu en aza indirir."),
    "resolution": _tip("Çözünürlük", "Kesirli faktöriyelde hangi etkilerin birbirine karıştığını gösterir.",
                       "III: ana etkiler etkileşimlerle karışır; IV: ana etkiler temiz; V ve üstü: "
                       "iki faktörlü etkileşimler de temiz."),
    "design_type": _tip("Tasarım türü", "Deney noktalarının nasıl seçileceği. Her türün açıklaması listede "
                        "üzerine gelince görünür.", "Optimizasyon için CCD veya Box-Behnken; kategorik faktör "
                        "varsa D-optimal; çok faktörlü tarama için kesirli faktöriyel veya Plackett-Burman."),
    "model": _tip("Model", "Doğrusal: yalnızca ana etkiler. Etkileşimli: + iki faktörlü etkileşimler. "
                  "Kuadratik: + kare terimleri (eğrilik, optimum noktası).",
                  "Optimum aramak için kuadratik; tarama için doğrusal veya etkileşimli."),
    "variant": _tip("CCD türü", "Eksenel (yıldız) noktaların yeri. CCF: küp yüzlerinde, 3 seviye. CCC: küpün "
                    "dışında. CCI: küpün içine sığdırılmış.", "Faktör sınırları aşılamıyorsa CCF (en güvenli seçim)."),
    "p": _tip("Üreteç sayısı (p)", "Kesirli faktöriyelde deney sayısı 2^(k-p) olur; p arttıkça deney azalır.",
              "Çözünürlük en az IV kalacak şekilde küçük p."),
    "pb_runs": _tip("Deney sayısı (Plackett-Burman)", "Tarama tasarımının deney sayısı (4'ün katı).",
                    "Otomatik: faktör sayısından büyük en küçük boyut."),
    "runs": _tip("Deney sayısı", "D/I-optimal tasarımda yapılacak deney sayısı.",
                 "Model terimi sayısından en az 3-5 fazla."),
    "center_points": _tip("Merkez noktası", "Tüm faktörlerin orta değerinde tekrarlanan deneyler. Ölçüm "
                          "gürültüsünü (tekrarlanabilirlik) ve eğriliği ölçmeye yarar.",
                          "3 (en az 2). Merkez noktası olmadan model geçerliliği hesaplanamaz."),
    "replicates": _tip("Tekrar sayısı", "Tüm tasarımın kaç kez tekrarlanacağı; deney sayısı aynı oranda artar.",
                       "Genellikle 1 (merkez noktaları tekrar görevini görür)."),
    "randomize": _tip("Deney sırasını rastgele yap", "Deneyler rastgele sırayla yapılır; zamanla değişen "
                      "etkiler (ısınma, malzeme partisi) sonuçlara karışmaz.", "Açık bırakın."),
    "seed": _tip("Rastgele tohum", "Aynı tohum aynı rastgele sırayı / aynı tasarımı verir.",
                 "Herhangi bir sayı; tekrar üretilebilirlik için değiştirmeyin."),
    "method": _tip("Yöntem", "MLR: klasik çoklu doğrusal regresyon. PLS: yanıtlar ve terimler birbiriyle "
                   "ilişkiliyse veya deney az ise daha kararlı.", "Tasarlanmış deneylerde MLR."),
    "cv": _tip("Çapraz doğrulama", "Q2'nin nasıl hesaplanacağı: her deney (LOO) veya her grup sırayla "
               "dışarıda bırakılıp kalanlardan tahmin edilir.", "LOO (birini dışarıda bırak) varsayılandır."),
    "cv_groups": _tip("Grup sayısı", "k-katlı çapraz doğrulamada deneylerin bölüneceği grup sayısı.", "7"),
    "refine": _tip("Modeli incelt", "Q2'yi düşürmeyen (önemsiz) terimleri hiyerarşiye uyarak çıkarır.",
                   "Açık: daha sade ve genellikle daha iyi tahmin eden bir model."),
    "goal": _tip("Amaç", "Yanıtla ne yapmak istediğiniz: maksimize, minimize veya belirli bir hedef değer. "
                 "'Yok' seçilen yanıt optimizasyona katılmaz.", "Her önemli yanıt için bir amaç seçin."),
    "low": _tip("Alt sınır", "Kabul edilebilir en düşük değer. Maksimize'de bunun altı 'başarısız' sayılır.",
                "Maksimize: alt sınır < hedef. Seçince ölçümlerden önerilen bir değer yazılır."),
    "target": _tip("Hedef", "Ulaşmak istediğiniz değer: bu değere ulaşan yanıt tam puan alır.",
                   "Gerçekçi bir değer (ölçülen aralığa yakın)."),
    "high": _tip("Üst sınır", "Kabul edilebilir en yüksek değer. Minimize'de bunun üstü 'başarısız' sayılır.",
                 "Minimize: hedef < üst sınır."),
    "weight": _tip("Ağırlık", "Yanıtın toplam istenebilirlikteki önemi (diğer yanıtlara göre).",
                   "1 (eşit önem). Daha önemli yanıta 2-5 verin."),
    "critical": _tip("Kritik", "İşaretli yanıt sınırların dışına çıkarsa optimum kabul edilmez; hata "
                     "olasılığında da bu yanıtlar sayılır.", "Güvenlik veya şartname yanıtları için işaretleyin."),
    "desirability": _tip("Toplam istenebilirlik", "Tüm hedeflerin ne kadar karşılandığının tek bir sayıyla "
                         "özeti (uzaklık ölçeği).", "0'a yakın: hedefler karşılanıyor. -100: sınırda. "
                         "Daha düşük: en az bir yanıt sınırın dışında."),
    "pof": _tip("Hata olasılığı", "Faktörler ayarlandığı değerden biraz saparsa (Monte Carlo) bir yanıtın "
                "sınırların dışına çıkma olasılığı.", "%1'in altı çok iyi, %5'in altı genellikle kabul edilir."),
    "mc_enabled": _tip("Monte Carlo", "Optimumda faktörlere rastgele sapmalar verilip yanıtlar binlerce kez "
                       "tahmin edilir; sınır dışına çıkanların oranı hata olasılığıdır.", "Açık bırakın."),
    "mc_n": _tip("Simülasyon sayısı", "Monte Carlo'da denenen rastgele nokta sayısı.",
                 "10 000 (daha fazlası daha kesin ama daha yavaş)."),
    "mc_seed": _tip("Tohum (Monte Carlo)", "Aynı tohum aynı simülasyonu verir.", "Değiştirmeyin."),
    "mc_noise": _tip("Artık gürültüsünü ekle", "Tahminlere modelin artık hatası kadar rastgele gürültü eklenir "
                     "(ölçüm tekrarlanabilirliği).", "Açık: gerçekçi hata olasılığı."),
    "mc_dist": _tip("MC dağılımı", "Faktörün optimum ayar etrafında nasıl sapacağı. Sabit: sapma yok. "
                    "Normal: standart sapma ile. Düzgün/Üçgen: ± yarı genişlik içinde.",
                    "Cihazınızın ayar hassasiyeti (ör. sıcaklık ±1 °C → Normal, sd 0,5)."),
    "mc_param": _tip("Parametre", "Normal için standart sapma (sd), Düzgün/Üçgen için yarı genişlik; faktörün "
                     "kendi biriminde.", "Gerçek ayar hassasiyeti; bilmiyorsanız küçük bir değer."),
    "limit_low": _tip("Alt sınır (faktör)", "Optimizasyonun bu faktör için arayacağı en düşük değer.",
                      "Boş: tasarım aralığı."),
    "limit_high": _tip("Üst sınır (faktör)", "Optimizasyonun bu faktör için arayacağı en yüksek değer.",
                       "Boş: tasarım aralığı."),
    "fixed": _tip("Sabit", "Faktörü bu değerde sabitler; optimizasyon onu değiştirmez.",
                  "Kategorik faktörde seviye adı (ör. 'A')."),
    "sweet_spot": _tip("Sweet spot", "Seçilen iki faktör üzerinde, her noktada kaç hedefin karşılandığı. "
                       "Yeşil: tüm hedefler; mavi: bazıları; kırmızı: hiçbiri.",
                       "Geniş bir yeşil bölge: süreç sapmalara karşı dayanıklıdır."),
    "cancel_job": _tip("İptal", "Süren hesaplamayı durdurur. Proje, hesaplama başlamadan önceki hâliyle kalır; "
                       "yarım kalan sonuç kullanılmaz.", "Kısayol: Esc (hesaplama sürerken)."),
    "exclude_for": _tip("Yanıttan hariç tut / dahil et", "Seçili yanıt hücrelerinin deneylerini yalnızca o "
                        "yanıtın modelinden çıkarır (yanıta özel hariç tutma); hücre üstü çizili ve gri "
                        "görünür, diğer yanıtların modelleri deneyi kullanmaya devam eder. Seçili hücrelerin "
                        "hepsi zaten hariçse yeniden dahil eder. Tüm yanıtlar için: Dahil/Hariç sütunu.",
                        "Yalnızca o yanıtta hatalı olduğu bilinen ölçümler için kullanın."),
    "formula": _tip("Formül (türetilmiş yanıt)", "Yanıt ölçülmez, diğer sütunlardan hesaplanır: sayılar, "
                    "faktör ve yanıt adları, + - * / ve parantez. Boşluk içeren adı köşeli parantezle yazın: "
                    "[Verim] / [Saflık] * 100. Çalışma tablosundaki sütun salt okunurdur ve bir ölçüm "
                    "değişince kendiliğinden güncellenir. Formülü silerseniz sütun, son değerleriyle ölçülen "
                    "bir yanıta döner.",
                    "Yalnızca nicel faktörler ve yanıtlar; nitel faktör ve döngü (yanıtın kendisine dayanması) "
                    "kullanılamaz."),
}

# Short explanation per page ('?' button / F1). Static HTML (no project data).
PAGE_HELP = {
    "StartPage": "<p><b>Yeni tasarım (sihirbaz)</b> ile başlayın: amaç, yanıtlar, faktörler ve tasarım seçimi "
                 "adım adım sorulur, sonunda çalışma tablosu açılır. <b>Proje aç</b> kayıtlı bir projeyi, "
                 "<b>Örnek proje</b> hazır bir kimyasal reaksiyon örneğini yükler.</p>"
                 "<p>Soldaki proje ağacından Faktörler, Yanıtlar, Çalışma tablosu, Analiz, Optimizasyon ve Notlar "
                 "pencerelerine ulaşılır. Ctrl+Z son değişikliği geri alır.</p>",
    "NotesPage": "<p>Projenize bir ad verin ve amaç, malzeme, ölçüm yöntemi gibi notları yazın. Genel bakış "
                 "projenin durumunu özetler.</p>",
    "FactorsPage": "<p><b>Faktör</b>, deneyde değiştirdiğiniz ayardır (sıcaklık, süre, malzeme...).</p>"
                   "<p><b>Nicel</b> faktör için Ayarlar sütununa en düşük ve en yüksek değeri (ör. 40 – 60) girin. "
                   "<b>Nitel</b> faktör (ör. tedarikçi A / B / C) için seviyelerin adlarını virgülle "
                   "ayırarak yazın; iki veya daha fazla seviye olabilir.</p>"
                   "<p>Aralık ne kadar genişse etkiler o kadar net görünür; ama güvenli ve uygulanabilir "
                   "sınırlar içinde kalın.</p>"
                   "<p><b>Kısıtlar</b>: bazı faktör kombinasyonları yapılamıyorsa (ör. yüksek sıcaklıkta uzun "
                   "süre) <b>Tasarım → Deney bölgesi kısıtı ekle</b> ile doğrusal bir kısıt girin: her nicel "
                   "faktörün katsayısı, ≤ veya ≥ ve sınır, gerçek birimlerle (ör. 1 × Sıcaklık + 2 × Süre ≤ "
                   "200); tablo bu pencerenin altında görünür. Kısıtlar tasarımı ve optimizasyonu "
                   "birlikte sınırlar: D-Optimal tasarım yalnızca kısıtlara uyan noktaları seçer, klasik "
                   "tasarımlar (CCD, faktöriyel...) bir deneyi kısıt dışında kalıyorsa kullanılamaz; "
                   "optimum her zaman kısıtların içindedir.</p>",
    "ResponsesPage": "<p><b>Yanıt</b>, her deneyde ölçtüğünüz sonuçtur (verim, safsızlık, maliyet...). Her yanıt "
                     "çalışma tablosunda yeşil başlıklı bir sütun olur. Amaç, Min, Hedef ve Maks optimizasyonda "
                     "kullanılır.</p>",
    "WorksheetPage": "<p>Deneyleri <b>Çalışma Sırası</b> sütunundaki sırayla yapın ve sonuçları yeşil başlıklı "
                     "yanıt sütunlarına yazın. Eksik ölçümleri boş bırakabilirsiniz. <b>Dahil/Hariç</b> sütununda "
                     "<b>Hariç</b> seçilen deney gri görünür ve modele katılmaz. Bir ölçümü yalnızca kendi yanıtının "
                     "modelinden çıkarmak için hücreyi seçip sağ tıklayın: <b>Yanıttan hariç tut / dahil et</b> "
                     "(Ctrl+H); hücre üstü çizili görünür. Başlığı <b>=</b> ile başlayan sütun formülle hesaplanır "
                     "(türetilmiş yanıt) ve elle değiştirilemez.</p><p>Excel'den kopyalayıp Ctrl+V ile "
                     "yapıştırabilir, .xlsx/.csv içe ve dışa aktarabilirsiniz. Ctrl+Z son değişikliği geri "
                     "alır, Ctrl+Y yineler.</p>",
    "AnalysisPage": "<p>Her yanıt için bir regresyon modeli uydurulur. Dört çubuk modelin kalitesini gösterir:</p>"
                    "<ul><li><b>R2</b> (uyum): 1'e yakın olmalı.</li><li><b>Q2</b> (tahmin gücü): 0,5'in "
                    "üzeri iyi; R2 ile farkı 0,3'ten küçük olmalı.</li><li><b>Model geçerliliği</b>: 0,25'in "
                    "üzeri.</li><li><b>Tekrarlanabilirlik</b>: 0,5'in üzeri.</li></ul>"
                    "<p><b>Katsayı grafiği</b>: mavi çubuklar anlamlı etkilerdir (güven aralığı sıfırı "
                    "içermiyor); gri olanlar gürültüden ayırt edilemez.</p>",
    "OptimizePage": "<p>Her yanıt için bir <b>amaç</b> seçin (maksimize / minimize / hedef). Seçince ölçülen "
                    "değerlerden önerilen sınırlar yazılır; isterseniz değiştirin. Ardından "
                    "<b>Optimize et</b>'e basın.</p><p><b>Toplam istenebilirlik</b> 0'a yakınsa tüm hedefler "
                    "karşılanıyor demektir. <b>Hata olasılığı</b>, faktörler biraz saparsa sonucun sınır dışına "
                    "çıkma olasılığıdır.</p><p><b>Sweet spot</b> sekmesi, seçtiğiniz iki faktör üzerinde tüm "
                    "hedeflerin karşılandığı bölgeyi yeşil gösterir. <b>Rapor oluştur</b> sonuçları HTML veya "
                    "PDF olarak kaydeder.</p>",
}

# engine messages (English) -> Turkish; first match wins, the original text is kept as detail
_PATTERNS = [
    (r"high must be greater than low", "Üst değer alt değerden büyük olmalı."),
    (r"factor names must be unique", "Faktör adları benzersiz olmalı."),
    (r"needs continuous factors", "Bu tasarım türü yalnızca sürekli faktörlerle çalışır; kategorik faktör "
                                  "için tam/kesirli faktöriyel, Plackett-Burman veya D-optimal seçin."),
    (r"is a 2-level design", "Bu tasarım iki seviyelidir; 2'den fazla seviyeli nitel faktör için tam faktöriyel "
                             "veya D-optimal seçin."),
    (r"take exactly their own number of levels", "Tam faktöriyelde nitel faktör kendi seviye sayısıyla yer alır."),
    (r"a categorical factor needs 2 to", "Nitel faktörün en az 2 seviyesi olmalı (en çok 50)."),
    (r"categorical levels must be distinct", "Nitel faktörün seviyeleri birbirinden farklı olmalı."),
    (r"level combinations of the categorical", "Nitel faktörlerin seviye kombinasyonu çok fazla: bazı nitel "
                                               "faktörleri Optimizasyon'da 'Sabit' sütunuyla bir seviyeye sabitleyin."),
    (r"can only be fixed at one of its levels", "Nitel faktör yalnızca seviyelerinden birine sabitlenebilir."),
    (r"not a level code", "Nitel faktörün değeri seviyelerinden biri değil."),
    (r"runs cannot support .* model terms", "Deney sayısı model terim sayısından az olamaz; deney sayısını "
                                            "artırın veya daha basit bir model seçin."),
    (r"central composite design needs at least 2", "Merkezi kompozit tasarım en az 2 faktör gerektirir."),
    (r"Box-Behnken needs at least 3", "Box-Behnken tasarımı en az 3 faktör gerektirir."),
    (r"need 0 <= p < k|is impossible", "Kesirli faktöriyel bu faktör sayısı ve üreteç sayısı (p) ile "
                                       "oluşturulamıyor; p'yi küçültün."),
    (r"exceed the largest Plackett-Burman|holds at most|Plackett-Burman size",
     "Plackett-Burman tasarımı bu faktör / deney sayısıyla oluşturulamıyor."),
    (r"constraints remove every candidate", "Kısıtlar tüm aday noktaları dışarıda bırakıyor."),
    (r"outside the constraints", "Bu tasarımın bazı deneyleri kısıtların dışında kalıyor; klasik tasarımlar "
                                 "deneylerini kaydıramaz. Kısıtlı bölge için D-Optimal (veya I-Optimal) seçin."),
    (r"no feasible factor setting", "Kısıtlar, optimizasyon sınırları içinde hiçbir faktör ayarına izin "
                                    "vermiyor; kısıtları veya alt/üst sınırları gevşetin."),
    (r"no point inside the factor ranges", "Bir kısıt faktör aralıkları içinde hiçbir noktada sağlanamıyor; "
                                           "katsayıları veya sınırı düzeltin."),
    (r"constraint \d+: equality constraints", "Eşitlik kısıtı (=) desteklenmiyor: deney bölgesini hacimsiz "
                                              "bırakır ve üzerinde hiçbir model tahmin edilemez. Faktörü sabit "
                                              "tutun veya aralarında küçük bir fark olan bir ≤ ve bir ≥ kısıtı "
                                              "girin."),
    (r"constraint \d+: .*qualitative", "Nitel faktör bir kısıtta kullanılamaz."),
    (r"constraint \d+: .*is not a factor", "Kısıtta tanımlı olmayan bir faktör var."),
    (r"constraint \d+: every coefficient is 0", "Kısıtta en az bir faktörün katsayısı sıfırdan farklı olmalı."),
    (r"constraints: .*at most", "Çok fazla kısıt: en çok 20 kısıt girilebilir."),
    (r"constrained region is too small relative", "Kısıtlı bölge, faktör aralıklarına göre bu model için çok küçük: "
                                                   "aday noktalar her terimi tahmin edebiliyor, ancak tahmin çok "
                                                   "kararsız olur (kodlu bilgi matrisinin koşul sayısı 1e5'i aşıyor). "
                                                   "Faktörlerin alt/üst değerlerini kısıtlı bölgeye doğru daraltın "
                                                   "veya daha basit bir model seçin."),
    (r"constrained region cannot support", "Kısıtlı bölge bu modeli desteklemiyor: kısıtların bıraktığı alanda "
                                           "bazı model terimleri tahmin edilemez. Daha basit bir model seçin "
                                           "veya kısıtları gevşetin."),
    (r"is more than the largest allowed|more than the largest exchange allowed",
     "Bir ayar izin verilen en büyük değeri aşıyor (deney, merkez noktası, tekrar, aday nokta veya Monte "
     "Carlo örnek sayısı). Değeri küçültün veya daha az faktör / seviye kullanın."),
    (r"runs is more than the \d+ runs a candidate may have", "Bu tasarım çok fazla deney gerektiriyor; "
                                                             "sihirbaz bu kadar büyük tasarımları önermez."),
    (r"must be a whole number|must be a finite number|must be an object|must be a list|must be a text",
     "Bir ayarın türü yanlış (ör. sayı yerine metin)."),
    (r"no X variation left", "PLS: yanıtla ilişkili X varyansı kalmadı; daha az bileşen veya MLR deneyin."),
    (r"singular|Singular", "Matris tekil: tasarım bu modeli tahmin etmeye yetmiyor. Daha basit bir model "
                           "veya daha fazla deney seçin."),
    (r"fewer than 2 observations", "Bu yanıt için en az 2 ölçüm gerekli."),
    (r"maximize needs low < target", "Maksimize hedefi için alt sınır hedef değerden küçük olmalı."),
    (r"minimize needs target < high", "Minimize hedefi için hedef değer üst sınırdan küçük olmalı."),
    (r"target needs low < high", "Hedef türü için alt sınır üst sınırdan küçük olmalı."),
    (r"strictly between low and high", "Hedef değer alt ve üst sınırın arasında olmalı."),
    (r"weight must be positive", "Ağırlık pozitif olmalı."),
    (r"unknown level", "Çalışma tablosunda kategorik faktör için tanımsız bir seviye var."),
    (r"set point \(mode\) must lie", "Üçgen dağılımda ayar noktası sınırların içinde olmalı."),
    (r"PLS needs a constant", "PLS için model sabit terim ve en az bir başka terim içermeli."),
]


# Engine messages translated in full (the name they quote is kept, the English text is not shown)
_FULL = [
    (r"categorical factor (.+) only supports a fixed distribution",
     "Nitel faktör '{0}' Monte Carlo'da yalnızca 'Sabit' dağılım alabilir; seviyeler arasında sapma tanımlı "
     "değildir. Optimizasyon penceresinde bu faktörün dağılımını 'Sabit' yapın."),
]


def error_message(exc: BaseException) -> str:
    """Turkish explanation for an engine/input exception (never a traceback)."""
    text = str(exc).strip() or exc.__class__.__name__
    if exc.__class__.__name__ in ("ProjectError", "EngineInputError"):
        return text
    # by name, not isinstance: importing numpy here would load it before the window appears
    if type(exc).__name__ == "LinAlgError":
        return ("Sayısal hata: matris tekil veya kötü koşullu. Tasarım bu modeli tahmin etmeye yetmiyor "
                f"olabilir.\n\nAyrıntı: {text}")
    if isinstance(exc, MemoryError):
        return "Bellek yetersiz: daha küçük bir hesaplama deneyin."
    if isinstance(exc, OSError):
        # a file operation that did not go through project.file_error: still Turkish (QA3 D3)
        from doe_gui.project import file_error

        return str(file_error(exc, getattr(exc, "filename", None), writing=None))
    for pat, tr in _FULL:
        m = re.search(pat, text)
        if m:
            return tr.format(*m.groups())
    for pat, tr in _PATTERNS:
        if re.search(pat, text):
            return f"{tr}\n\nAyrıntı (motor): {text}"
    if isinstance(exc, (ValueError, KeyError)):
        return f"Hesaplama yapılamadı.\n\nAyrıntı (motor): {text}"
    return f"Beklenmeyen bir hata oluştu ({exc.__class__.__name__}).\n\nAyrıntı: {text}"
