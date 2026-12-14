# LLM Seçimi ve Bütçe Tahmini (`docs/models.md`)

**Sorumlu:** R3 (LLM entegrasyonu)  
**Durum:** Modeller ve bütçe kesinleştirildi; API anahtarlarıyla smoke test (`scripts/test_models.py`) doğrulaması bekleniyor  

---

## 1. Seçim Kriterleri
1. **Yapısal JSON çıktısı (`JSON mode`):** `schemas/suggestion.schema.json` içindeki `analysis` + `changes` şemasına uygun geçerli JSON üretebilme.
2. **Bağlam uzunluğu (Context Window):** Özellikle **Prompt B** (`card_text` + aday kart havuzu) uzun olacağı için yüksek bağlam penceresi (her iki modelde **1M token**).
3. **Maliyet ve erişilebilirlik:** ~160 çalıştırma (+ doğrulama tekrarları) için öğrenci bütçesine uygun olması ve yerel GPU gerektirmeden API üzerinden erişilebilmesi.
4. **Tekrarlanabilirlik:** `temperature = 0.0` ayarlanabilmesi ve tam model sürüm kimliğinin (`model` alanı) kaydedilebilmesi.

---

## 2. Seçilen Modeller (1 Kapalı + 1 Açık Kaynak)

| Rol | Model | Tam Sürüm / API Kimliği | Lisans / Tür | Sağlayıcı / Endpoint | Bağlam | JSON Modu | Birim Fiyat (1M token) |
|---|---|---|---|---|---|---|---|
| **Model 1 (Kapalı)** | **Claude Sonnet 5.5** | `claude-sonnet-5-5` | Kapalı (Anthropic) | OpenCode Zen (`https://opencode.ai/zen/v1`) *(veya Anthropic API)* | 1M | Destekliyor | \$2.00 giriş (\$0.10 cache hit) / \$10.00 çıkış |
| **Model 2 (Açık Kaynak)** | **DeepSeek-V4.1-Flash** | `DeepSeek-V4.1-Flash-1017` (API alias: `deepseek-flash`) | Açık ağırlıklı (**MIT Lisansı**, HF: `deepseek-ai/DeepSeek-V4.1-Flash-1017`) | DeepSeek Resmi API (`https://api.deepseek.com/v1`) *(veya OpenCode Zen)* | 1M | Destekliyor | Off-peak: \$0.15 giriş / \$0.60 çıkış · Peak: \$0.30 giriş / \$1.20 çıkış *(cache hit: \$0.003–\$0.006)* |

### Kesinleştirilen Kayıt Alanları (Rapor İçin Zorunlu)
- **Model 1 tam kimlik / versiyon:** `claude-sonnet-5-5` *(smoke test sonrası API yanıtından dönen kesin snapshot kimliği buraya da teyit edilecek)*
- **Model 2 tam kimlik / versiyon:** `DeepSeek-V4.1-Flash-1017` (alias: `deepseek-flash`)
- **Sıcaklık (`temperature`):** `0.0` (sabit)
- **Sağlayıcılar / endpoint'ler:** OpenCode Zen (`https://opencode.ai/zen/v1`) ve DeepSeek Resmi API (`https://api.deepseek.com/v1`) — her ikisi de OpenAI uyumlu `/chat/completions` arayüzü sunduğu için `src/llm_client.py` tek ortak istemciyle çalışır.

---

## 3. Bütçe Tahmini (~160 Çalıştırma)

Deney düzeni: `~40 deste × 2 model × 2 prompt = ~160 çalıştırma` (model başına 80 çalıştırma). Validator geri bildirim döngüsü (en fazla 3 deneme, ort. ~1.5×) ve 3 destelik pilotlar dahil **model başına ~150 çağrı** (toplam ~300 çağrı) üzerinden muhafazakâr üst sınır:

| Prompt Stratejisi | Tahmini Giriş / Çağrı | Tahmini Çıkış / Çağrı | Çağrı / Model (tekrarlar dahil) |
|---|---|---|---|
| **Prompt A (`names_only`)** | ~700 token | ~500 token | ~75 |
| **Prompt B (`card_text` + aday havuzu)** | ~6.000 token | ~650 token | ~75 |
| **Model Başına Toplam** | **~502.500 (~0.50M)** | **~86.250 (~0.09M)** | **~150** |

### Tahmini Maliyet (Cache Hit Olmadan En Kötü Senaryo)

| Model | Giriş Maliyeti | Çıkış Maliyeti | Tahmini Toplam | 2× Güvenli Bütçe |
|---|---|---|---|---|
| **Claude Sonnet 5.5** | 0.50M × \$2.00 = \$1.00 | 0.09M × \$10.00 = \$0.90 | **~\$1.90** | **~\$4.00** |
| **DeepSeek-V4.1-Flash** *(peak üst sınır)* | 0.50M × \$0.30 = \$0.15 | 0.09M × \$1.20 = \$0.11 | **~\$0.26** | **~\$0.60** |
| **Genel Toplam** | | | **~\$2.16** | **~\$4.60** |

**Maliyet Kontrolleri (Aşama 2):**
- Disk tabanlı önbellek (`src/llm_client.py`): aynı prompt tekrar gönderilmez.
- `--dry-run` modu: API çağırmadan ücretsiz uçtan uca test.
- Her deste için gerçek `input_tokens`, `output_tokens` ve `cost_usd` değerleri `results/<run_id>/<deck_id>.json` dosyasına kaydedilir.

---

## 4. Hafta 1 Test Kontrol Listesi (R3)
- [x] İki model seçildi ve tam versiyon / fiyat / bütçe tablosu kaydedildi.
- [x] `.env.example` ve smoke test scripti (`scripts/test_models.py`) eklendi (`--dry-run` doğrulandı).
- [ ] `.env` dosyasına `CLAUDE_API_KEY` ve `DEEPSEEK_API_KEY` eklendi (`.env` kesinlikle commit edilmeyecek).
- [ ] `python scripts/test_models.py` ile her iki modele canlı JSON test çağrısı yapıldı ve dönen model ID'leri teyit edildi.
