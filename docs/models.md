# LLM Seçimi ve Bütçe Tahmini (`docs/models.md`)

**Sorumlu:** R3 (LLM entegrasyonu)  
**Durum:** Modeller, bütçe ve canlı API smoke testleri **tamamlandı (2026-12-30)**  

---

## 1. Seçim Kriterleri
1. **Yapısal JSON çıktısı (`JSON mode`):** `schemas/suggestion.schema.json` içindeki `analysis` + `changes` şemasına uygun geçerli JSON üretebilme.
2. **Bağlam uzunluğu (Context Window):** Özellikle **Prompt B** (`card_text` + aday kart havuzu + matchup bağlamı) uzun olacağı için yüksek bağlam penceresi.
3. **Maliyet ve erişilebilirlik:** ~156 ana çalıştırma + ~36–72 ablation çağrısı için öğrenci bütçesine uygun olması ve yerel GPU gerektirmeden resmi API'ler üzerinden erişilebilmesi.
4. **Tekrarlanabilirlik:** `temperature = 0.0` (ana deneyler) ve `0.7` (ablation) ayarlanabilmesi ve tam model sürüm kimliğinin (`model` alanı) kaydedilebilmesi.

---

## 2. Seçilen Modeller (1 Kapalı + 1 Açık Kaynak)

| Rol | Model | Tam Sürüm / API Kimliği | Lisans / Tür | Sağlayıcı / Endpoint | JSON Modu | Birim Fiyat (1M token) |
|---|---|---|---|---|---|---|
| **Model 1 (Kapalı)** | **Gemini 4 Hydrogen** | `gemini-4-hydrogen` | Kapalı (Google) | Google AI Studio OpenAI-uyumlu (`https://generativelanguage.googleapis.com/v1beta/openai`) | Destekliyor | **Free Tier mevcut** · Paid: \$1.50 giriş / \$7.50 çıkış |
| **Model 2 (Açık Kaynak)** | **DeepSeek-V4.1-Flash** | `DeepSeek-V4.1-Flash-1017` (API alias: `deepseek-flash`) | Açık ağırlıklı (**MIT Lisansı**, HF: `deepseek-ai/DeepSeek-V4.1-Flash-1017`) | DeepSeek Resmi API (`https://api.deepseek.com/v1`) | Destekliyor | Off-peak: \$0.15 giriş / \$0.60 çıkış · Peak: \$0.30 giriş / \$1.20 çıkış *(cache hit: \$0.003–\$0.006)* |

### Kesinleştirilen Kayıt Alanları (Rapor İçin Zorunlu)
- **Model 1 tam kimlik / versiyon:** `gemini-4-hydrogen` *(2026-12-30 canlı smoke testte API yanıtından dönen kesin ID: `gemini-4-hydrogen`)*
- **Model 2 tam kimlik / versiyon:** `deepseek-flash` / `DeepSeek-V4.1-Flash-1017` *(2026-12-30 canlı smoke testte API yanıtından dönen kesin ID: `deepseek-flash`)*
- **Sıcaklık (`temperature`):** Ana çalıştırmalarda `0.0` (sabit); ablation deneyinde `{0.0, 0.7}` × 3 tekrar.
- **Sağlayıcılar / endpoint'ler:** Google AI Studio (`https://generativelanguage.googleapis.com/v1beta/openai`) ve DeepSeek Resmi API (`https://api.deepseek.com/v1`) — her ikisi de OpenAI uyumlu `/chat/completions` arayüzü sunduğu için `src/llm_client.py` tek ortak istemciyle çalışır.

---

## 3. Bütçe Tahmini (39 Deste × 4 Kombinasyon + Ablation)

Güncel veri seti: `24 meta + 10 bozulmuş + 5 rastgele = 39 deste`.
- **Ana deney:** `39 deste × 2 model × 2 prompt = 156 çalıştırma` (model başına 78 çalıştırma).
- **Sıcaklık ablation'ı:** `6 deste × {0.0, 0.7} × 3 tekrar = 36 çağrı / model` (cache kapalı).
- **Pilot & validator retry (ort. ~1.4×):** Model başına toplam yaklaşık **~150 API çağrısı** (`>= %5` aday havuzu filtresi sonrası gerçek veri dry-run ölçümleriyle: Prompt A ≈ 1.410 giriş tokenı, Prompt B ≈ 3.650 giriş tokenı).

### Tahmini Maliyet (Paid Tarife Üst Sınırı, Cache Hit Olmadan)

| Model | Tahmini Giriş | Tahmini Çıkış | Paid Üst Sınır | Not |
|---|---|---|---|---|
| **Gemini 4 Hydrogen** | ~0.38M × \$1.50 = \$0.57 | ~0.09M × \$7.50 = \$0.68 | **~\$1.25** | Google AI Studio **Free Tier** kullanılırsa **\$0.00** |
| **DeepSeek-V4.1-Flash** *(peak üst sınır)* | ~0.38M × \$0.30 = \$0.11 | ~0.09M × \$1.20 = \$0.11 | **~\$0.22** | Off-peak saatlerde **~\$0.11** |
| **Genel Toplam** | | | **~\$1.47** *(Free Tier ile ~\$0.22)* | 2× güvenli marjla **<\$3.00** |

**Maliyet Kontrolleri:**
- Disk tabanlı önbellek (`src/llm_client.py`, `.cache/llm/`): aynı prompt tekrar gönderilmez.
- `--dry-run` modu: API çağırmadan ücretsiz uçtan uca test.
- Her deste için gerçek `input_tokens`, `output_tokens` ve `cost_usd` değerleri `results/<run_id>/<deck_id>.json` dosyasına kaydedilir; özet tablo `scripts/cost_report.py` ile çıkarılır.

---

## 4. Test Kontrol Listesi (R3)
- [x] İki model seçildi ve tam versiyon / fiyat / bütçe tablosu kaydedildi.
- [x] `.env.example` ve smoke test scripti (`scripts/test_models.py`) eklendi (`--dry-run` doğrulandı).
- [x] `.env` dosyasına `GEMINI_API_KEY` ve `DEEPSEEK_API_KEY` eklendi (`.env` git'te ignore ediliyor).
- [x] `python scripts/test_models.py` ile her iki modele canlı JSON test çağrısı yapıldı ve doğrulandı (**2026-12-30**):
  - `gemini-4-hydrogen`: `OK (46.88s)`, `in=94, out=23`, geçerli JSON.
  - `deepseek-flash`: `OK (1.44s)`, `in=86, out=56`, geçerli JSON.
