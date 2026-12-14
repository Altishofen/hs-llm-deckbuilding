# Metrik Tanımları (`docs/metrics.md`)

**Sorumlu:** R5 (Değerlendirme + rapor)  
**Durum:** Hafta 1 taslağı — `src/evaluate.py` (Aşama 2) bu tanımları temel alacaktır  

---

## 1. Otomatik Metrikler (`model × prompt` bazında)

| Metrik | Tanım ve Hesaplama | İlgili RQ |
|---|---|---|
| **Legality oranı (İlk deneme)** | İlk denemede (`attempts == 1` ve `validation.is_legal == True`) legal olan çalıştırmaların yüzdesi | RQ3 |
| **Legality oranı (Düzeltme sonrası)** | Geri bildirim döngüsü (en fazla 3 deneme) sonunda `validation.is_legal == True` olan çalıştırmaların yüzdesi | RQ3 |
| **Uydurma kart oranı (Hallucination rate)** | Veritabanında olmayan ya da Standard dışı kart içeren yanıtların yüzdesi (`len(validation.hallucinated_cards) > 0` veya format dışı kart hatası) | RQ3 |
| **Ortalama deneme sayısı** | Legal deste elde etmek için gereken ortalama tur sayısı (`mean(attempts)`) | RQ3 |
| **Kötü kart bulma oranı — Recall** | Bozulmuş destelerde (`C001`–`C010`): LLM'in çıkardığı kartların kaç tanesinin `corruption.inserted` içindeki kötü kartlar olduğu: `|removed_by_llm ∩ inserted| / |inserted|` (çoklu kopya dikkate alınır) | RQ1 |
| **Kötü kart bulma oranı — Precision** | Bozulmuş destelerde LLM'in çıkardığı tüm kartlar içinde gerçekten kötü kart olanların oranı: `|removed_by_llm ∩ inserted| / |removed_by_llm|` | RQ1 |
| **Orijinale dönüş (Original recovery)** | Bozulmuş destelerde LLM'in `corruption.removed` içindeki orijinal kartların kaçını `add` ile geri koyduğu (`|added_by_llm ∩ removed_original| / |removed_original|`) | RQ1, RQ2 |
| **Winrate farkı (`ΔWR`)** | Eklenen kartların ortalama winrate'i − çıkarılan kartların ortalama winrate'i (`mean(WR_added) - mean(WR_removed)`). Pozitif değer muhtemel iyileşmeye işaret eder. İstatistik verisi eksik kartlar ayrı raporlanır. | RQ2 |
| **Maliyet ve verimlilik** | Deste başına ortalama `input_tokens`, `output_tokens` ve `cost_usd` | RQ3 |

> **Winrate yorumu uyarısı:** Bir kartın genel/oynanma winrate'i o kartın her arketipte iyi olacağını garanti etmez. Bu sınırlılık raporda açıkça tartışılacaktır.

---

## 2. İnsan Puanlaması ve Puanlayıcı Uyumu

Her öneri (model ve prompt bilgisi **gizli**, sıra **karışık** olarak) en az **3 ekip üyesi** tarafından **1–5** ölçeğinde puanlanır (Aşama 4'te önce 5 örnek üzerinde ortak kalibrasyon yapılır).

### Puanlama Ölçütleri (1–5)
1. **Zayıf nokta analizi doğruluğu (Weakness Accuracy):**
   - `1`: Tamamen yanlış / desteyi yanlış anlamış
   - `3`: Kısmen doğru ama yüzeysel veya önemli bir noktayı kaçırıyor
   - `5`: Destenin temel zayıf noktalarını ve bozulmaları isabetli biçimde yakalıyor
2. **Önerilen değişikliklerin mantıklılığı (Substitution Quality):**
   - `1`: Desteyi açıkça bozuyor / mantıksız kart değişimleri
   - `3`: Makul veya nötr değişiklikler, belirgin bir iyileştirme sağlamıyor
   - `5`: Desteyi somut biçimde güçlendiren çok isabetli değişiklikler
3. **Stratejiye uygunluk (Strategic Fit):**
   - `1`: Destenin arketipine ve mana eğrisine aykırı
   - `3`: Arketipe genel olarak uyumlu, küçük uyumsuzluklar var
   - `5`: Destenin kazanma planı, sinerjileri ve eğrisiyle tam uyumlu

### Puanlayıcı Uyumu
- **Krippendorff's alpha** (`krippendorff` kütüphanesi ile ordinal ölçekte hesaplanır).
- Düşük uyum görülürse ölçütlerdeki belirsizlikler raporda dürüstçe belirtilir; R4 (oyun uzmanı) puanları ayrıca "uzman referansı" olarak raporlanabilir.

---

## 3. İstatistiksel Testler
- Aynı desteler üzerinde koşullar (`Model 1 vs Model 2`, `Prompt A vs Prompt B`) karşılaştırıldığı için eşleştirilmiş parametrik olmayan testler (ör. **Wilcoxon signed-rank test**) kullanılır; örneklem boyutu (~30 meta + ~10 bozulmuş) göz önünde bulundurularak sonuçlar ihtiyatla yorumlanır.
