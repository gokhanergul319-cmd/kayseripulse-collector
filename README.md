# KayseriPulse etkinlik toplayıcı

Kayseri'deki resmi kaynaklardan etkinlikleri günde iki kez toplayıp `data/events_feed.json`
dosyasına yazar. Yalnızca Python standart kütüphanesini kullanır; ücretli hiçbir servis yoktur.

## Yerelde çalıştırma

```
python -m unittest discover -s tests -v
python -m collector.collect
```

## Kurallar

- `robots.txt` kurallarına uyulur, aynı siteye istekler arasında beklenir.
- Kaynakta olmayan fiyat, saat, koordinat veya seans üretilmez.
- Bir kaynak hata verirse onun önceki (tarihi geçmemiş) etkinlikleri korunur.
- Kullanım koşulları otomatik erişimi yasaklayan siteler eklenmez
  (gerekçeler: `config/sources.json` → `excluded`).

## Sinema seansları

| Sağlayıcı | Salonlar | Not |
|---|---|---|
| `siberofis` | Forum Kayseri, Kayseri Park | sinema.siberofis.com açık API'si (anahtarsız) |
| `cinefora` | İldem Park | Salonun kendi sitesi; yalnızca olgusal bilgi alınır, afiş ve özet kopyalanmaz |

Bir sağlayıcıyı kapatmak için `config/sources.json` → `cinema_providers` listesinden çıkarın.
Kaynağı olmayan salonlara `config/cinemas.json` içinden elle seans eklenebilir:
`movie_title`, `date`, `time` ve `https://` ile başlayan `source_url` zorunludur.

## GitHub kurulumu (ücretsiz)

1. github.com'da **public** (herkese açık) yeni bir depo açın. Public depolarda standart
   runner ücretsizdir ve site beslemeyi anahtar gerektirmeden okuyabilir.
2. Yalnızca bu klasörün içeriğini yükleyin. PHP sitesinin dosyalarını **yüklemeyin**.
   Web arayüzünden yüklerken `.github/workflows/collect.yml` yolunun korunduğunu kontrol edin.
3. Depoda **Settings → Actions → General → Workflow permissions → Read and write permissions** seçin.
4. **Actions → Etkinlik topla → Run workflow** ile ilk çalıştırmayı yapın.
5. Besleme adresi: `https://raw.githubusercontent.com/KULLANICI/DEPO/main/data/events_feed.json`
6. Sitenin yönetim panelinde **Senkron** sayfasına bu adresi kaydedip "Şimdi senkronize et"e basın.
   Çalışıyorsa "Otomatik senkronizasyon" kutusunu işaretleyin.

## Bilinmesi gerekenler

- GitHub, 60 gün boyunca hareket olmayan public depolarda zamanlanmış iş akışlarını durdurur.
  Actions sayfasından yeniden etkinleştirilir.
- Zamanlanmış çalışmalar yoğunlukta gecikebilir.
- Bazı siteler yurt dışı sunuculardan gelen istekleri engelleyebilir. Böyle bir kaynak
  yönetim panelinde "Başarısız" görünür; diğerleri çalışmaya devam eder.
- Ücretli runner, büyük makine veya ek dakika satın alımı gerekmez; bunları açmayın.

## Kütüphaneler

`collector/libraries.py` her çalışmada Büyükşehir açık veri setini (CC BY 4.0, atıf zorunlu) ve
`kutuphane.kayseri.bel.tr` sayfalarını okur. Eşleştirme listesi `config/libraries.json` dosyasındadır.
Bir sayfa okunamazsa o kütüphanenin önceki bilgisi korunur.

## Konser ve tiyatro

`collector/stage.py`: Erciyes Kültür Merkezi, JJ Pub Kayseri ve Kayseri Devlet Tiyatrosu.
Elenen kaynaklar ve nedenleri `config/sources.json` içindeki `excluded` listesindedir.

## Veri ve görsel hakları

Bu bir üniversite ders projesidir; ticari amaç taşımaz.

- Kütüphane konum verisi: [Kayseri Büyükşehir Belediyesi Açık Veri Portalı](https://acikveri.kayseri.bel.tr/veri-seti/kayseri-kutuphaneler/31), CC BY 4.0.
- Etkinlik ve film açıklamaları ile afişler ilgili mekan, kurum veya kaynak siteye aittir ve açık lisanslı değildir.
  Depoda görsel dosyası tutulmaz; yalnızca kaynaktaki adrese bağlantı verilir. Her kayıtta kaynak bağlantısı bulunur.
- Hak sahibiyseniz ve bir içeriğin kaldırılmasını istiyorsanız bu depoda bir "issue" açın.
