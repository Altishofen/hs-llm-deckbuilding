# LLM Seçimi ve Bütçe Tahmini (`docs/models.md`)

**Sorumlu:** R3 (LLM entegrasyonu)  
**Durum:** Hafta 1 taslağı — API anahtarları alındıktan ve test çağrısı yapıldıktan sonra kesinleştirilecek  

---

## 1. Seçim Kriterleri
1. **Yapısal JSON çıktısı (`JSON mode`):** `analysis` + `changes` şemasına uygun geçerli JSON üretebilme.
2. **Bağlam uzunluğu (Context Window):** Özellikle **Prompt B** (`card_text` + aday kart havuzu) uzun olacağı için en az 32k–128k token desteklemesi.
3. **Maliyet ve erişilebilirlik:** ~160 çalıştırma (+ doğrulama tekrarları) için öğrenci bütçesine uygun olması.
4. **Tekrarlanabilirlik:** `temperature = 0` ayarlanabilmesi ve tam model sürüm kimliğinin (`model` alanı) kaydedilebilmesi.

---

## 2. Aday Modeller (1 Kapalı + 1 Açık Kaynak)

> **Not:** Ekip hangi API sağlayıcılarında kredi/ücretsiz kota olduğuna göre aşağıdaki adaylardan ikisini seçip **tam sürüm adını** (ör. snapshot ID) buraya sabitleyecektir.

| Rol | Önerilen Aday | Sağlayıcı | Bağlam | JSON Modu | Tahmini Fiyat (1M token) |
|---|---|---|---|---|---|
| **Model 1 (Kapalı)** | Örn. OpenAI / Anthropic / Google Gemini güncel orta-üst model (ör. *GPT-6.2 Sol*, *Claude Sonnet 5.5* veya *Gemini Pro/Flash*) | Resmi API | ≥ 128k | Destekliyor | ~\$0.75–\$2.00 giriş / ~\$3.75–\$12.00 çıkış |
| **Model 2 (Açık Kaynak)** | Örn. *DeepSeek V4.1*, *Qwen* veya *Llama* güncel büyük açık ağırlıklı model | OpenRouter / DeepSeek / Together API | ≥ 64k–128k | Destekliyor | ~\$0.10–\$0.40 giriş / ~\$0.30–\$1.20 çıkış (ücretsiz katmanlı seçenekler mevcut) |

### Kesinleştirilecek Kayıt Alanları (Rapor İçin Zorunlu)
- **Model 1 tam kimlik / versiyon:** `_doldurulacak_`
- **Model 2 tam kimlik / versiyon:** `_doldurulacak_`
- **Sıcaklık (`temperature`):** `0.0` (sabit)
- **Sağlayıcı / endpoint:** `_doldurulacak_`

---

## 3. Bütçe Tahmini (~160 Çalıştırma)

Deney düzeni: `~40 deste × 2 model × 2 prompt = ~160 çalıştırma`. Validator geri bildirim döngüsü (en fazla 3 deneme) ve pilot denemeler için ortalama **1.4× çarpan** varsayalım (~224 istek):

- **Prompt A (`names_only`):**
  - Deste başına giriş: ~500 token · Çıkış: ~400 token
  - 80 çalıştırma × 1.4 = 112 çağrı → ~56k giriş + ~45k çıkış token
- **Prompt B (`card_text` + filtrelenmiş aday havuzu, ör. ~120–180 kart):**
  - Deste başına giriş: ~3.500–5.000 token · Çıkış: ~400 token
  - 80 çalıştırma × 1.4 = 112 çağrı → ~450k–560k giriş + ~45k çıkış token
- **Toplam tahmini hacim (pilot + önbellek öncesi üst sınır):** ~600k giriş + ~90k çıkış token.
- **Tahmini toplam API maliyeti:** Seçilen modele bağlı olarak yaklaşık **\$1 – \$5 USD** (önbellek ve `--dry-run` modu sayesinde geliştirme aşaması maliyeti sıfıra yakın tutulacaktır).

---

## 4. Hafta 1 Test Kontrol Listesi (R3)
- [ ] `.env` dosyasına `MODEL_A_API_KEY` ve `MODEL_B_API_KEY` eklendi (`.env` kesinlikle commit edilmeyecek).
- [ ] Her iki modele basit JSON test çağrısı yapıldı ve yanıt doğrulandı.
- [ ] Kesin model adları/versiyonları ve gerçek birim fiyatları yukarıdaki tabloya yazıldı.
