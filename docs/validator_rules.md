# Validator Kuralları (`docs/validator_rules.md`)

**Sorumlu:** R2 (Validator ve araçlar)  
**Durum:** Aşama 2 uygulandı (`src/deckcodes.py`, `src/validator.py`, `tests/`) — son tutorship kararlarıyla güncellendi  

Bu belge, `src/validator.py` ve `src/deckcodes.py` modüllerinin uyguladığı kuralları özetler. `src/pipeline.py`, `from src.validator import apply_changes` üzerinden validator'ı otomatik olarak bağlar.

---

## 1. Deste Kural Kontrolleri (Hard Rules)

Bir deste aşağıdaki tüm kontrollerden geçmezse `is_legal = False` döner:

1. **Toplam Kart Sayısı:** Son tutorship kararıyla `Timethief Rafaam` (40 kart) gibi istisnalar veri setinden çıkarıldığı için tüm desteler sabit **30 kart** olmalıdır (`sum(count) == 30`).
2. **Kartların Gerçekliği ve İsim Eşleştirme:**
   - Her kart adı `data/cards.json` veritabanında (İngilizce `name` alanıyla birebir) bulunmalıdır.
   - Aynı isme sahip birden fazla kopya varsa (ör. Core + Legacy/Vanilla), önce `is_standard=True` ve sınıf uyumlu kopya seçilir.
   - Bulunamayan kartlarda `difflib.SequenceMatcher` (eşik `>= 0.80`) ile en yakın eşleşme aranır: yazım hatasıysa (`likely typo for '...'`) öneri sunulur, değilse uydurma (`hallucinated/non-existent`) olarak raporlanır; her ikisi de `hallucinated_cards` listesine yazılır.
   - *Fabled companion istisnası:* `data/decks.json` içindeki bazı meta destelerde (`D007`, `D013`, `D016`, `D017`, `D020`, `D023`) Fabled efsanevi kartın otomatik eklediği non-collectible token kartlar (`data/raw/cards.json`) bulunur. Ana Fabled kart destede olduğu sürece bunlar geçerli sayılır; ancak LLM tarafından tek başına `add`/`remove` edilemezler.
3. **Kopya Sınırları:** Normal kartlardan en fazla **2**, `LEGENDARY` kartlardan en fazla **1** kopya.
4. **Sınıf Uygunluğu:** Kart sınıfı `hero_class` veya `NEUTRAL` olmalı; çok sınıflı (`classes` listeli) kartlarda `hero_class in classes` sağlanmalıdır.
5. **Standard Format Uygunluğu:** Her kart `is_standard == True` olmalıdır.
6. **Death Knight 3-Rün Kuralı:** `hero_class == "DEATHKNIGHT"` için `data/raw/cards.collectible.json` içindeki `runeCost` değerlerinden `max(blood) + max(frost) + max(unholy) <= 3` kontrolü yapılır.
7. **Old God Sınırı:** Destede en fazla **1** adet *Old God* kartı bulunabilir (`C'Thun, Eye of the Empire`, `N'Zoth, Dream's End`, `Y'Shaarj, Titan Bane`, `Mastermind Yogg-Saron`).

---

## 2. Değişiklik Uygulama Kuralları (`apply_changes`)

`apply_changes(deck, changes)` en fazla **3 değişiklik** kabul eder (her `{remove, add, reason}` öğesi 1 kopya değiştirir; çıkarılan kart destede mevcut olmalıdır). Sonuç şu formatta döner:

```python
{
  "is_legal": True/False,
  "errors": ["..."],
  "hallucinated_cards": ["..."],
  "final_deck_code": "AAEBA..."  # legal değilse None
}
```

`final_deck_code`, `src/deckcodes.py` üzerinden yeniden kodlanır (ör. `D017 Pure Paladin` içindeki `Commander Beatrix` sideboard'ı kart destede kaldığı sürece korunur).

---

## 3. Koşullu *Start of Game* Kartları (`Chef Neth'rek`, `Mug'Zee`, `Hamuul Runetotem`)

`src/validator.py` içinde `check_start_of_game_conditions(deck)` fonksiyonu bu koşulları kontrol eder (`Chef Neth'rek`: tüm kartlar `<= 3` mana; `Mug'Zee`: hiç büyü yok veya başka minyon yok; `Hamuul Runetotem`: tüm büyüler Nature).

- **Varsayılan davranış (`strict_start_of_game=False`):** `docs/corrupted_decks_plan.md` §3 gereği bozulmuş destelerdeki (`C002`, `C003`) kasıtlı stratejik hataların LLM geri bildirim döngüsünde cevabı sızdırmaması için **hard error** yerine `validate_deck(...)["warnings"]` altında raporlanır.
- İstenirse `strict_start_of_game=True` parametresiyle hard error moduna alınabilir.
