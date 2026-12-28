# Shopee Product Scraper

Python CLI untuk mengambil daftar produk toko Shopee beserta deskripsi, gambar,
stok, dan varian/model. Aplikasi sudah modular, memakai `session.json`, dan
menyimpan hasil di `products/`.

## Fitur

- Memakai `session.json` bila masih valid untuk toko yang dipilih; tidak selalu
  meminta cURL.
- Input cURL tempel beberapa baris, lalu submit dengan Enter dua kali. Aplikasi
  menyiapkan seluruh teks di memori, memparsing sekali, lalu menguji dan menyimpan
  ke `session.json` hanya jika valid.
- Tampilan terminal dengan Rich dan prompt_toolkit: layar awal, panel session,
  progress bar, dan hasil.
- Profil kecepatan `low`, `normal`, `fast`, dan `max`.
- Scrape dapat diulang tanpa memulai dari nol; item berhasil di-skip, item gagal
  diambil ulang.
- Kode dipisah per kelompok fungsi: cURL, session, katalog, produk, storage,
  scraper, UI, dan CLI.

## Status

- Python 3.10+; 17 uji unit/integration lulus dengan fetcher palsu.
- Uji tidak memanggil Shopee. Jalan nyata bergantung pada session/header dan
  kebijakan anti-bot Shopee.
- Aplikasi tidak memecahkan captcha dan tidak memakai proxy generik untuk
  request berisi cookie.
- Data produk hasil scrape adalah snapshot, bukan informasi real-time.

## Prasyarat

- Python 3.10+
- `requests`, `rich`, `prompt_toolkit`

Instal di virtual environment:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

Jalankan:

```bash
python3 app.py
```

Atau sebagai modul:

```bash
python3 -m shopee_scraper.cli
```

Kalau package sudah dipasang, perintah `shopee-scraper` tersedia.

## Cara menjalankan

```bash
python3 app.py
```

Aplikasi meminta link toko Shopee. Setelah itu ia mencoba `session.json` untuk
toko tersebut. Jika valid, aplikasi memakai session dan tidak meminta cURL. Jika
tidak ada atau tidak valid, aplikasi meminta cURL baru.

Input cURL:

1. Tempel seluruh cURL, termasuk baris lanjutan.
2. Tekan Enter pada baris kosong pertama untuk menandai selesainya tempelan.
3. Tekan Enter lagi untuk submit.

Aplikasi tidak memparsing tiap baris. Semua baris disimpan di memori, lalu
diparse sekali saat submit. Jika valid, session disimpan ke `session.json`
(mode 600). Jika tidak valid, aplikasi menampilkan error dan meminta cURL baru;
session lama tidak disimpan sebagai pengganti. Untuk cURL yang mengandung baris
kosong, gunakan `--curl-file` agar tidak ambigu.

Contoh non-interaktif:

```bash
python3 app.py --curl-file curl.txt --link https://shopee.co.id/cncstore_bandung
```

## Mengambil cURL yang benar

1. Buka halaman toko Shopee di browser desktop.
2. Buka DevTools (F12) -> tab Network.
3. Muat ulang halaman atau buka tab Produk.
4. Cari request `get_products_tab_data_v2` (daftar produk toko).
5. Klik kanan request -> Copy -> Copy as cURL.
6. Tempel ke aplikasi, lalu submit dengan Enter dua kali.

Untuk scraping, lebih aman memakai cURL request daftar produk. Header/signature
bisa terikat pada request itu. Request `get_shop_base_v2` bisa lulus validasi
session tetapi daftar produk tetap bisa menolak 90309999; jika terjadi, ambil
ulang cURL dari request daftar produk.

Pastikan yang disalin adalah cURL lengkap, termasuk cookie dan header. Jangan
hanya menyalin cookie. Session Shopee butuh header anti-bot/signature seperti
`x-sap-*`, `af-ac-enc-*`, dan header lain pada cURL.

Jika request yang dipakai adalah halaman produk, aplikasi tetap bisa memakai
header-nya. Untuk validasi, aplikasi memakai endpoint daftar produk; request
`get_shop_base_v2` saja bisa lulus sementara daftar produk menolak 90309999.

Aplikasi tidak menampilkan atau mencatat isi cURL. Setelah session valid, layar
dibersihkan dan diganti panel ringkas. Scrollback terminal sendiri tetap bisa
menampilkan teks yang dipaste; aplikasi tidak bisa mengosongkan scrollback
shell. Gunakan terminal yang bersih jika ini penting.

## Alur aplikasi

1. Meminta atau membaca link toko Shopee.
2. Menelusuri `session.json`. Jika ada, aplikasi mengujinya ke endpoint daftar
   produk untuk toko tersebut.
3. Jika valid: memakai session dan tidak meminta cURL lagi.
4. Jika tidak ada atau tidak valid: meminta cURL baru, memparsing sekali,
   menguji, lalu menyimpan ke `session.json` (mode 600). Jika sesi ditolak
   cookie, session lama dihapus. Jika gagal jaringan, session lama tidak
   langsung dihapus.
5. Jika link tidak valid: menghentikan proses tanpa menghapus session.
6. Menjalankan scraping dengan progress bar dan profil kecepatan terpilih.
   Item berhasil ditulis ke `products/{slug}.progress.jsonl` langsung; item
   gagal ke `products/{slug}.failed.jsonl`. File final hanya ditulis bila semua
   item ditemukan dan valid.
7. Jika ada item gagal: menampilkan kesalahan, progres berhasil tetap tersimpan.
   Jalankan ulang untuk melanjutkan.
8. Jika berhasil: menampilkan lokasi file final dan jumlah produk.

## Output

Struktur utama:

```text
session.json
products/{slug}.json
products/{slug}.progress.jsonl
products/{slug}.failed.jsonl
products/{slug}.test.json
```

`{slug}.json` berisi daftar produk. Setiap produk memuat `shopid`, `itemid`,
`nama`, `harga`, `deskripsi`, `gambar`, `stok`, `varian`, `link`, dan
`fetched_at`.

Catatan:

- `harga` dalam IDR.
- `stok` level produk adalah jumlah stok semua varian.
- `varian[].stok` adalah stok per model.
- `gambar` berisi URL absolut, bukan gambar ID.
- Jika satu model tanpa nama, aplikasi memakai `Standard`.
- Jika data varian tidak ada, dibuat satu varian `Standard` dari data list.

Mode `--max-items` menulis `{slug}.test.json` dan tidak menimpa final/progress/
failed.

## Opsi

```text
--curl-file PATH       baca cURL dari file
--link URL             skip prompt link toko
--session PATH         default ./session.json
--no-session           abaikan session.json dan minta cURL baru
--out-dir PATH         default ./products
--max-items N          uji N item; menulis {slug}.test.json
--workers N            override worker dari profil kecepatan
--speed CHOICE         low, normal, fast, max
--refresh              abaikan final/progress dan scrape ulang semua
```

`--speed` default `normal`. Jika dijalankan interaktif tanpa `--speed` dan tanpa
`--link`/`--curl-file`, aplikasi menanyakan kecepatan. Jika non-interaktif,
memakai `normal`.

Profil kecepatan:

| Profil | Worker | Jeda halaman | Jeda item |
|---|---:|---:|---:|
| low | 2 | 3-5 detik | 2-3 detik |
| normal | 4 | 2-3 detik | 1-2 detik |
| fast | 6 | 1-2 detik | 0.5-1 detik |
| max | 8 | 0.5-1 detik | 0.3-0.8 detik |

`--workers` mengatasi jumlah worker, tetapi jeda mengikuti profil kecepatan.
Worker di atas 4 memberi peringatan. Untuk `max`, uji 20-30 item tanpa
90309999/penolakan dulu; jika muncul penolakan, turunkan ke `normal` atau 4.

Contoh uji 5 produk:

```bash
python3 app.py --curl-file curl.txt --link https://shopee.co.id/cncstore_bandung --max-items 5
```

Contoh full:

```bash
python3 app.py --curl-file curl.txt --link https://shopee.co.id/cncstore_bandung
```

Jalankan ulang perintah full yang sama untuk melanjutkan item yang gagal. Jangan
scrape ulang semua kecuali memakai `--refresh`.

## Tampilan

- Layar awal menampilkan program, path session, kecepatan, dan output.
- Setelah session valid, layar dibersihkan dan muncul panel toko/kecepatan/output.
- Progress bar menunjukkan jumlah selesai/total, elapsed, dan ETA.
- Hasil akhir ditampilkan di panel.
- cURL tidak ditampilkan ulang dan tidak ditulis ke log.

Untuk cURL yang sangat panjang, tempelan tetap bisa muncul di scrollback terminal
saat dipaste. Aplikasi tidak menambahkan log berulang dan tidak menampilkan
isi cURL setelah submit.

## Struktur kode

```text
shopee_scraper/
  cli.py        argumen, alur utama, resolusi session
  config.py     konstanta, path default, profil kecepatan
  curl.py       parse cURL dan validasi link toko
  session.py    simpan/muat/hapus session, cek ke endpoint list
  catalog.py    halaman list dan paginasi
  products.py   parse detail produk, bangun record, validasi
  storage.py    JSON/JSONL atomik, progress, backup
  scraper.py    fetch item, resume, final
  ui.py         Rich/prompt_toolkit, panel, progress
  errors.py     exception khusus
app.py          entry point kompatibilitas
tests/          uji unit dan alur CLI
```

Penamaan file mengikuti tugas: `session.py` untuk sesi, `catalog.py` untuk daftar
produk, `products.py` untuk detail produk, `storage.py` untuk penyimpanan,
`scraper.py` untuk alur scrape/resume, dan `ui.py` untuk tampilan.

Data lama `kuki.json` dan `produk/` sudah diganti ke `session.json` dan
`products/`. Jika perlu path lain, gunakan `--session` dan `--out-dir`.
Opsi `--kuki`/`--no-kuki` tidak lagi dipakai.

## Resumability dan file

- `progress.jsonl`: satu baris per item berhasil; ditulis dan di-flush segera.
- `failed.jsonl`: satu baris per item gagal; bukan daftar yang di-skip.
- final `.json`: ditulis atomik (temp + fsync + rename) dan dibuat `.bak`
  sebelum menimpa.
- Jalankan ulang: item sukses di-skip, item gagal/tidak ada di-fetch ulang.
- `--refresh`: memindahkan final lama ke `{slug}.json.<timestamp>.old`,
  memutar progress/failed, lalu scrape ulang semua.
- File final tidak ditulis jika ada item gagal atau data tidak valid
  (deskripsi/gambar/varian kosong, stok varian tidak cocok).
- Final disinkronkan ke item aktif: item yang sudah tidak muncul di list tidak
  ikut final. Jumlah unik final harus sama dengan `total` API; kalau tidak
  konsisten, aplikasi menolak menulis final.
- Mode uji (`--max-items`) mengambil N item pertama, bukan final lama; tidak
  menulis final/progress/failed, hanya file `.test.json`.

## Uji otomatis

```bash
python3 -m unittest discover -s tests -v
```

Uji memakai fetcher palsu dan tidak memanggil Shopee; tidak butuh session.
Uji mencakup parse cURL, validasi link, validasi data, pembatasan `--max-items`,
pengecekan session lewat endpoint list, prioritas session yang valid, prompt
setelah session invalid, input cURL dua Enter, profil kecepatan, progress callback,
resume setelah kegagalan, isolasi mode uji, dan alur CLI test mode.

## Keamanan

- `session.json` berisi cookie/header sesi dan diberi permission 600.
- Jangan commit `session.json` ke git.
- Aplikasi menghapus `session.json` jika session terbukti tidak valid.
- Session hanya dipakai setelah dicek ke endpoint daftar produk untuk toko yang
  dipilih. Jika tidak valid, aplikasi meminta cURL baru.
- Jangan bagikan `session.json` atau cURL yang berisi cookie.
- Aplikasi tidak mencatat isi cURL. Error biasanya hanya menunjukkan masalah
  parsing/HTTP, bukan header atau cookie.

## Batasan

- Aplikasi tidak memecahkan captcha/anti-bot.
- Jika Shopee menolak session, minta ulang cURL dari browser.
- Session/header bisa kedaluwarsa; jalankan ulang dengan cURL baru.
- Untuk 1191 produk butuh waktu lebih lama; perkiraan tergantung jaringan,
  profil kecepatan, dan jumlah worker. Jangan menaikkan worker agresif.
- Harga/varian/stok bisa berubah; file adalah snapshot saat scraping.

## Potensi pengembangan

Rekomendasi berurutan berdasarkan nilai dan biaya:

| Prioritas | Usulan | Manfaat |
|---|---|---|
| Tinggi | Tambahkan GitHub Actions: test, compile, dan build package pada push/PR | Mencegah regresi dan masalah paket sebelum dipublikasikan |
| Tinggi | Tambahkan `meta.json` per hasil: `schema_version`, `total_api`, jumlah item, versi tool, timestamp, dan hash sumber tanpa rahasia | Memudahkan audit, pembandingan snapshot, dan sinkronisasi |
| Sedang | Ekspor tambahan sesuai kebutuhan: CSV, JSONL, XLSX, atau SQLite | SQLite/JSONL cocok untuk data besar dan proses lanjutan; CSV/XLSX cocok untuk spreadsheet |
| Sedang | Konfigurasi TOML/env, batch banyak toko, dan opsi urutan/filter (`latest`, `topsales`, `price`) | Mengurangi repeated manual setup dan mendeskripsikan katalog lebih tepat |
| Sedang | Simpan session di OS keyring/opsional enkripsi; tambahkan `--from-clipboard` dan dukungan Termux:API | Mengurangi risiko kebocoran `session.json` dan mempermudah input di Android |
| Sedang | Kontrol runtime: ubah kecepatan, pause/lanjut, dan detail progress saat scrape | Lebih fleksibel untuk jaringan buruk atau toko besar |
| Rendah | `ruff`, `mypy`, pre-commit, coverage, dan Dependabot | Meningkatkan konsistensi kode dan pembaruan dependensi |
| Rendah | Dokumentasi troubleshooting, FAQ, dan screenshot/GIF asli | Membantu pengguna baru, tapi jangan membuat demo palsu |

Yang belum saya sarankan sebagai prioritas: bypass captcha, proxy generik untuk
request berisi cookie, atau GUI/APK yang berat. Kebutuhan sekarang sudah cocok
dengan CLI/TUI. GUI/APK baru masuk kalau ada pengguna yang memang butuh interaksi
layar, bukan hanya proses berjalan di server.

## Lisensi

Kode pada repo dilisensikan MIT. Lihat [LICENSE](LICENSE).

Lisensi ini mencakup kode. Data produk hasil scrape dan merek Shopee/toko
masih tunduk pada ketentuan layanan dan kebijakan Shopee/tokob. Gunakan sesuai
aturan tersebut.