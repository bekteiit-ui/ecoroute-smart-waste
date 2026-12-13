# Sürüm Notları

## ECO-4 — Yoldaki kamyonun yeni ihbarı alması
- Yeni bir DOLU ihbarında tesisteki en yakın boş kamyon ile yoldaki (boş yeri olan) en yakın kamyon karşılaştırılır; daha yakın olan gider.
- Kamyonda yer yoksa (mevcut yük + rotadaki konteynerler + yeni konteyner > %100) o kamyon dikkate alınmaz, tesisten yeni kamyon çıkar.
- Kamyonun rotasında daha önce bildirilmiş acil konteyner varsa önce ona gidilir; yeni konteyner 2-Opt ile rotaya eklenir.

## ECO-5 — Eksiklerin tamamlanması
- **Şifremi unuttum:** Giriş ekranından talep → yönetici ekranında "Şifre sıfırlama talebi" → yönetici tek kullanımlık geçici şifre üretir → kullanıcı ilk girişte yeni şifresini belirlemek zorundadır (`POST /api/auth/forgot`, `POST /api/staff/{id}/reset-password`, `POST /api/auth/change-password`). Yanıt e-postanın kayıtlı olup olmadığını belli etmez.
- **Şifremi değiştir:** Tüm kullanıcılar için menüde. Varsayılan yönetici şifresi kullanılıyorsa özet ekranında uyarı çıkar.
- **Giriş ekranı:** Herkese açık sitede yönetici şifresi artık önceden yazılı gelmiyor.
- **Gerçek saha modu:** Yönetici "Filo & Personel → Çalışma modu"ndan seçer. Gerçek modda kamyonun yeri sürücünün telefon konumundan gelir (`POST /api/driver/location`), sürücü her durakta "Boşalttım" ile onaylar (`POST /api/driver/stop-done`); tesis, konteynerler boşaltılmadan onaylanamaz. Simülasyon modu demo için korunur.
- **Sensör bağlantısı:** `POST /api/sensors/{kod}/fill` (başlık `X-Sensor-Key`). %75 üstü sarı, %95 ve üstü otomatik acil ihbar.
- **Kötüye kullanım sınırı:** Aynı kişiden 10 dakikada en fazla 6 QR ihbarı ve 10 giriş denemesi (ayarlanabilir); aşılırsa 429 ve Türkçe uyarı.
- **Veritabanı geçişi:** Yeni kolonlar (`must_change_password`, `reset_requested_at`) uygulama açılırken mevcut veritabanına veri silmeden eklenir.
- **MS SQL (Apple Silicon):** `docker-compose.mssql.yml` M1–M4 Mac'lerde çalışacak şekilde güncellendi.
