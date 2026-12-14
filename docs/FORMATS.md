# Ortak veri formatları

Bu dosya ekibin anlaşması. Herkes bu formatlara göre çalışır, böylece kimse kimseyi beklemez. Format değişecekse önce ekipte konuşulur, sonra `schemas/` ve bu dosya birlikte güncellenir.

Örnek dosyalar `data/examples/` klasöründe. Kontrol için: `python scripts/check_formats.py`

---

## 1. Deste (`data/decks.json`, `data/corrupted_decks.json`)

Dosya, deste nesnelerinden oluşan bir liste. Her deste:

| Alan | Tip | Açıklama |
|---|---|---|
| `deck_id` | string | Benzersiz kimlik, örn. `"D001"`. Bozulmuş destelerde `"C001"` |
| `deck_code` | string | Oyundaki deck code. Bozulmuş destelerde yeniden üretilir |
| `name` | string | Deste adı, örn. `"Aggro Paladin"` |
| `hero_class` | string | Büyük harfle HearthstoneJSON sınıf adı: `MAGE`, `PALADIN`, `DEATHKNIGHT` … |
| `format` | string | `"STANDARD"` (projede sadece bu) |
| `archetype` | string | `aggro`, `midrange`, `control`, `combo` |
| `cards` | liste | Her eleman `{dbf_id, name, count}`. `count` 1 ya da 2. Toplam 30 olmalı |
| `stats` | nesne | `winrate` (0–1 arası, örn. 0.553), `games` (oyun sayısı), `source` (`hsguru`/`hsreplay`), `collected_at` (tarih) |
| `patch` | string | Verinin alındığı yama, örn. `"34.2"`. Tüm desteler aynı meta döneminden olmalı |
| `corruption` | nesne ya da `null` | Sadece bozulmuş destelerde dolu, aşağıya bakın |

### Bozulmuş desteler için `corruption` alanı
```json
"corruption": {
  "original_deck_id": "D001",
  "removed": [ {"dbf_id": 111, "name": "...", "count": 1} ],
  "inserted": [ {"dbf_id": 222, "name": "...", "count": 1} ],
  "rationale": "Aggro desteye 9 manalık yavaş kart koyduk"
}
```
**Önemli:** LLM'e deste verilirken `corruption` alanı **asla** gönderilmez. Bu alan sadece değerlendirmede kullanılır.

---

## 2. LLM önerisi (`results/<run_id>/<deck_id>.json`)

Pipeline her deste için bir dosya yazar. LLM'den ham cevap `analysis` + `changes` kısmını üretmesi istenir, diğer alanları pipeline doldurur.

| Alan | Tip | Kim doldurur | Açıklama |
|---|---|---|---|
| `run_id` | string | pipeline | örn. `"gpt__card_text__2026-12-20"` |
| `deck_id` | string | pipeline | Analiz edilen deste |
| `model` | string | pipeline | Model adı ve versiyonu |
| `prompt_strategy` | string | pipeline | `names_only`, `card_text` … |
| `analysis.strategy_summary` | string | LLM | Deste ne yapmaya çalışıyor |
| `analysis.synergies` | string listesi | LLM | Bulunan sinerjiler |
| `analysis.weaknesses` | string listesi | LLM | Bulunan zayıf noktalar |
| `changes` | liste | LLM | Her eleman `{remove, add, reason}`. `remove` ve `add` kart adı (string) |
| `validation` | nesne | validator | `is_legal` (bool), `errors` (string listesi), `hallucinated_cards` (string listesi) |
| `attempts` | sayı | pipeline | Legal hale gelene kadar kaç deneme yapıldı (1 = ilk seferde) |
| `final_deck_code` | string ya da `null` | pipeline | Değişikliklerden sonraki deste, legal değilse `null` |
| `usage` | nesne | pipeline | `input_tokens`, `output_tokens`, `cost_usd` |
| `raw_response` | string | pipeline | Modelin ham cevabı (hata ayıklamak için) |

### Kurallar
- Bir değişiklik 1 kopya demek. Aynı kartın 2 kopyasını değiştirmek isteyen LLM iki ayrı `change` yazar.
- Her deste için **en fazla 3 değişiklik**. Böylece destelerin kimliği korunur ve karşılaştırma adil olur.
- Kart adları İngilizce, HearthstoneJSON'daki `name` alanıyla birebir aynı olmalı. Uymayanlar validator tarafından `hallucinated_cards` listesine yazılır.

---

## 3. Kart veritabanı (`data/cards.json`)

HearthstoneJSON'un `cards.collectible.json` dosyasından (enUS) filtrelenmiş liste. Tutulan alanlar:
`dbfId, id, name, cardClass, classes (çok sınıflı kartlar), cost, attack, health, type, rarity, set, text, mechanics`
ve ekstra olarak `is_standard` (bool).

`text` alanındaki HTML etiketleri (`<b>`, `<i>`) ve `[x]`, `$`, `#` işaretleri temizlenir.
