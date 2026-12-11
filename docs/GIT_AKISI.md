# Git / GitHub Çalışma Akışı

## Dallar
| Dal | Amaç |
|---|---|
| `main` | Her zaman çalışan, sunuma hazır sürüm. Doğrudan push kapalı. |
| `develop` | Sprint boyunca birleştirilen işler. |
| `feature/ECO-<no>-<kisa-ad>` | Her Jira görevi için bir dal. Örnek: `feature/ECO-11-osrm-table` |

GitHub → Settings → Branches: `main` ve `develop` için “Require a pull request before merging” ve “Require status checks (CI)” açın.

## Günlük akış
```bash
git checkout develop && git pull
git checkout -b feature/ECO-11-osrm-table
# ... değişiklikler ...
git add -A
git commit -m "ECO-11: OSRM table ile mesafe matrisi"
git push -u origin feature/ECO-11-osrm-table
# GitHub'da develop'a PR aç → bir ekip arkadaşı inceler → CI yeşil → birleştir
```

## Commit mesajı
`ECO-<no>: <ne yapıldı>`. Jira anahtarı commit'te olunca GitHub ile bağlanan Jira'da görev otomatik bağlanır (Jira → GitHub for Jira uygulaması).

## Sprint sonu
`develop` → `main` PR'ı açılır, etiket verilir: `git tag v0.1-ara-sunum`, `v1.0-final`.

## Yapay zeka ile üretilen kod
- İlk iskelet tek bir commit ile eklenir: `ECO-1: Yapay zeka destekli ilk iskelet (bkz. docs/AI_KULLANIM_KAYDI.md)`.
- Sonraki her değişiklik, sahibi olan üyenin dalında ve kendi PR'ında yapılır. Böylece kimin neyi incelediği ve geliştirdiği Git geçmişinde gerçek haliyle görünür.
