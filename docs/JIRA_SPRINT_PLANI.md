# Jira Sprint Planı — EcoRoute

**Proje anahtarı:** `ECO` · **Pano:** Scrum · **Sprint süresi:** 1 hafta · **Lider:** _ekip yazacak_

Tarihler 14 Aralık 2026 başlangıcına göre önerilmiştir. Ara sunum ve final tarihleri belli olunca kaydırın. Story point: 1 (çok küçük) – 8 (büyük).

## Epic'ler
| Anahtar | Epic | Sahip |
|---|---|---|
| ECO-E1 | Altyapı, veritabanı ve kimlik doğrulama | Bek |
| ECO-E2 | Rota optimizasyonu ve canlı dispatch | Hasan |
| ECO-E3 | Personel paneli ve vatandaş QR ekranı | Arman |
| ECO-E4 | İş modeli, dokümantasyon ve sunum | Arman (+ herkes) |

## Sprint 1 — Temel ve yerel çalışma (14–20 Aralık)
**Sprint hedefi:** Proje GitHub'da, herkes yerelde çalıştırabiliyor, veritabanı ve giriş çalışıyor.

| Görev | Epic | Atanan | SP |
|---|---|---|---|
| GitHub deposu, `main`/`develop` dalları, dal koruma kuralları | E1 | Lider | 1 |
| Jira panosu, epic'ler ve Sprint 1 görevleri | E4 | Lider | 1 |
| Yerel kurulum ve README doğrulaması (3 bilgisayarda) | E1 | Herkes | 2 |
| SQLAlchemy modelleri ve SQLite fallback incelemesi | E1 | Bek | 3 |
| Supabase/Neon projesi açma, `DATABASE_URL` ile bağlanma | E1 | Bek | 2 |
| JWT giriş/kayıt, belediye e-posta alan adı kısıtı | E1 | Bek | 3 |
| Overpass ile Buca konteynerlerini çekme ve yedek veri | E2 | Hasan | 3 |
| QR vatandaş ekranı (`/qr/{kod}`) mobil test | E3 | Arman | 2 |
| GitHub Actions CI'ın yeşil olması | E1 | Hasan | 1 |

## Sprint 2 — Canlı dispatch (21–27 Aralık)
**Sprint hedefi:** QR “DOLU” → en yakın kamyon → sokak rotası → haritada hareket.

| Görev | Epic | Atanan | SP |
|---|---|---|---|
| OSRM `/route` entegrasyonu ve yedek rota | E2 | Hasan | 3 |
| OSRM `/table` + 2-Opt durak sıralaması | E2 | Hasan | 5 |
| En yakın müsait kamyon seçimi ve kuyruğa 1. sıra | E2 | Hasan | 3 |
| Tüm kamyonlar doluyken yeniden yönlendirme | E2 | Hasan | 3 |
| Leaflet haritası: konteyner renkleri, tesis ikonu | E3 | Arman | 3 |
| Çizgi film kamyon ikonu ve rota animasyonu | E3 | Arman | 5 |
| Konteyner başına benzersiz QR PNG ucu | E1 | Bek | 2 |
| Dispatch kayıtları (`dispatch_logs`) ve durum API'si | E1 | Bek | 3 |

## Sprint 3 — Ara sunum hazırlığı (28 Aralık – 3 Ocak)
**Sprint hedefi:** Ara sunumda canlı demo + mimari anlatımı.

| Görev | Epic | Atanan | SP |
|---|---|---|---|
| Operasyon özeti sayfası (KPI, filo, kuyruk) | E3 | Arman | 3 |
| QR kodları ve personel sayfası, yazdırılabilir kartlar | E3 | Arman | 2 |
| **MS SQL Server ile uçtan uca test** (hocanın ortamı) | E1 | Bek | 5 |
| API testleri (dispatch, QR, yetki) | E2 | Hasan | 3 |
| Ara sunum slaytları ve demo senaryosu | E4 | Herkes | 3 |
| Yapay zeka kullanım kaydını güncelleme | E4 | Herkes | 1 |

## Sprint 4 — İş modeli ve final (4–10 Ocak)
**Sprint hedefi:** Maliyet/kazanç modeli tamamlanmış, doküman teslime hazır.

| Görev | Epic | Atanan | SP |
|---|---|---|---|
| Maliyet sayfası: gider kalemleri, tasarruf, B2G | E4 | Arman | 3 |
| Fiyatları (Render, Supabase/Neon, kur, motorin) güncelleme | E4 | Bek | 1 |
| Temkinli/iyimser senaryo karşılaştırması | E4 | Hasan | 2 |
| Hoca rubriğine göre eksik kontrolü | E4 | Lider | 2 |
| `PROJE_DOKUMANI.md` son hali | E4 | Arman | 3 |
| Final sunumu ve prova | E4 | Herkes | 3 |

## Jira'ya hızlı aktarım
`docs/jira_import.csv` dosyası **Jira → Ayarlar → Sistem → Harici sistem içe aktarma → CSV** ile içe aktarılabilir. Eşleştirmede şu alanları seçin:
- `Summary` → Özet
- `Issue Type` → İş türü
- `Description` → Açıklama
- `Labels` → Etiketler
- `Story Points` → Story point

Sprint ataması ve kişi ataması içe aktarmadan sonra panodan sürükleyerek yapılır. Bu adımlar hocanın görmesi için zaten iyi bir süreç kanıtıdır.
