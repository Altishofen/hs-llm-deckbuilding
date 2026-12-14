# Validator Kuralları (`docs/validator_rules.md`)

**Sorumlu:** R2 (Validator ve araçlar)  
**Onaylayacak:** R4 (Prompt + oyun uzmanı)  
**Durum:** Hafta 1 taslağı — R4 onayı bekleniyor  

Bu belge, `src/validator.py` ve `src/deckcodes.py` modüllerinin Aşama 2'de uygulayacağı kuralları tanımlar. Amaç hem `data/decks.json` / `data/corrupted_decks.json` dosyalarını doğrulamak hem de LLM önerilerini (`apply_changes`) kontrol edip hata varsa modele geri bildirim vermektir.

---

## 1. Deste Kural Kontrolleri (Hard Rules)

Bir deste aşağıdaki tüm kontrollerden geçmezse `is_legal = False` döner ve her ihlal için okunabilir bir hata mesajı `validation.errors` listesine eklenir:

1. **Kartların Gerçekliği ve İsim Eşleştirme**
   - Önerilen (`add` / `remove`) veya destedeki her kart adı `data/cards.json` veritabanında (İngilizce `name` alanıyla birebir) bulunmalıdır.
   - Veritabanında yoksa en yakın eşleşme (`difflib` / `rapidfuzz`) aranır:
     - Yüksek benzerlik varsa (örn. eşik >= 85): **yazım hatası (typo)** olarak raporlanır ve en yakın kart adı önerilir (ör. `"Kart 'Fireballl' bulunamadı. Bunu mu demek istediniz: 'Fireball'?"`).
     - Eşleşme yoksa veya düşükse: **uydurma kart (hallucinated card)** olarak sınıflandırılır ve `validation.hallucinated_cards` listesine yazılır.

2. **Toplam Kart Sayısı**
   - Destede toplam **tam 30 kart** olmalıdır (`sum(count) == 30`).
   - *Özel istisna kontrolü (bkz. Bölüm 3):* `Timethief Rafaam` gibi deste boyutunu değiştiren kartlar meta listesinde varsa ayrıca ele alınır.

3. **Kopya Sınırları**
   - Normal kartlardan (Common, Rare, Epic) aynı karttan **en fazla 2 kopya** bulunabilir (`count in {1, 2}`).
   - `rarity == "LEGENDARY"` olan kartlardan **en fazla 1 kopya** bulunabilir (`count == 1`).
   - Aynı `dbfId` listede iki ayrı satırda değil, tek satırda `count` ile tutulur.

4. **Sınıf Uygunluğu (Class Legality)**
   - Her kartın sınıfı destenin `hero_class` değeriyle uyumlu olmalı veya `NEUTRAL` olmalıdır.
   - **Çok sınıflı kartlar (`classes` alanı):** Kartta `classes` listesi doluysa (ör. *Reign of the Black Empire* / *Time Travel* çok sınıflı kartları — `Deathwing, Worldbreaker`, `Jagged Edge of Time` vb.), `hero_class in card["classes"]` kontrol edilir.

5. **Standard Format Uygunluğu**
   - Destede bulunan veya LLM tarafından eklenmek istenen her kart `is_standard == True` olmalıdır.
   - Standard dışı (Wild/Classic/Core dışı eski setler) bir kart eklenirse hem `errors` listesine yazılır hem de metriklerde Standard dışı / uydurma kart olarak takip edilir.

---

## 2. Değişiklik Uygulama Kuralları (`apply_changes`)

`apply_changes(deck, changes)` fonksiyonu LLM'in önerdiği değişiklik listesini mevcut desteye uygular ve ardından yukarıdaki kurallardan geçirir:

1. **Maksimum değişiklik sayısı:** En fazla **3 değişiklik** (`len(changes) <= 3`). 4 veya daha fazla değişiklik önerilirse reddedilir.
2. **Tek kopya kuralı:** Her `change` nesnesi `{remove, add, reason}` **1 kopya** değiştirir. Aynı karttan 2 kopya değiştirmek için 2 ayrı `change` girdisi gerekir.
3. **Çıkarılan kartın destede bulunması:** `remove` alanı mevcut destede gerçekten bulunmalıdır (aynı karttan 2 kez çıkarma isteniyorsa destede en az 2 kopyası olmalıdır).
4. **Net sayı korunumu:** Her geçerli `remove` + `add` çifti destedeki kart sayısını korur (30 → 30).
5. **Deck code üretimi:** Değişiklikler uygulandıktan sonra deste legal ise `src/deckcodes.py` üzerinden `final_deck_code` yeniden kodlanır; legal değilse `final_deck_code = null` kalır.

---

## 3. Özel Hearthstone Kuralları (Aralık 2026 Standard Kontrolü — R4 Onayı Gerekli)

`data/raw/cards.collectible.json` incelendiğinde Aralık 2026 Standard havuzunda aşağıdaki özel deste kurallı kartlar tespit edilmiştir. R4 ile birlikte meta destelerde hangilerinin kullanılacağı netleştirilmelidir:

| Kart / Mekanik | Set | Kural Etkisi | Validator Kararı (Taslak) |
|---|---|---|---|
| **Commander Beatrix** (Paladin), **King of the Underbelly** (Hunter) | `ESCAPEFROM_VIOLET_HOLD` | Deckstring içinde `sideboards` alanı taşır (ana deste hâlâ 30 karttır) | `encode`/`decode` sırasında `sideboards` korunmalı; LLM önerilerinde ana 30 kart değiştirilir |
| **Timethief Rafaam** (Warlock) | `TIME_TRAVEL` | `Fabled+`: Deste boyutu **40 kart** olur ve 10 Rafaam içerir | R1 bu arketipi seçerse `expected_size = 40` istisnası gerekir; seçilmezse tüm desteler 30 kart sabit kalır |
| **Fabled** kartları (ör. *Lo'Gosh*, *Gelbin*, *Muradin*) | `TIME_TRAVEL` | Bazı Fabled kartlar yanında otomatik eşlik eden kartlarla gelir | `FORMATS.md` / validator'da Fabled paket kartlarının kopya/çıkarma kuralı R4 ile netleştirilecek |
| Koşullu *Start of Game* kartları (**Hamuul Runetotem**, **Chef Neth'rek**, **Mug'Zee**) | `EMERALD_DREAM` / `ESCAPEFROM_VIOLET_HOLD` | Oyunda desteyi "illegal" yapmaz ama koşul bozulursa (ör. Chef Neth'rek varken >3 mana kart eklenirse) kartın efekti çalışmaz | **Hard error** sayılmaz (oyun kurallarına göre legal); ancak **nitel analiz ve insan puanlamasında** strateji hatası olarak değerlendirilir |
| **Chainbreaker Hogger** (Warrior) | `ESCAPEFROM_VIOLET_HOLD` | Oyun başında diğer Legendary'leri kopyalar (deste kurulumunda değil oyun başında tetiklenir) | Deste kurulum kuralını değiştirmez, standart 30 kart / 1 Legendary kuralı geçerli |

---

## R4 Onay Notu
- [ ] Hard kurallar (Bölüm 1–2) R4 tarafından onaylandı.
- [ ] Özel kartlar / `sideboards` / `Timethief Rafaam` (40 kart) istisnaları R1 + R4 ile kararlaştırıldı.
