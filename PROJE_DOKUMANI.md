# EcoRoute — Akıllı Atık Toplama ve Dinamik Rota Optimizasyonu

**Ders:** Programlama II · **Kurum:** İzmir Büyükşehir Belediyesi / Buca Belediyesi (pilot bölge: Buca)
**Ekip:** Bek · Hasan · Arman · **Proje lideri (Jira yöneticisi):** _ekip tarafından yazılacak_
**Depo:** `github.com/<kullanici>/ecoroute-smart-waste` · **Çalıştırma:** `uvicorn app.main:app --reload`

---

## 1. Projenin Amacı ve Hedef Kitlesi

### 1.1 Problem
Belediyelerde çöp toplama çoğunlukla **statik rotalarla** yapılır: kamyonlar her gün aynı sırayla bütün konteynerleri dolaşır. Bunun sonuçları:

- Yarı boş konteynerler için gereksiz kilometre, motorin ve CO₂ emisyonu,
- Taşan konteynerlerin bir sonraki tura kadar beklemesi (koku, görüntü kirliliği, sağlık riski),
- Vatandaşın şikâyetini iletmek için telefon/uygulama kaydı gibi zahmetli yollar,
- Yöneticinin filonun anlık durumunu görememesi.

### 1.2 Amaç
EcoRoute bir kayıt/otomasyon sistemi değil, **sahadaki aksaklığı doğrudan çözen** bir üründür:

1. Her konteynerde ona **özel bir QR kod** bulunur. Vatandaş kamerayla okutur ve **kayıt/şifre olmadan** tek dokunuşla “DOLU” bildirir.
2. Sistem o konteyneri **acil toplama kuyruğunda 1. sıraya** alır.
3. **En yakın müsait kamyon** otomatik seçilir. Hepsi görevdeyse en uygun rotadaki kamyon yeniden yönlendirilir.
4. **OSRM** ile gerçek Buca sokakları üzerinden rota çıkarılır. Ek duraklar **2-Opt** algoritmasıyla sıralanır, rota **Boşaltma Tesisi**nde biter.
5. Personel panelinde kamyonun canlı hareketi, kuyruk, filo doluluğu ve yakıt tasarrufu izlenir.

### 1.3 Hedef Kitle
| Kitle | İhtiyacı | EcoRoute'taki karşılığı |
|---|---|---|
| Buca'da yaşayan vatandaşlar | Taşan konteyneri hızlıca bildirmek | `/qr/BUCA-xxx` mobil ekranı: kayıt yok, tek buton |
| Çöp kamyonu sürücüleri (personel) | Hangi konteynerin dolduğunu ve en kısa yolu bilmek | **Görevim** ekranı: anlık bildirim, sokak rotası, Google Haritalar yol tarifi |
| Temizlik İşleri yöneticileri / operasyon | Filoyu ve kuyruğu yönetmek, sürücüye kamyon atamak | JWT korumalı yönetici paneli: kuyruk, harita, otomatik dispatch, personel yönetimi |
| Belediye yöneticileri | Maliyeti düşürmek, hizmet kalitesini ölçmek | Maliyet/tasarruf sayfası, KPI'lar, dispatch kayıtları |

---

## 2. Kullanılan Teknolojiler ve Mimari Yapı

### 2.1 Teknoloji Yığını
| Katman | Teknoloji | Neden |
|---|---|---|
| Backend | **Python 3.11+, FastAPI** (zorunlu), Uvicorn | Hızlı, tip güvenli API, otomatik `/docs` |
| ORM / Veri | **SQLAlchemy 2**, Pydantic 2 | Aynı modellerle PostgreSQL, MS SQL ve SQLite desteği |
| Veritabanı | **Supabase / Neon (bulut PostgreSQL)** veya **MS SQL Server** (`mssql+pyodbc`) | `DATABASE_URL` ile seçilir. Tanımlı değilse yerel SQLite'a düşer |
| Kimlik doğrulama | `python-jose` (JWT), `passlib[bcrypt]` | Personel paneli ve operasyon API'leri korumalı |
| QR | `qrcode[pil]` | Her konteynere özel PNG QR |
| Harita verisi | **OpenStreetMap Overpass API** | Buca'daki gerçek `waste_basket` / `waste_disposal` / `recycling` noktaları |
| Rota | **OSRM** (`/route`, `/table`) + **2-Opt** | Gerçek sokak ağı üzerinde en kısa sıralama |
| Frontend | HTML + CSS + JavaScript, **Leaflet.js** (build adımı yok) | FastAPI `StaticFiles` ile doğrudan sunulur |
| Test / CI | pytest, GitHub Actions | Her push'ta testler otomatik koşar |
| Barındırma | Render (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`) | Sunum için yerel çalıştırma yeterli |

### 2.2 Mimari
```mermaid
flowchart LR
    V[Vatandaş telefonu<br/>/qr/BUCA-007] -- POST report-full --> API
    P[Personel paneli<br/>index.html + Leaflet] -- JWT ile /api/* --> API
    subgraph FastAPI [FastAPI uygulaması]
      API[routers/operations.py<br/>routers/auth.py]
      ENG[Dispatch motoru<br/>kuyruk + kamyon seçimi]
      RT[services/routing.py<br/>OSRM + 2-Opt]
      OV[services/overpass.py<br/>OSM konteyner verisi]
      API --> ENG --> RT
    end
    RT -- route/table --> OSRM[(OSRM)]
    OV -- ilk açılış --> OVP[(Overpass API)]
    API <--> DB[(PostgreSQL / MS SQL / SQLite)]
```

### 2.3 Dizin Yapısı
```
app/
  main.py               # uygulama, statik dosyalar, başlangıç verisi
  database.py           # DATABASE_URL, motor, SQLite fallback
  models.py             # containers, trucks, depot, dispatch_logs, staff_users
  schemas.py            # Pydantic giriş/çıkış şemaları
  routers/auth.py       # /api/auth/register, /login, /me (JWT)
  routers/operations.py # QR, dispatch motoru, durum, analiz
  services/routing.py   # OSRM, 2-Opt, rota interpolasyonu
  services/overpass.py  # OSM verisi + 18 yedek Buca noktası
frontend/index.html     # 4 sayfalı icon-rail panel
frontend/qr.html        # kayıtsız vatandaş ekranı
tests/                  # pytest
docs/                   # Jira planı, Git akışı, yapay zeka kullanım kaydı
```

### 2.4 Veri Modeli
| Tablo | Önemli alanlar |
|---|---|
| `containers` | `code` (BUCA-001…018, benzersiz), mahalle, sokak, lat/lon, `fill_level`, `status` (NORMAL / WARNING / FULL_URGENT), `reported_at`, `assigned_truck_id` |
| `trucks` | plaka, sürücü, lat/lon, `status` (AVAILABLE / EN_ROUTE), `load_pct` |
| `depot` | Buca Katı Atık Transfer & Boşaltma Tesisi |
| `dispatch_logs` | kamyon, 1. sıradaki konteyner, tetik (QR / simülasyon / yeniden yönlendirme), mesafe, süre, sokak geometrisi, duraklar |
| `staff_users` | e-posta, ad soyad, birim, rol (admin / operator = sürücü), atanmış kamyon (`truck_id`), etkinlik, bcrypt şifre özeti |
| `app_settings` | yöneticinin kaydettiği resmi değerler (motorin fiyatı, filo, kur, giderler), son güncelleyen |

MS SQL uyumu için Türkçe metin alanları `Unicode`/`UnicodeText` (NVARCHAR) olarak tanımlanmıştır. JSON alanları metin olarak saklanır.

### 2.5 Canlı Dispatch Algoritması
1. `POST /api/qr/{kod}/report-full` → konteyner `FULL_URGENT`, doluluk %100, kuyrukta 1. sıra (en yeni ihbar en üstte).
2. Müsait kamyonlar arasından konteynere **en yakın** olan seçilir. Hiçbiri müsait değilse anlık konumu konteynere en yakın görevdeki kamyonun rotası kapatılır (`REROUTED`) ve kalan durakları yeni rotaya taşınır.
3. Kamyon kapasitesi elverdiği sürece 1,5 km içindeki %75 üstü konteynerler ek durak olur.
4. OSRM `/table` ile duraklar arası gerçek yol mesafe matrisi alınır. Sıra **en yakın komşu + 2-Opt** ile iyileştirilir. Kamyon ve acil konteyner başta, tesis sonda sabit kalır.
5. OSRM `/route` ile sokak geometrisi çizilir. OSRM'e ulaşılamazsa kuş uçuşu × 1,35 ile yedek rota kullanılır.
6. İlerleme sunucuda zamana bağlıdır: kamyon konteynere ulaşınca konteyner “Boşaltıldı” (yeşil), tesise ulaşınca yük sıfırlanır ve kamyon “Müsait” olur. Birden çok ekran aynı durumu görür.

### 2.6 API Özeti
| Yöntem | Yol | Erişim |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | Açık (kayıt yalnız `@buca.bel.tr`, `@izmir.bel.tr`) |
| GET | `/qr/{kod}`, `/api/qr/{kod}` | Açık (vatandaş) |
| POST | `/api/qr/{kod}/report-full` | Açık (vatandaş) |
| GET | `/api/containers/{kod}/qr-image` | Açık (PNG) |
| GET | `/api/state`, `/api/queue`, `/api/trucks`, `/api/dispatches`, `/api/staff`, `/api/analytics/savings` | JWT |
| POST | `/api/simulate/random-report` | JWT |
| GET | `/api/settings` | JWT (tüm personel görür) |
| PUT | `/api/settings`, `POST /api/simulate/reset`, `PATCH /api/staff/{id}` | JWT + **yönetici** rolü |

**Roller:**
- **Yönetici:** Her şeyi görür ve değiştirir. Motorin fiyatı, kur, filo ve gider değerlerini kaydeder (`app_settings`). Sürücülere kamyon atar, rol verir, hesap durdurur. Simülasyon ve demo sıfırlama yalnızca yöneticidedir.
- **Personel (Sürücü):** Kayıt olan her hesap bu rolle açılır. Yalnızca **Görevim** ve **Canlı Harita** sayfalarını görür. Kendi kamyonuna atanan “DOLU” ihbarı geldiğinde ekranda, sesli ve (izin verdiyse) tarayıcı bildirimiyle uyarılır. Haritada yalnızca kendi kamyonunun en kısa rotasını görür ve tek dokunuşla Google Haritalar yol tarifini açabilir. Maliyet/B2G sayfasını göremez ve hiçbir ayarı değiştiremez; bu kurallar sunucu tarafında da (`403`) uygulanır.
- Sürücü uç noktası: `GET /api/driver/me` (kamyon, aktif görev, bildirim geçmişi).

---

## 3. Geliştirme Sürecinde Kullanılan MCP Sunucuları ve Skill'ler

Ayrıntılı, tarihli kayıt: [`docs/AI_KULLANIM_KAYDI.md`](docs/AI_KULLANIM_KAYDI.md). Özet:

| Araç | Türü | Hangi amaçla kullanıldı |
|---|---|---|
| Claude (claude.ai, ajan modu) | Yapay zeka asistanı | Proje iskeleti, FastAPI/SQLAlchemy kodu, Leaflet arayüzü, testler ve bu doküman |
| `dataviz` | Skill (Anthropic yerleşik) | Maliyet sayfasındaki KPI kartları, karşılaştırma çubukları ve durum renklerinin (yeşil/sarı/kırmızı + etiket) tasarım kuralları |
| `memory` | MCP sunucusu | Proje bağlamını (ekip, ders kuralları, hocanın MS SQL kullanması) oturumlar arasında hatırlama |
| Web arama | Asistan aracı | Render, Supabase, Neon fiyatları ve USD/TRY kurunun güncel değerleri (Aralık 2026) |
| Dosya / terminal araçları | Asistan çalışma ortamı | Dosyaları yazma, Python sözdizimi kontrolü, rota testlerini çalıştırma |
| _ChatGPT / Gemini_ | _Yapay zeka asistanı_ | _Ekip kullandıkça kayda eklenecek_ |
| _Atlassian (Jira) MCP, GitHub MCP_ | _MCP sunucusu (planlanan)_ | _Jira görevlerini ve PR'ları asistandan yönetmek. Kullanılırsa kayda eklenecek_ |

> Kural: Her yapay zeka kullanımında tarih, kişi, araç, amaç ve sonuç `docs/AI_KULLANIM_KAYDI.md` dosyasına bir satır olarak eklenir.

---

## 4. Görev Dağılımı ve Süreç Yönetimi

### 4.1 Roller
| Üye | Sorumluluk alanı | Sahip olduğu modüller |
|---|---|---|
| **Bek** | Backend çekirdeği, veritabanı (PostgreSQL + MS SQL), kimlik doğrulama | `database.py`, `models.py`, `schemas.py`, `routers/auth.py`, MS SQL testi |
| **Hasan** | Rota ve dispatch servisleri, OSM verisi, testler | `services/routing.py`, `services/overpass.py`, `routers/operations.py` (dispatch motoru), `tests/` |
| **Arman** | Frontend, QR ekranı, maliyet modeli ve dokümantasyon | `frontend/index.html`, `frontend/qr.html`, maliyet sayfası, bu doküman |

Proje lideri ayrıca Jira'da sprintleri açar, görevleri atar ve her sprint sonunda kısa bir gözden geçirme yapar. Bölüşüm ekip kararına göre güncellenebilir.

### 4.2 Süreç
- **Jira:** 1 haftalık sprintler; Epic → Story → Sub-task. Plan: [`docs/JIRA_SPRINT_PLANI.md`](docs/JIRA_SPRINT_PLANI.md). İçe aktarılabilir liste: [`docs/jira_import.csv`](docs/jira_import.csv).
- **Git/GitHub:** `main` (sunuma hazır) ← `develop` ← `feature/ECO-xx-kisa-ad` dalları. Her görev bir PR'dır, birleştirmeden önce bir ekip arkadaşı inceler. Commit mesajında Jira anahtarı yer alır (`ECO-12: OSRM table entegrasyonu`). Ayrıntı: [`docs/GIT_AKISI.md`](docs/GIT_AKISI.md).
- **Kalite:** GitHub Actions her push/PR'da `pytest` çalıştırır.
- **Sunumlar:** Ara sunumda canlı QR → dispatch akışı ve mimari. Finalde tasarruf modeli, MS SQL üzerinde çalışma ve süreç kanıtları (Jira, PR'lar, yapay zeka kaydı).

---

## 5. Maliyet Hesabı ve Kazanç Modeli

Tüm değerler uygulamadaki **Sayfa 3 — Maliyet** ekranında değiştirilebilir. Hesap `GET /api/analytics/savings` ucunda yapılır. Kur: **1 USD ≈ 51 TL** (Aralık 2026 başı). Fiyatlar sağlayıcı sayfalarından Aralık 2026'da alınmıştır. Değişebilecekleri için sunumdan önce tekrar kontrol edilmelidir.

### 5.1 Gider Kalemleri (EcoRoute'u işletmenin maliyeti)
| Kalem | Plan | $/ay | TL/ay | TL/yıl |
|---|---|---:|---:|---:|
| Sunucu barındırma | Render Starter web servisi (0,5 CPU, 512 MB, sürekli açık) | 7 | 357 | 4.284 |
| Bulut veritabanı | Supabase Pro (Neon Launch kullanıma göre faturalanır, daha ucuz olabilir) | 25 | 1.275 | 15.300 |
| Rota API | Üretimde kendi OSRM sunucusu (İzmir kesiti, Render Standard 2 GB) | 25 | 1.275 | 15.300 |
| OSM / Overpass | İlk açılışta çekilip veritabanında önbelleklenir | 0 | 0 | 0 |
| Yapay zeka araçları | Ekibin kullandığı plana göre doldurulacak | 0 | 0 | 0 |
| **Altyapı toplamı** | | **57** | **2.907** | **34.884** |
| Geliştirme (tek seferlik) | 3 kişi × 14 hafta × 10 saat = 420 saat × 500 TL (varsayım) | | | **210.000** |

**Notlar**
- Ders/demo aşamasında gider **0 TL**'dir: Render Free, Supabase/Neon Free ve herkese açık OSRM/Overpass sunucuları kullanılır. Render'ın ücretsiz web servisi 15 dakika boşta kalınca uyur. Supabase'in ücretsiz projesi 1 hafta işlem görmezse duraklatılır. Sunumdan önce servisi bir kez açın.
- Herkese açık OSRM ve Overpass sunucuları yoğun ve ticari kullanım için uygun değildir. Bu nedenle üretimde kendi OSRM sunucusu gider kalemine eklenmiştir.
- Geliştirme saat ücreti ve saat sayısı varsayımdır. Jira'daki gerçek kayıtlarla güncellenmelidir.

### 5.2 Belediyeye Sağlanan Tasarruf (değer önerisi)
**Yöntem:** Pilotta 18 konteyner ve 1 tesis üzerinde iki tur karşılaştırılır:
- **Statik:** Bütün konteynerler sabit sırayla dolaşılır.
- **Dinamik:** Yalnızca %75 üstü ve QR ile bildirilen konteynerler, en yakın komşu + 2-Opt sırasıyla dolaşılır.

Ölçülen kısalma oranı filo varsayımlarına uygulanır.

| Varsayım | Değer |
|---|---|
| Motorin (İzmir) | 87,20 TL/L (8 Aralık 2026 indirimi sonrası) |
| Buca filosu | 25 çöp toplama aracı (belediyenin açıkladığı; 49 mıntıka, 3 vardiya, günde ~380 ton evsel atık) |
| Statik toplamada kamyon başına km | 110 km/gün |
| Çöp kamyonu tüketimi | 55 L/100 km |
| Çalışma günü | 30 gün/ay (yıllık hesap 360 gün) |
| CO₂ katsayısı | 2,68 kg/L dizel |

Pilot ölçümü (yedek Buca verisiyle): statik tur **26,2 km**, dinamik tur **13,4 km** → **%48,7 kısalma**.

| Dönem | Yakıt tasarrufu | TL tasarrufu | CO₂ azaltımı |
|---|---:|---:|---:|
| Günlük | 737 L | 64.258 TL | 1,97 ton |
| Aylık | 22.107 L | 1.927.730 TL | 59,2 ton |
| Yıllık | 265.284 L | 23.132.765 TL | 711 ton |

> **Temkinli senaryo:** %48,7 oranı, o anda yalnızca 4 konteynerin eşik üstünde olmasından kaynaklanır ve iyimserdir. Rota kısalması **%25** kabul edilirse yıllık tasarruf yaklaşık **11,9 milyon TL** olur. Sunumda iki senaryoyu birlikte göstermek önerilir.

### 5.3 Kazanç Modeli (B2G SaaS)
| Gelir kalemi | Fiyat (varsayım) | Aylık | Yıllık |
|---|---|---:|---:|
| Filo aboneliği | 4.500 TL / kamyon / ay × 25 | 112.500 TL | 1.350.000 TL |
| QR konteyner lisansı | 12 TL / konteyner / ay × 4.000 (ilçe toplam konteyner sayısı belediyeden teyit edilmeli) | 48.000 TL | 576.000 TL |
| **Toplam EcoRoute geliri** | | **160.500 TL** | **1.926.000 TL** |

| Gösterge | Değer |
|---|---:|
| EcoRoute aylık kârı (gelir − altyapı) | 157.593 TL |
| Geliştirme maliyetinin geri dönüşü | ~1,3 ay |
| Belediye net kazancı / yıl (tasarruf − abonelik) | 21.206.765 TL |
| Belediyenin geri dönüş çarpanı | 12,0× |

**Sözleşme seçenekleri**
1. **SaaS abonelik** (yukarıdaki model): kamyon ve konteyner başına aylık ücret.
2. **Tasarruf paylaşımlı sözleşme:** Belediye abonelik yerine ölçülen yakıt tasarrufunun belirli bir yüzdesini öder. Risk belediyede değil EcoRoute'tadır.
3. **Freemium pilot:** İlk 3 ay tek mahallede ücretsiz, sonra ilçe geneline abonelik.

Diğer belediyelere (İzmir'in 30 ilçesi) aynı altyapı üzerinden yalnızca yeni veritabanı kayıtlarıyla yayılabilir. Ek gider düşük, gelir ölçeklenebilir.

---

## 6. Kurulum (Değerlendirme İçin)
```bash
pip install -r requirements.txt          # MS SQL için: pip install -r requirements-mssql.txt
uvicorn app.main:app --reload
# Panel:  http://127.0.0.1:8000   (admin@buca.bel.tr / Buca2026!)
# QR:     http://127.0.0.1:8000/qr/BUCA-007
# API:    http://127.0.0.1:8000/docs
pytest -q                                 # testler (pip install -r requirements-dev.txt)
```
MS SQL ile çalıştırmak için `docker-compose.mssql.yml` dosyasındaki adımlar izlenir ve `.env` içine `DATABASE_URL=mssql+pyodbc://...` yazılır.

### 5.4 Kaynaklar (gerçek veriler)
- Buca filosu ve kapasitesi: Buca Belediyesi açıklaması, “Daha Temiz Bir Buca” (25 çöp toplama aracı, 49 mıntıka, 3 vardiya, günde 380 ton evsel atık; 290 yeni nesil yer üstü, 100 yer altı konteyner).
- İzmir motorin fiyatı: 8 Aralık 2026 itibarıyla 87,20 TL/L (Gazete Oksijen, Paratic).
- Boşaltma noktası: Buca Belediyesi Temizlik İşleri Müdürlüğü Şantiyesi, Mustafa Kemal Mahallesi (haritadaki konum yaklaşıktır).
- İlçe genelindeki toplam konteyner sayısı kamuya açık kaynaklarda bulunamadı; 4.000 varsayımdır, belediyeden alınacak veriyle güncellenmelidir.

## 7. Yönetici İşlevleri (Filo & Personel)
- **Araç ekleme / düzenleme / bakıma alma:** `POST /api/trucks`, `PATCH /api/trucks/{id}`. Bakımdaki araca görev atanmaz; görevdeki araç bakıma alınamaz.
- **Konteyner ekleme / kaldırma:** Haritada “＋ Konteyner ekle” → konuma tıkla → mahalle/sokak gir (`POST /api/containers`). Yeni konteynerin QR kodu otomatik oluşur. Görev geçmişi olan konteyner kayıt bütünlüğü için silinemez.
- **Yeni personel:** Kayıt olan sürücü, yönetici ekranında “Yeni personel · kamyon bekliyor” kartında görünür, sesli uyarı verilir; yönetici tek seçimle kamyon atar.
