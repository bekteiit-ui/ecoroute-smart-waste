# EcoRoute — Akıllı Atık Toplama ve Dinamik Rota Optimizasyonu

**Ders:** Programlama II · **Kurum:** İzmir Büyükşehir Belediyesi / Buca Belediyesi (pilot bölge: Buca)
**Ekip:** Bekteiit (proje lideri, Jira yöneticisi) · Hasan · Arman
**Canlı adres:** https://ecoroute-smart-waste-1.onrender.com · **Vatandaş QR örneği:** https://ecoroute-smart-waste-1.onrender.com/qr/BUCA-007
**Depo:** `github.com/bekteiit-ui/ecoroute-smart-waste` · **Çalıştırma:** `uvicorn app.main:app --reload`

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
3. Konteynere **en yakın kamyon** otomatik seçilir: tesisteki boş kamyon ya da yolda olup kasasında yer kalan kamyon (hangisi daha yakınsa). Hiçbiri uygun değilse en yakın görevdeki kamyon yeniden yönlendirilir.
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
| Barındırma | **Render** (web servisi) + **Supabase** (PostgreSQL, Session pooler) | Canlı yayında; her `git push` sonrası Render otomatik yeniden yayınlar |
| Güvenlik | Kendi hız sınırlayıcımız (`services/ratelimit.py`) | Sahte QR ihbarı ve şifre deneme saldırılarını sınırlar |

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
  routers/auth.py       # kayıt, giriş, şifremi unuttum, şifre değiştirme (JWT)
  routers/operations.py # QR, dispatch motoru, durum, analiz
  services/routing.py   # OSRM, 2-Opt, rota interpolasyonu
  services/overpass.py  # OSM verisi + 18 yedek Buca noktası
  services/ratelimit.py # QR ihbarı ve giriş denemesi sınırı
frontend/index.html     # 4 sayfalı icon-rail panel
frontend/qr.html        # kayıtsız vatandaş ekranı
tests/                  # pytest
docs/                   # Jira planı, Git akışı, yapay zeka kullanım kaydı
```

### 2.4 Veri Modeli
| Tablo | Önemli alanlar |
|---|---|
| `containers` | `code` (pilotta BUCA-001…018, benzersiz; yönetici yenilerini ekler), mahalle, sokak, lat/lon, `fill_level`, `status` (NORMAL / WARNING / FULL_URGENT), `reported_at`, `assigned_truck_id` |
| `trucks` | plaka, sürücü, lat/lon, `status` (AVAILABLE / EN_ROUTE / OUT_OF_SERVICE = bakımda), `load_pct`, kapasite (kg) |
| `depot` | Boşaltma noktası: Buca Belediyesi Temizlik İşleri Şantiyesi (Mustafa Kemal Mah.) |
| `dispatch_logs` | kamyon, 1. sıradaki konteyner, tetik (QR / simülasyon / yeniden yönlendirme), mesafe, süre, sokak geometrisi, duraklar |
| `staff_users` | e-posta, ad soyad, birim, rol (admin / operator = sürücü), atanmış kamyon (`truck_id`), etkinlik, bcrypt şifre özeti, `must_change_password` (geçici şifreyle girene yeni şifre zorunlu), `reset_requested_at` (şifre sıfırlama talebi) |
| `app_settings` | yöneticinin kaydettiği resmi değerler (motorin fiyatı, filo, kur, giderler, çalışma modu), son güncelleyen |

MS SQL uyumu için Türkçe metin alanları `Unicode`/`UnicodeText` (NVARCHAR) olarak tanımlanmıştır. JSON alanları metin olarak saklanır. Sonradan eklenen kolonlar, uygulama açılırken mevcut veritabanına **veri silinmeden** eklenir (PostgreSQL, MS SQL ve SQLite için ayrı SQL tipleriyle).

### 2.5 Canlı Dispatch Algoritması
1. `POST /api/qr/{kod}/report-full` → konteyner `FULL_URGENT`, doluluk %100, kuyrukta 1. sıra (en yeni ihbar en üstte).
2. **Kamyon seçimi (yoldaki kamyon kuralı):** İki aday karşılaştırılır:
   - tesiste bekleyen **en yakın müsait kamyon**,
   - **yolda olup kasasında yer kalan** en yakın kamyon (mevcut yük + rotadaki konteynerler + yeni konteyner ≤ %100).

   Konteynere daha yakın olan gider. Yoldaki kamyon seçilirse önce rotasındaki acil konteynere gider, yeni konteyner 2-Opt ile rotasına eklenir. Kasasında yer yoksa dikkate alınmaz ve tesisten yeni kamyon çıkar. Hiçbir kamyon uygun değilse konteynere en yakın görevdeki kamyonun rotası kapatılır (`REROUTED`) ve kalan durakları yeni rotaya taşınır.
3. Kamyon kapasitesi elverdiği sürece 1,5 km içindeki %75 üstü konteynerler ek durak olur.
4. OSRM `/table` ile duraklar arası gerçek yol mesafe matrisi alınır. Sıra **en yakın komşu + 2-Opt** ile iyileştirilir. Kamyon ve acil konteyner başta, tesis sonda sabit kalır.
5. OSRM `/route` ile sokak geometrisi çizilir. OSRM'ye ulaşılamazsa kuş uçuşu × 1,35 ile yedek rota kullanılır.
6. İlerleme iki modda izlenir (bkz. §9): **Simülasyon** modunda sunucuda zamana bağlıdır. **Gerçek saha** modunda kamyonun yeri sürücünün telefon konumundan gelir ve her durak sürücünün “Boşalttım” onayıyla kapanır. Kamyon konteynere ulaşınca konteyner “Boşaltıldı” (yeşil), tesise ulaşınca yük sıfırlanır ve kamyon “Müsait” olur. Birden çok ekran aynı durumu görür.

### 2.6 API Özeti
| Yöntem | Yol | Erişim |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | Açık (kayıt yalnız `@buca.bel.tr`, `@izmir.bel.tr`; girişte hız sınırı) |
| POST | `/api/auth/forgot` | Açık (şifremi unuttum talebi; e-postanın kayıtlı olup olmadığını belli etmez) |
| POST | `/api/auth/change-password` | JWT (her kullanıcı kendi şifresi) |
| GET | `/qr/{kod}`, `/api/qr/{kod}` | Açık (vatandaş) |
| POST | `/api/qr/{kod}/report-full` | Açık (vatandaş; aynı kişiden 10 dakikada en fazla 6 ihbar) |
| POST | `/api/sensors/{kod}/fill` | Sensör anahtarı (`X-Sensor-Key`) |
| GET | `/api/containers/{kod}/qr-image` | Açık (PNG) |
| GET | `/api/state`, `/api/queue`, `/api/trucks`, `/api/dispatches`, `/api/staff`, `/api/analytics/savings` | JWT |
| POST | `/api/simulate/random-report` | JWT |
| GET | `/api/settings` | JWT (tüm personel görür) |
| POST | `/api/driver/location`, `/api/driver/stop-done` | JWT (sürücü: konum paylaşımı ve durak onayı) |
| PUT / POST / PATCH | `PUT /api/settings`, `POST /api/simulate/reset`, `PATCH /api/staff/{id}`, `POST /api/staff/{id}/reset-password`, `POST/PATCH /api/trucks`, `POST /api/containers` | JWT + **yönetici** rolü |

### 2.7 FastAPI Nasıl Kullanıldı (zorunlu teknoloji)
Uygulamanın tamamı **FastAPI** üzerine kuruludur; ayrı bir web çatısı kullanılmamıştır.

| FastAPI özelliği | Projede kullanıldığı yer |
|---|---|
| `FastAPI(...)` uygulaması ve `lifespan` | `app/main.py`: açılışta tabloları oluşturur, eksik kolonları ekler, varsayılan yöneticiyi, 25 kamyonu ve konteynerleri yükler |
| `APIRouter` ile modüler yapı | `routers/auth.py` (kimlik), `routers/operations.py` (QR, dispatch, filo, sürücü, ayarlar); `include_router` ile bağlanır |
| **Dependency Injection** (`Depends`) | Veritabanı oturumu (`get_db`), giriş kontrolü (`get_current_staff`) ve yönetici kontrolü (`require_admin`) her uca bağımlılık olarak verilir. Kodda 37 yerde kullanılır |
| **Pydantic** şemaları | `app/schemas.py`: gelen veriler otomatik doğrulanır (ör. doluluk 0–100, `field_validator` ile belediye e-posta alan adı); hatalı istek `422` döner |
| `HTTPException` ve durum kodları | `201` oluşturuldu, `401` giriş yok, `403` yetki yok, `404` bulunamadı, `409` çakışma (ör. görevdeki araç bakıma alınamaz), `429` hız sınırı; mesajlar Türkçe |
| Güvenlik (`HTTPBearer`) | JWT token'ı `Authorization: Bearer` başlığından okunur |
| `StaticFiles` ve `FileResponse` | Personel paneli (`/`) ve vatandaş QR ekranı (`/qr/{kod}`) aynı sunucudan verilir; ayrı frontend sunucusu gerekmez |
| `Response` (PNG) | `/api/containers/{kod}/qr-image` her konteynerin QR kodunu resim olarak üretir |
| Otomatik API dokümanı | **`/docs`** (Swagger UI) ve `/redoc`: tüm uçlar tarayıcıdan denenebilir |
| `TestClient` | `tests/test_api.py`: 19 API testi, gerçek HTTP isteğiyle uçtan uca doğrulama (rota testleriyle toplam 22) |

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
| Bilgisayar klasör bağlantısı (remote-devices) | MCP sunucusu | Asistanın, ekibin bilgisayarındaki proje klasöründen bu dokümanı okuyup güncellemesi |
| _ChatGPT / Gemini_ | _Yapay zeka asistanı_ | _Ekip kullandıkça kayda eklenecek_ |
| _Atlassian (Jira) MCP, GitHub MCP_ | _MCP sunucusu (planlanan)_ | _Jira görevlerini ve PR'ları asistandan yönetmek. Kullanılırsa kayda eklenecek_ |

> Kural: Her yapay zeka kullanımında tarih, kişi, araç, amaç ve sonuç `docs/AI_KULLANIM_KAYDI.md` dosyasına bir satır olarak eklenir.

---

## 4. Görev Dağılımı ve Süreç Yönetimi

### 4.1 Roller
| Üye | Sorumluluk alanı | Sahip olduğu modüller |
|---|---|---|
| **Bekteiit** | Proje lideri; backend çekirdeği, veritabanı (PostgreSQL + MS SQL), kimlik doğrulama, doküman | `database.py`, `models.py`, `schemas.py`, `routers/auth.py`, MS SQL testi, `PROJE_DOKUMANI.md` |
| **Hasan** | Rota ve dispatch servisleri, canlı harita, gerçek saha modu | `services/routing.py`, `services/overpass.py`, `routers/operations.py` (dispatch motoru), `tests/` |
| **Arman** | Frontend paneli, QR ekranı, maliyet modeli, canlı yayın testi | `frontend/index.html`, `frontend/qr.html`, maliyet sayfası, Render + Supabase testi |

Proje lideri Jira'da sprintleri açar, görevleri atar ve sprint sonunda sprinti kapatır. Görevlerin kime atandığı §4.3'teki tabloda Jira ile birebir aynıdır.

### 4.2 Süreç
- **Zaman çizelgesi:** Proje konusu dönem içinde hocaya sözlü olarak anlatılıp onaylandı ve teslim tarihi verildi. Geliştirme **11–15 Aralık 2026** arasında, 4 sprintte yapıldı. Ara sunum yapılmadı; teslim tek seferde, **15 Aralık**'tadır.
- **Jira:** Görevler sprintlere bölündü, her görev bir ekip üyesine atandı ve durumu (Yapılacaklar → Devam Ediyor → İncelemede → Tamam) güncel tutuldu. Ayrıntı §4.3'te.
- **Git/GitHub:** Ekip tek `main` dalı üzerinde çalıştı. Her değişiklik testler geçtikten sonra commit'lendi ve push edildi. Ayrıntı: [`docs/GIT_AKISI.md`](docs/GIT_AKISI.md).
- **Kalite:** Push öncesi `pytest` yerelde çalıştırılır; GitHub Actions aynı testleri her push'ta tekrar çalıştırır.
- **Yayın:** Render, `main`'e her push'ta uygulamayı otomatik yeniden yayınlar.

### 4.3 Jira Kullanımı (zorunlu araç)
| Öğe | Değer |
|---|---|
| Jira projesi | **EcoRoute** (`bekteiit.atlassian.net`), Scrum panosu, görev anahtarı **`SCRUM`** |
| Proje lideri / Jira yöneticisi | Bekteiit |
| Görev sayısı | 21 görev (SCRUM-1 … SCRUM-21; SCRUM-4, SCRUM-2'nin alt görevi) |
| İş akışı | Yapılacaklar → Devam Ediyor → İncelemede → Tamam |

**Sprintler ve görevler**

| Sprint | Tarih | Görev | Sorumlu | Durum |
|---|---|---|---|---|
| **0 · Altyapı ve Veri Kurulumu** | 11 Ara | SCRUM-1 Proje mimarisi ve GitHub ekip kurulumu | Bekteiit | Tamam |
| | | SCRUM-2 Bulut veritabanı (Supabase PostgreSQL) modelleri | Bekteiit | Tamam |
| | | └ SCRUM-4 Konteyner, kamyon ve tesis tablolarının oluşturulması | Bekteiit | Tamam |
| | | SCRUM-3 Buca OpenStreetMap Overpass API entegrasyonu | Hasan | Tamam |
| | | SCRUM-5 Buca katı atık boşaltma tesisi tanımlaması | Arman | Tamam |
| **1 · Güvenlik, QR ve Algoritma** | 11–13 Ara | SCRUM-6 İzmir Belediyesi personel kayıt ve JWT girişi | Bekteiit | Tamam |
| | | SCRUM-7 Kayıtsız tek dokunuş DOLU QR sayfası | Arman | Tamam |
| | | SCRUM-8 QR ihbarını 1. sıraya alma ve en yakın araç seçimi | Hasan | Tamam |
| | | SCRUM-9 Gerçek sokak yol tarifi (OSRM + 2-Opt) | Hasan | Tamam |
| **2 · Arayüz ve Canlı Harita** | 11–14 Ara | SCRUM-10 Sol ikon menülü 4 sayfalı panel | Arman | Tamam |
| | | SCRUM-11 Sayfa 1: boş/dolu araç ve 1. sıra konteyner özeti | Arman | Tamam |
| | | SCRUM-12 Sayfa 2: çizgi film kamyonlu canlı Buca haritası | Hasan | Tamam |
| **3 · Maliyet, Doküman ve Final** | 11–15 Ara | SCRUM-14 Sayfa 3–4: güncel maliyet (87,20 TL/L) ve QR ekranı | Arman | Tamam |
| | | SCRUM-17 Canlı yayında veritabanı şifresi hatasının düzeltilmesi | Bekteiit | Tamam |
| | | SCRUM-18 Yoldaki boş kapasiteli kamyonun yeni ihbarı alması | Hasan | Tamam |
| | | SCRUM-19 Şifremi unuttum, geçici şifre ve şifre değiştirme | Bekteiit | Tamam |
| | | SCRUM-20 Gerçek saha modu, doluluk sensörü ve sahte ihbar sınırı | Hasan | Tamam |
| | | SCRUM-21 MS SQL Server uyumluluk testi | Bekteiit | Tamam |
| | | SCRUM-15 Final PROJE_DOKUMANI.md ve prompt kanıt dosyası | Bekteiit | Devam ediyor |
| | | SCRUM-16 Render + Supabase canlı test ve final sunumu | Arman | Devam ediyor |
| | | SCRUM-13 Final demo senaryosu ve teslim provası | Bekteiit | Yapılacak (15 Ara) |

İş yükü: Bekteiit 9, Hasan 6, Arman 6 görev. Dört sprintten ilk üçü kapatılmıştır; son sprint teslim günü (15 Aralık) kapanacaktır.

**Jira ↔ Git eşleşmesi:** İlk commit'lerde Jira anahtarı yerine kendi kısaltmamız `ECO-` kullanıldı. Hangi commit'in hangi Jira görevine ait olduğu aşağıdadır; bundan sonraki commit'ler doğrudan `SCRUM-xx` ile başlar.

| Commit | Tarih | Jira görevleri |
|---|---|---|
| `ECO-1: EcoRoute ilk sürüm` | 11 Ara | SCRUM-1 … SCRUM-12, SCRUM-14 (ilk sürümler) |
| `ECO-3: Veritabanı şifresi güvenli kodlama` | 11 Ara | SCRUM-17 |
| `ECO-5: Şifre sıfırlama, gerçek saha modu, sensör, kötüye kullanım sınırı` | 13 Ara | SCRUM-18, SCRUM-19, SCRUM-20 (+ SCRUM-21 için MS SQL ayarı) |
| `ECO-6: Proje dokümanı …` | 13 Ara | SCRUM-15 |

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
- Geliştirme saat ücreti ve saat sayısı varsayımdır (ticari ürün olarak tam geliştirme süresi tahmini).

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

### 5.4 Kaynaklar (gerçek veriler)
- Buca filosu ve kapasitesi: Buca Belediyesi açıklaması, “Daha Temiz Bir Buca” (25 çöp toplama aracı, 49 mıntıka, 3 vardiya, günde 380 ton evsel atık; 290 yeni nesil yer üstü, 100 yer altı konteyner).
- İzmir motorin fiyatı: 8 Aralık 2026 itibarıyla 87,20 TL/L (Gazete Oksijen, Paratic).
- Boşaltma noktası: Buca Belediyesi Temizlik İşleri Müdürlüğü Şantiyesi, Mustafa Kemal Mahallesi (haritadaki konum yaklaşıktır).
- İlçe genelindeki toplam konteyner sayısı kamuya açık kaynaklarda bulunamadı; 4.000 varsayımdır, belediyeden alınacak veriyle güncellenmelidir.

---

## 6. Kurulum (Değerlendirme İçin)
```bash
pip install -r requirements.txt          # MS SQL için: pip install -r requirements-mssql.txt
uvicorn app.main:app --reload
# Panel:  http://127.0.0.1:8000   (yeni kurulumda: admin@buca.bel.tr / Buca2026!)
# QR:     http://127.0.0.1:8000/qr/BUCA-007
# API:    http://127.0.0.1:8000/docs
pytest -q                                 # testler (pip install -r requirements-dev.txt)
```
Varsayılan yönetici şifresi yalnız ilk kurulum içindir. Bu şifreyle girildiğinde panel kırmızı uyarı gösterir. **Canlı sitede şifre değiştirilmiştir.**

**MS SQL ile çalıştırma (Apple Silicon Mac'te denendi):**
```bash
docker compose -f docker-compose.mssql.yml up -d          # SQL Server 2022 (Rosetta ile)
docker exec -it ecoroute-mssql /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa \
  -P 'EcoRoute!2026' -C -Q "CREATE DATABASE ecoroute"
brew tap microsoft/mssql-release https://github.com/Microsoft/homebrew-mssql-release
HOMEBREW_ACCEPT_EULA=Y brew install msodbcsql18           # ODBC Driver 18
pip install -r requirements-mssql.txt                     # pyodbc
DATABASE_URL='mssql+pyodbc://sa:EcoRoute!2026@localhost:1433/ecoroute?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes' \
  uvicorn app.main:app --port 8000
```
Başarılı bağlantıda log'da `EcoRoute hazır — veritabanı: mssql` yazar ve panelde **DB: mssql** görünür.

---

## 7. Yönetici İşlevleri (Filo & Personel)
- **Araç ekleme / düzenleme / bakıma alma:** `POST /api/trucks`, `PATCH /api/trucks/{id}`. Bakımdaki araca görev atanmaz; görevdeki araç bakıma alınamaz.
- **Konteyner ekleme / kaldırma:** Haritada “＋ Konteyner ekle” → konuma tıkla → mahalle/sokak gir (`POST /api/containers`). Yeni konteynerin QR kodu otomatik oluşur. Görev geçmişi olan konteyner kayıt bütünlüğü için silinemez.
- **Yeni personel:** Kayıt olan sürücü, yönetici ekranında “Yeni personel · kamyon bekliyor” kartında görünür, sesli uyarı verilir; yönetici tek seçimle kamyon atar.
- **Şifre sıfırlama talepleri:** “Şifremi unuttum” diyen personel aynı kartta “Şifre sıfırlama talebi” olarak görünür. Yönetici tek kullanımlık geçici şifre üretir.
- **Çalışma modu:** Simülasyon / Gerçek saha seçimi bu sayfadan yapılır (bkz. §9).

---

## 8. Güvenlik ve Hesap Yönetimi
| Özellik | Nasıl çalışır |
|---|---|
| Şifre saklama | Şifreler düz metin olarak tutulmaz; **bcrypt** özeti saklanır. Oturum **JWT** ile taşınır. |
| Şifremi unuttum | Personel giriş ekranından e-postasını yazar → talep yöneticinin ekranına düşer (sesli uyarı) → yönetici **geçici şifre** üretir → personel bu şifreyle girince **yeni şifresini belirlemeden** hiçbir sayfayı göremez (sunucu `403` döner). |
| Şifremi değiştir | Her kullanıcı menüden mevcut şifresini girerek değiştirir. |
| Varsayılan şifre uyarısı | Yönetici ilk kurulum şifresini kullanıyorsa özet ekranında kırmızı uyarı çıkar. Giriş ekranında hiçbir şifre önceden yazılı gelmez. |
| Hız sınırı (kötüye kullanım) | Aynı kişiden 10 dakikada en fazla **6 QR ihbarı** ve aynı hesaba en fazla **10 giriş denemesi**. Aşılırsa `429` ve Türkçe uyarı döner. Değerler ortam değişkeniyle ayarlanır. |
| Rol koruması | Sürücü Maliyet sayfasını göremez ve hiçbir ayarı değiştiremez. Kural yalnız arayüzde değil sunucuda da uygulanır. |
| Gizli bilgiler | Veritabanı adresi ve şifreler kodda değil Render ortam değişkenlerinde durur. Bağlantı hatalarında log'a şifre yazılmaz. |

---

## 9. Çalışma Modları ve Sensör Bağlantısı
- **Simülasyon (demo):** Kamyonlar rotada kendiliğinden ilerler, varınca otomatik boşaltır. Sunum ve deneme içindir.
- **Gerçek saha:** Kamyonun haritadaki yeri sürücünün telefonundan gelir (**Konumumu paylaş**, 8 saniyede bir). Sürücü her konteynerde **“Boşalttım”**, en sonda **“Tesiste yükü boşalttım”** onayı verir. Kazara basılmaması için butonlara iki kez dokunulur. Tesis onayı, rotadaki tüm konteynerler boşaltılmadan verilemez.
- **Doluluk sensörü (ileriye dönük):** Konteynere takılacak bir sensör `POST /api/sensors/{kod}/fill` ucuna doluluk yüzdesi gönderebilir. %75 üstü sarı, **%95 ve üstü otomatik acil ihbar** olur ve vatandaş QR ihbarıyla aynı dispatch akışını başlatır.

---

## 10. Test ve Doğrulama
| Kontrol | Sonuç |
|---|---|
| Otomatik testler (`pytest -q`) | **22 test geçti** (kimlik doğrulama, roller, QR ihbarı, dispatch, yoldaki kamyon kuralı, şifre sıfırlama, hız sınırı, gerçek saha modu, sensör) |
| GitHub Actions | Her `push` sonrası testler otomatik çalışır |
| Canlı yayın | Render + Supabase PostgreSQL üzerinde çalışıyor; QR kodu farklı telefonlardan mobil veriyle denendi |
| **MS SQL Server 2022** | Docker üzerinde denendi. Uygulama tabloları oluşturdu, 25 kamyon ve 18 konteyneri MS SQL'e yazdı, panel **DB: mssql** ile çalıştı (13.12.2026) |

![MS SQL testi: panelde DB: mssql](docs/img/mssql_test.png)

---

## 11. Bu Dokümanı Oluşturan Prompt
Doküman, yapay zeka asistanına (Claude) verilen aşağıdaki istemlerle hazırlanmış, ardından ekip tarafından GitHub'da düzenlenmiştir. Aşağıdaki metin, oturumlar boyunca verilen istemlerin birleştirilmiş hâlidir.

```text
Programlama II dersi için "EcoRoute — Akıllı Atık Toplama ve Dinamik Rota Optimizasyonu"
projesinin teslim dokümanını PROJE_DOKUMANI.md olarak Türkçe hazırla. Pilot bölge İzmir Buca.

Zorunlu bölümler (hocanın şartları):
1. Projenin amacı ve hedef kitlesi (vatandaş, sürücü, Temizlik İşleri yöneticisi, belediye).
2. Kullanılan teknolojiler ve mimari yapı. FastAPI zorunlu; FastAPI'nin hangi özelliklerinin
   nerede kullanıldığını göster. Veritabanı modeli, dispatch algoritması (OSRM + 2-Opt),
   API uçları ve roller (yönetici / sürücü) yer alsın. Mermaid ile mimari şema çiz.
3. Geliştirmede kullanılan MCP sunucuları ve Skill'ler: araç, türü ve amacı tablo hâlinde;
   ayrıntılı kayıt docs/AI_KULLANIM_KAYDI.md dosyasında.
4. Görev dağılımı ve süreç yönetimi: ekip Bekteiit (lider), Hasan, Arman. Jira zorunlu;
   gerçek Jira panosundaki sprintleri, görevleri, sorumluları, durumları ve
   Jira–Git commit eşleşmesini yaz.
5. Maliyet hesabı ve kazanç modeli: gerçek fiyatlarla (Render, Supabase, motorin 87,20 TL/L,
   Buca'nın 25 aracı) gider tablosu, belediyeye yakıt/CO₂ tasarrufu ve B2G SaaS gelir modeli.
   Varsayımları ve kaynakları açıkça belirt.

Ek olarak: kurulum adımları (PostgreSQL ve MS SQL Server; hoca MS SQL kullanıyor),
güvenlik ve hesap yönetimi (şifremi unuttum, geçici şifre, hız sınırı), çalışma modları,
test ve doğrulama sonuçları (pytest, canlı yayın, MS SQL ekran görüntüsü).
Kısa, açık, tablolu yaz; uydurma veri kullanma, bilinmeyen değerleri "varsayım" diye işaretle.
```
