# CLAUDE.md — Otomasi Input CSV ke SIPUHH LHC

File ini adalah konteks tetap untuk Claude Code. Baca seluruhnya di awal setiap sesi
sebelum menulis atau mengubah kode.

## 1. Tujuan

Membuat aplikasi yang membaca file CSV hasil timber cruising, memeriksa isinya,
lalu memasukkannya ke **SIPUHH LHC (Laporan Hasil Cruising)** secara terbantu-otomatis.
Keputusan akhir (simpan/kirim) tetap di tangan pengguna.

LHC memuat: nomor pohon, jenis kayu, diameter, tinggi bebas cabang, dan taksiran
volume pohon per petak kerja tebangan. LHC adalah dokumen resmi penatausahaan hasil
hutan, jadi **ketelitian lebih penting daripada kecepatan**.

## 2. Platform & jalur

- Input dilakukan lewat **aplikasi Android SIPUHH LHC** (package: `com.lhc.kemenlhk`).
- Jalur yang dipilih: **C** — SIPUHH LHC tidak punya fitur unggah massal, versi web,
  maupun API untuk input data; semua input lewat aplikasi Android.
  Otomasi ini alat bantu pribadi untuk mempermudah input, bukan pengganti sistem resmi.
  - A = ada fitur unggah template → konverter CSV + validator (termudah)
  - B = form web satu per satu → validator + bot browser (Playwright)
  - C = hanya aplikasi Android → validator + otomasi Android (Appium) — rapuh
  - D = ada API resmi → validator + klien API

> Konfirmasi jalur ini sebelum membangun bagian yang menyentuh SIPUHH.

## 3. Aturan tetap (JANGAN dilanggar)

- **Mode uji (dry-run) adalah bawaan.** Jangan pernah menyimpan/mengirim data nyata
  tanpa pengguna mengetik konfirmasi eksplisit.
- Bot **tidak pernah** mengklik tombol simpan/kirim akhir tanpa konfirmasi pengguna.
- **Password, token, dan OTP tidak pernah** ditulis di kode, log, atau file ini.
  Pengguna login sendiri. File `.env` masuk `.gitignore`.
- Kalau muncul CAPTCHA atau OTP, bot **berhenti** dan menunggu pengguna. Jangan dilewati.
- Jangan membongkar APK untuk menembus login atau melewati pengecekan. Semua field
  cukup diamati langsung dari layar aplikasi saat dipakai.
- Setiap perubahan diuji dan di-`commit` ke Git sebelum lanjut ke bagian berikutnya.

## 4. Spesifikasi field aplikasi (hasil Fase 1a)

> Isi dari pengamatan langsung aplikasi Android, layar demi layar.
> Satu baris per field di aplikasi.

| Field di aplikasi | Wajib? | Tipe (angka/teks/tanggal/pilihan) | Isi dropdown / aturan |
| --- | --- | --- | --- |
| Nomor petak kerja | ya | pilihan | [ISI: daftar petak] |
| Nomor pohon / ID barcode | ya | teks | unik |
| Jenis kayu | ya | pilihan | [ISI: daftar jenis persis] |
| Diameter (cm) | ya | angka | [ISI: batas] |
| Tinggi bebas cabang (m) | ya | angka | > 0 |
| Taksiran volume (m³) | ? | angka | [ISI: terisi otomatis atau manual?] |
| Lintang / Bujur | ? | angka | desimal, di dalam petak |

Catatan urutan antarfield: [ISI, mis. petak dipilih dulu → nomor pohon muncul].
Versi aplikasi yang dipelajari: [ISI].

## 5. Pemetaan kolom CSV → field aplikasi (kontrak data input)

> Setiap field aplikasi di atas harus punya satu kolom asal di CSV.

| Kolom CSV | Field aplikasi | Aturan validasi |
| --- | --- | --- |
| no_petak | Nomor petak kerja | wajib; petak terdaftar |
| no_pohon | Nomor pohon / barcode | wajib; unik dalam file & vs data yang sudah masuk |
| jenis | Jenis kayu | wajib; cocok persis dengan daftar aplikasi |
| diameter | Diameter (cm) | angka; dalam batas |
| tbc | Tinggi bebas cabang (m) | angka > 0 |
| volume | Taksiran volume (m³) | dihitung ulang dari diameter & tinggi, lalu dibandingkan |
| lintang, bujur | Posisi pohon | desimal; di dalam petak |

### Jebakan CSV dari Excel Indonesia (tangani di validator)

- Pemisah kolom sering `;` bukan `,`.
- Desimal pakai koma (`45,5`) padahal sistem bisa minta titik (`45.5`).
- Encoding bukan UTF-8 → huruf rusak.
- Spasi berlebih / beda huruf besar-kecil pada nama jenis kayu.
- Nol di depan nomor hilang karena Excel menganggapnya angka.

## 6. Struktur proyek

```
sipuhh-lhc-otomasi/
  CLAUDE.md            # file ini
  data/input/          # CSV mentah
  data/output/         # file bersih + laporan validasi
  src/validasi.py
  src/transformasi.py
  src/input_sipuhh.py  # hanya jalur B/C
  logs/
  tests/
  docs/                # screenshot form SIPUHH sebagai acuan
  .gitignore           # abaikan data/, logs/, .env
```

## 7. Urutan kerja

1. Validator (`src/validasi.py`) + tes → tulis laporan ke `data/output/laporan_validasi.csv`.
2. Transformasi (`src/transformasi.py`) → file bersih / template unggah. Jalur A selesai di sini.
3. (Jalur B/C) Otomasi input: browser/aplikasi terlihat, pengguna login sendiri,
   isi SATU baris, lalu berhenti dan tunggu konfirmasi.
4. Tambah: lanjut-dari-baris-terakhir, jeda antarbaris, screenshot otomatis saat gagal.

## 8. Uji bertahap

1. Validator pada file berisi kesalahan sengaja → semua tertangkap.
2. Dry-run 1 baris tanpa simpan → cocokkan tiap field dengan CSV.
3. 5 baris disimpan → cek langsung di SIPUHH.
4. Satu petak penuh → bandingkan jumlah pohon & total volume dengan rekap LHC.
5. Uji gangguan (internet putus / sesi habis) → berhenti rapi, lanjut tanpa data ganda.

## 9. Definition of done per bagian

- Ada tes yang lolos.
- Tidak ada kredensial di kode/log.
- Perubahan sudah di-`commit`.
- Perilaku cocok dengan aturan di bagian 3.

## 10. Sumber

- Aplikasi: https://play.google.com/store/apps/details?id=com.lhc.kemenlhk
- Permen LHK P.43/2015 (PUHH hutan alam)
- Permen LHK P.42/2015 (PUHH hutan tanaman)
- Helpdesk SIPUHH: helpdesksipuhh@dephut.net
- Dokumentasi Claude Code: https://docs.claude.com/en/docs/claude-code/overview
