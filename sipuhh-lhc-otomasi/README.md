# SIPUHH LHC — Otomasi Input CSV

Membaca CSV hasil timber cruising, memeriksa isinya, lalu (nanti) membantu
memasukkannya ke SIPUHH LHC. Aturan dan konteks lengkap ada di [CLAUDE.md](CLAUDE.md).

## Status

| Langkah | Status |
| --- | --- |
| 1. Validator (`src/validasi.py`) + tes | selesai |
| 2. Transformasi (`src/transformasi.py`) | belum |
| 3. Otomasi input (jalur C, Android) | belum — butuh spesifikasi layar |

## Persiapan

Butuh Python 3.10+ dan tidak perlu pustaka tambahan.

```bash
cp config/referensi.contoh.json config/referensi.json   # lalu isi daftar petak & jenis
```

`config/referensi.json` tidak ikut masuk Git.

## Menjalankan validator

```bash
python -m src.validasi data/input/cruising.csv --referensi config/referensi.json
# opsional: --sudah-masuk data/input/sudah_masuk.csv  (nomor pohon yang sudah ada di SIPUHH)
```

Laporan ditulis ke `data/output/laporan_validasi.csv`, berpemisah `;`, dan bisa langsung
dibuka di Excel. Ada tiga tingkat temuan:

- **ERROR** — baris tidak boleh diinput sebelum diperbaiki.
- **PERINGATAN** — validator sudah merapikan nilainya atau curiga ada yang janggal, jadi mohon dicek.
- **INFO** — ada pengecekan yang dilewati karena referensinya belum diisi.

Kode keluar: `0` berarti tidak ada ERROR, `1` berarti ada ERROR, `2` berarti file gagal dibaca.

## Yang diperiksa

- Encoding (UTF-8 atau cp1252) dan pemisah kolom (`;`, `,`, tab) dideteksi otomatis.
- Desimal ditulis dengan koma (`45,5`) maupun titik.
- Kolom wajib: `no_petak`, `no_pohon`, `jenis`, `diameter`, `tbc`.
- Nomor petak harus terdaftar. Kalau `panjang_no_petak` diisi, nol di depan yang hilang dipulihkan.
- Nomor pohon tidak boleh kosong, tidak boleh ganda dalam file, tidak boleh sudah pernah masuk,
  dan tidak boleh rusak oleh Excel (misalnya `1.2E+05`).
- Jenis kayu harus cocok dengan daftar. Beda spasi atau huruf besar-kecil dirapikan, dan
  salah ketik diberi saran.
- Diameter dan TBC harus angka dan berada dalam batas.
- Volume dihitung ulang dengan `V = ¼·π·(D/100)²·TBC·f`, dengan f = angka bentuk
  (bawaan 0,7). Hasilnya dibandingkan dengan volume di CSV memakai toleransi 5%.
- Lintang dan bujur harus berpasangan, berada di wilayah Indonesia, dan tidak tertukar.

## Tes

```bash
python -m unittest -v
```

`tests/data/contoh_salah.csv` berisi kesalahan yang sengaja dibuat (uji bertahap #1).
