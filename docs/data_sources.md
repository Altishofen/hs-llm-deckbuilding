# Veri Kaynakları ve Meta Dönemi (`docs/data_sources.md`)

**Sorumlu:** R1 (Veri) · R4 ile deste seçim kriterleri  
**Durum:** Hafta 1 taslağı — R1 & R4 tarafından gözden geçirilip kesinleştirilecek  

---

## 1. Kart Veritabanı (HearthstoneJSON)
- **Kaynak URL:** `https://api.hearthstonejson.com/v1/latest/enUS/cards.collectible.json`
- **İndirilen dosya:** `data/raw/cards.collectible.json`
- **İndirme tarihi:** `2026-12-11` (`Last-Modified: 2026-12-10`)
- **Kapsam:** Yalnızca toplanabilir (`collectible: true`) İngilizce (`enUS`) kartlar (8.342 kart; token/hero power/enchantment içermez).
- **Kullanılacak alanlar (`FORMATS.md`):** `dbfId`, `id`, `name`, `cardClass`, `classes`, `cost`, `attack`, `health`, `type`, `rarity`, `set`, `text`, `mechanics` + hesaplanacak `is_standard`.

---

## 2. Meta Dönemi Seçimi
- **Format:** `STANDARD`
- **Dönem / Yama:** **Patch 37.2** (*Reign of the Black Empire* dönemi — Aralık 2026)
- **Toplama penceresi:** Tüm desteler ve kart istatistikleri aynı yama döneminden (Aralık 2026 ortası) tek bir sabit aralıkta toplanacaktır; proje ortasında yeni bir denge yaması gelirse veriler bu sabit döneme göre dondurulmuş kalacaktır.
- **Gözlenen Standard setleri (`cards.collectible.json` örnek decklerle doğrulanan):** `CORE`, `EMERALD_DREAM`, `THE_LOST_CITY`, `TIME_TRAVEL`, `CATACLYSM`, `ESCAPEFROM_VIOLET_HOLD`, `BE` (*Reign of the Black Empire*). *(R1/R4 Aşama 2 başında `is_standard` set listesini kesinleştirecektir.)*

---

## 3. HSGuru vs. HSReplay: Ücretsiz Veri Alanları

| Veri Alanı | HSGuru (`hsguru.com`) | HSReplay (`hsreplay.net`) | Projede Kullanım Kararı |
|---|---|---|---|
| **Deste listesi & deck code** | Ücretsiz | Ücretsiz | Birincil olarak HSGuru, yedek/doğrulama için HSReplay |
| **Deste winrate ve oyun sayısı** | Ücretsiz (Diamond–Legend ve Top Legend filtreleri dahil açık) | Ücretsiz tier listte yalnızca Bronze–Gold açık; Diamond–Legend Premium | **HSGuru** birincil kaynak (`stats.source = "hsguru"`) |
| **Kart bazlı istatistikler (`card_stats.json`)** | Kart katılım oranları ve deste içi kart performansı/winrate filtreleri ücretsiz erişilebilir | *Mulligan WR*, *Drawn WR*, *Played WR* detayları yüksek rank filtrelerinde Premium gerektirir | HSGuru ücretsiz kart metrikleri birincil kaynak; eksik kalan kartlar için HSReplay ücretsiz seviyesi / ikinci kaynak not edilir |
| **Arketip etiketleri** | Site içi arketip isimleri mevcut | Arketip isimleri mevcut | R4 tüm destelerin `aggro / midrange / control / combo` etiketlerini doğrular |

> **Önemli sınırlılık (rapor için not):** HSGuru ve HSReplay verileri tracker kullanan oyunculardan gelir ve bir kartın genel/oynanma winrate'i her destede aynı etkiyi garanti etmez. Bu durum `Discussion & Threats` bölümünde açıkça belirtilecektir.

---

## 4. Deste Seçim Kriterleri (R1 + R4 Ortak Kararı)
- **Hedef adet:** 25–30 rekabetçi meta deste (`D001`–`D030`) + 8–10 bozulmuş deste (`C001`–`C010`).
- **Minimum örneklem:** Deste başına **en az 1.000 oyun** (`stats.games >= 1000`).
- **Sınıf çeşitliliği:** 11 Hearthstone sınıfından **en az 8 farklı sınıf**.
- **Arketip dağılımı:** `aggro`, `midrange`, `control`, `combo` arketiplerinin her birinden **en az 4–5 deste** (imkan elverdiğince dengeli dağılım).
- **Özel kural notu:** `Timethief Rafaam` (40 kartlık deste) veya `sideboard` içeren listelerin dahil edilip edilmeyeceği Açılış Toplantısı + R2/R4 onayıyla kesinleştirilecektir.
