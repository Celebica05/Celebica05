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
- **CSV selalu diperiksa dulu sebelum setiap otomasi.** Modul input wajib memanggil
  `src.periksa.pastikan_siap()` di awal dan berhenti bila masih ada ERROR. Tidak ada
  opsi untuk melewati pemeriksaan ini.
- Data lapangan asli (QR code, koordinat) **tidak** masuk Git — repo ini publik.
  Tes memakai salinan anonim di `tests/data/`.
- Setiap perubahan diuji dan di-`commit` ke Git sebelum lanjut ke bagian berikutnya.

## 4. Spesifikasi field aplikasi (hasil Fase 1a)

> Isi dari pengamatan langsung aplikasi Android, layar demi layar.
> Satu baris per field di aplikasi.

| Field di aplikasi | Wajib? | Tipe (angka/teks/tanggal/pilihan) | Isi dropdown / aturan |
| --- | --- | --- | --- |
| Nomor petak kerja | ya | pilihan | [ISI: daftar petak] (contoh: `J34`) |
| Nomor jalur | ? | angka | [ISI] |
| Nomor pohon | ya | teks | unik per petak |
| Status pohon | ? | pilihan | [ISI: daftar status] (contoh: `POHON TEBANG`) |
| QR code pohon | ya | teks | unik; 27 karakter huruf/angka (contoh data) |
| Jenis kayu | ya | pilihan | nama dagang sesuai lampiran SE (544 jenis, `config/daftar_jenis.json`) — [ISI: ejaan persis di dropdown?] |
| Diameter (cm) | ya | angka | [ISI: batas] |
| Tinggi (m) | ya | angka | > 0 |
| Taksiran volume (m³) | ? | angka | [ISI: terisi otomatis atau manual?] |
| Lintang / Bujur | ? | angka | desimal, di dalam petak |

Catatan urutan antarfield: [ISI, mis. petak dipilih dulu → nomor pohon muncul].
Versi aplikasi yang dipelajari: [ISI].

## 5. Pemetaan kolom CSV → field aplikasi (kontrak data input)

> Setiap field aplikasi di atas harus punya satu kolom asal di CSV.

Format acuan = ekspor data cruising (contoh: `Tes_J34.csv`), pemisah koma, desimal titik:
`id,header,nomor_petak,nomor_jalur,nomor_pohon,status_pohon,qrcode_pohon,jenis_pohon,diameter_pohon,tinggi_pohon,volume_pohon,latitude_pohon,longitude_pohon`

| Kolom CSV | Field aplikasi | Aturan validasi |
| --- | --- | --- |
| header | — | memuat nomor petak (mis. `2026BLOKJ34`) |
| nomor_petak | Nomor petak kerja | wajib; petak terdaftar |
| nomor_jalur | Nomor jalur | bilangan bulat positif |
| nomor_pohon | Nomor pohon | wajib; unik per petak |
| status_pohon | Status pohon | wajib bila kolom ada; ada di `daftar_status` |
| qrcode_pohon | QR code pohon | wajib bila kolom ada; unik; huruf/angka; tidak rusak Excel; belum pernah masuk |
| jenis_pohon | Jenis kayu | wajib; nama dagang resmi (huruf besar-kecil bebas); nama lapangan lewat `padanan_jenis` |
| diameter_pohon | Diameter (cm) | angka > 0; dalam batas |
| tinggi_pohon | Tinggi (m) | angka > 0 |
| volume_pohon | Taksiran volume (m³) | sama dengan hitungan ulang (lihat rumus) |
| latitude_pohon, longitude_pohon | Posisi pohon | berpasangan; wilayah Indonesia; tidak tertukar; ≤ 2 km dari pusat sebaran petak |

Nama kolom lama (`no_petak`, `jenis`, `tbc`, `lintang`, …) tetap diterima.

**Rumus volume** (cocok 50/50 baris data contoh): `V = ¼ · π · (D/100)² · T · 0,6`,
dipotong (bukan dibulatkan) ke 2 desimal. Diatur di `angka_bentuk` & `pembulatan_volume`.

**Jenis kayu**: acuan = Lampiran SE daftar jenis kayu (Indah I 6, Indah II 136,
Komersial I 73, Komersial II 329 = 544 nama dagang). Dibuat ulang dengan
`python alat/ekstrak_jenis.py <lampiran.xlsx> > config/daftar_jenis.json`.
Nama yang tidak resmi → ERROR + saran dari nama daerah/kemiripan; padanan yang sudah
dikonfirmasi pengguna dicatat di `padanan_jenis` (config/referensi.json).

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
  config/daftar_jenis.json      # acuan 544 jenis (lampiran SE)
  config/referensi.contoh.json  # salin → referensi.json (tidak masuk Git)
  alat/ekstrak_jenis.py         # xlsx lampiran → daftar_jenis.json
  src/validasi.py
  src/periksa.py       # pemeriksaan wajib: laporan + rekap + file bersih
  src/input_sipuhh.py  # otomasi Android (belum)
  logs/
  tests/
  docs/                # screenshot form SIPUHH sebagai acuan
  .gitignore           # abaikan data/, logs/, .env
```

## 7. Urutan kerja

1. ✅ Validator (`src/validasi.py`) + tes.
2. ✅ Pemeriksaan & file bersih (`src/periksa.py`) → `data/output/<nama>_laporan_validasi.csv`,
   `<nama>_rekap.csv`, `<nama>_bersih.csv` (file bersih hanya dibuat bila tanpa ERROR).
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
