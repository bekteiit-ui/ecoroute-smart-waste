# Git / GitHub Çalışma Akışı

**Depo:** `github.com/bekteiit-ui/ecoroute-smart-waste` · **Dal:** `main`

## Nasıl çalıştık
Proje kısa sürede (11–15 Aralık 2026) ve küçük bir ekiple geliştirildiği için tek `main` dalı kullanıldı. Her değişiklikte aynı adımlar izlendi:

```bash
git pull --rebase                 # önce GitHub'daki son hâli al
source .venv/bin/activate
pytest -q                         # testler geçmeden commit yok
git add .
git commit -m "SCRUM-18: Yoldaki boş kapasiteli kamyonun yeni ihbarı alması"
git push                          # Render otomatik yeniden yayınlar
```

## Commit mesajı
`<Jira anahtarı>: <ne yapıldı>`. İlk commit'lerde `ECO-` kısaltması kullanıldı; bunların hangi Jira görevine (`SCRUM-xx`) ait olduğu `PROJE_DOKUMANI.md` §4.3'teki tabloda yazılıdır. Yeni commit'ler doğrudan `SCRUM-xx` ile başlar.

## Kalite kontrol
- Yerelde `pytest -q` (22 test).
- GitHub Actions (`.github/workflows/ci.yml`) aynı testleri her push'ta çalıştırır.
- Render yalnızca push edilen `main`'i yayınlar; canlı adres: https://ecoroute-smart-waste-1.onrender.com

## Gizli bilgiler
`.env`, veritabanı dosyaları ve `.venv` `.gitignore` ile depo dışında tutulur. Veritabanı adresi ve şifreler yalnızca Render ortam değişkenlerindedir.

## Yapay zeka ile üretilen kod
Yapay zekanın ürettiği her değişiklik ekipten biri tarafından yerelde çalıştırılıp testleri geçtikten sonra commit'lendi. Kullanım kaydı: `docs/AI_KULLANIM_KAYDI.md`.
