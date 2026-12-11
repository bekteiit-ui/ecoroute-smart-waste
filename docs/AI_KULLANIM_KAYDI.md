# Yapay Zeka, MCP ve Skill Kullanım Kaydı

Ders kuralı gereği geliştirmede kullanılan yapay zeka araçları, MCP sunucuları ve Skill'ler burada kayıt altına alınır. **Her kullanımda yeni bir satır ekleyin.**

## Tanımlar
- **MCP (Model Context Protocol) sunucusu:** Yapay zeka asistanının dış bir sisteme (dosyalar, Jira, GitHub, hafıza vb.) bağlanmasını sağlayan standart bağlayıcı.
- **Skill:** Asistanın belirli bir işi (ör. grafik tasarımı, belge üretimi) tutarlı yapması için yüklenen talimat ve script paketi.

## Kayıt
| Tarih | Kişi | Araç | Tür | Amaç | Sonuç / etkilenen dosyalar |
|---|---|---|---|---|---|
| 2026-12-11 | _ekip_ | Claude (claude.ai, ajan modu) | Yapay zeka asistanı | Gereksinim metninden projenin tamamını üretmek | `app/*`, `frontend/*`, `requirements.txt` |
| 2026-12-11 | _ekip_ | `dataviz` | Skill | Maliyet sayfasındaki KPI kartları, karşılaştırma çubukları ve durum renklerinin (her renk bir etiketle) kuralları | `frontend/index.html` (Sayfa 1 ve 3) |
| 2026-12-11 | _ekip_ | `memory` | MCP sunucusu | Proje bağlamını (ekip, ders kuralları, MS SQL) sonraki oturumlar için saklamak | — |
| 2026-12-11 | _ekip_ | Dosya ve terminal araçları | Asistan çalışma ortamı | Dosya yazma, Python derleme kontrolü, OSRM/Overpass olmadan rota testlerini çalıştırma | `tests/test_routing.py` |
| 2026-12-11 | _ekip_ | Claude | Yapay zeka asistanı | Projenin ders kurallarına uygunluğunu denetlemek, eksikleri listelemek | — |
| 2026-12-11 | _ekip_ | Web arama (Claude aracı) | Asistan aracı | Render, Supabase, Neon fiyatları ve USD/TRY kuru | `PROJE_DOKUMANI.md` §5, maliyet sayfası |
| 2026-12-11 | _ekip_ | Claude | Yapay zeka asistanı | Eksikleri tamamlamak: MS SQL için NVARCHAR, gider kalemleri, testler, CI, doküman, Jira planı | `app/models.py`, `app/routers/operations.py`, `tests/*`, `docs/*`, `PROJE_DOKUMANI.md` |
| | | | | | |

## Ekibin dolduracağı alanlar
- Kişi sütununa o oturumu yürüten üyeyi yazın (Bek / Hasan / Arman).
- ChatGPT, Gemini veya başka bir araç kullanıldığında aynı biçimde ekleyin.
- İleride Jira veya GitHub için bir MCP bağlayıcısı kullanılırsa (ör. Atlassian MCP ile görev açma) “MCP sunucusu” türüyle kaydedin.
- Yapay zekanın ürettiği kodu ekipten biri gözden geçirdiyse “Sonuç” sütununa “X tarafından incelendi, PR #n” yazın.
