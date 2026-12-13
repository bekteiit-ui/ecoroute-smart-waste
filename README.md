# EcoRoute — Akıllı Atık Toplama ve Dinamik Rota Optimizasyonu (Buca Pilotu)

## Yerel çalıştırma
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
- Canlı site: https://ecoroute-smart-waste-1.onrender.com
- Panel: http://127.0.0.1:8000  (yeni yerel kurulumda: `admin@buca.bel.tr` / `Buca2026!`; ilk girişte değiştirin)
- Vatandaş ekranı: http://127.0.0.1:8000/qr/BUCA-007
- API belgesi: http://127.0.0.1:8000/docs

### Telefonla QR testi
QR kodları paneli açtığınız adresi içerir. Telefonun bilgisayara ulaşabilmesi için:
```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
Telefon ve bilgisayar aynı Wi-Fi'de olmalıdır. Panel 127.0.0.1'den açılsa bile QR'lar otomatik olarak bilgisayarın yerel ağ IP'sini (ör. `http://192.168.1.34:8000/qr/BUCA-001`) içerir. QR sayfasının üstünde hangi adresin kullanıldığı yazar.
macOS "gelen bağlantılara izin verilsin mi?" diye sorarsa **İzin Ver** deyin. Okul/kampüs ağları cihazlar arası bağlantıyı engelleyebilir. O durumda telefonun kişisel erişim noktasına bağlanın ya da Render adresini kullanın (`PUBLIC_BASE_URL`).

`DATABASE_URL` yoksa SQLite'a düşer. Uzak veritabanına bağlanılamazsa da SQLite'a geçer.

### MS SQL Server
```bash
pip install -r requirements-mssql.txt      # + Microsoft ODBC Driver 18
docker compose -f docker-compose.mssql.yml up -d   # (isteğe bağlı) yerel SQL Server
```
`.env` için `.env.example` dosyasındaki `mssql+pyodbc://` örneğini kullanın.

### Testler
```bash
pip install -r requirements-dev.txt
pytest -q
```

## Dokümanlar
- [PROJE_DOKUMANI.md](PROJE_DOKUMANI.md): hocaya teslim edilecek proje dokümanı
- [docs/JIRA_SPRINT_PLANI.md](docs/JIRA_SPRINT_PLANI.md): Jira sprint özeti
- [docs/GIT_AKISI.md](docs/GIT_AKISI.md)
- [docs/AI_KULLANIM_KAYDI.md](docs/AI_KULLANIM_KAYDI.md): MCP ve Skill kaydı

## Render
Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
Ortam değişkenleri: `DATABASE_URL`, `SECRET_KEY`, `PUBLIC_BASE_URL` (QR'ların https adresi için önerilir).

## Uç noktalar
| Yöntem | Yol | Erişim |
|---|---|---|
| POST | /api/auth/register, /api/auth/login | Açık |
| GET | /api/auth/me | JWT |
| GET | /qr/{code}, /api/qr/{code} | Açık (vatandaş) |
| POST | /api/qr/{code}/report-full | Açık (vatandaş) |
| GET | /api/containers/{code}/qr-image[?download=true] | Açık (PNG) |
| GET | /api/state, /api/containers, /api/trucks, /api/depot, /api/queue, /api/dispatches, /api/staff, /api/analytics/savings | JWT |
| POST | /api/simulate/random-report, /api/simulate/reset | JWT |

## Dispatch akışı
QR "DOLU" → konteyner `FULL_URGENT` + kuyrukta 1. sıra → en yakın müsait kamyon (yoksa en yakın görevdeki kamyon yeniden yönlendirilir)
→ OSRM table + 2-Opt ile durak sırası (kamyon → acil konteyner → kapasite elverdiğince yakın ≥%75 konteynerler → Boşaltma Tesisi)
→ OSRM route ile sokak geometrisi → sunucu zamanına bağlı canlı ilerleme: konteynere varınca "Boşaltıldı" (yeşil), tesiste yük boşaltılır, kamyon "Müsait".
