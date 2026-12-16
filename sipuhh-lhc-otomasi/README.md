# SIPUHH LHC — Otomasi Input CSV

Membaca CSV hasil timber cruising, memeriksanya, lalu (nanti) membantu memasukkannya
ke aplikasi Android SIPUHH LHC. Aturan dan konteks lengkap ada di [CLAUDE.md](CLAUDE.md).

## Status

| Langkah | Status |
| --- | --- |
| 1. Validator (`src/validasi.py`) | selesai |
| 2. Pemeriksaan, rekap, dan file bersih (`src/periksa.py`) | selesai |
| 3. Otomasi input di aplikasi Android (jalur C) | belum — butuh spesifikasi layar |

## Persiapan

Butuh Python 3.10+ dan tidak perlu pustaka tambahan.

```bash
cp config/referensi.contoh.json config/referensi.json   # opsional, untuk mengubah pengaturan
```

## Selalu periksa CSV sebelum otomasi

```bash
python -m src.periksa data/input/Tes_J34.csv
# opsional: --referensi config/referensi.json --sudah-masuk data/input/sudah_masuk.csv
```

Contoh keluaran:

```
Baris data: 50 | lolos: 46 | bermasalah: 4
ERROR: 4 | PERINGATAN: 0
  ✗ baris 8 [jenis_pohon] 'Sarangan Batu': Jenis tidak ada di daftar nama dagang resmi.
    Kemungkinan: 'Saninten' (Indah II; nama daerahnya 'sarangan').
Rekap:
  Petak J34                      50 pohon     248.11 m³
STATUS: BELUM SIAP — perbaiki ERROR dulu ✗
```

File yang dihasilkan di `data/output/`:

| File | Isi |
| --- | --- |
| `<nama>_laporan_validasi.csv` | Semua temuan (ERROR / PERINGATAN / INFO). Pemisah `;`, langsung bisa dibuka di Excel. |
| `<nama>_rekap.csv` | Jumlah pohon dan volume per petak, kelompok, dan jenis. Untuk dicocokkan dengan rekap LHC. |
| `<nama>_bersih.csv` | Data siap input. **Hanya dibuat bila tidak ada ERROR.** |

Kode keluar: `0` berarti siap input, `1` berarti ada ERROR, `2` berarti file gagal dibaca.
Modul otomasi nanti selalu menjalankan pemeriksaan ini sendiri di awal dan menolak
berjalan kalau masih ada ERROR.

## Yang diperiksa

- **Jenis kayu** harus berupa nama dagang resmi dari Lampiran SE (544 jenis, `config/daftar_jenis.json`).
  - Huruf besar-kecil tidak dipersoalkan.
  - Nama lapangan yang tidak resmi menjadi ERROR, disertai saran dari nama daerah atau
    nama yang mirip.
  - Kalau padanannya sudah kamu pastikan, catat di `padanan_jenis`:
    ```json
    "padanan_jenis": { "Sarangan Batu": "<nama dagang resmi>" }
    ```
- **Volume** dihitung ulang dengan `¼·π·(D/100)²·T·0,6` lalu dipotong ke 2 desimal.
  Rumus ini cocok dengan 50 dari 50 baris data contoh.
- **Nomor pohon** harus unik per petak. **QR code** harus unik, berisi huruf dan angka saja,
  tidak rusak oleh Excel (misalnya `1.9E+25`), dan belum pernah masuk SIPUHH (`--sudah-masuk`).
- **Petak dan header**: header harus memuat nomor petak. Nomor jalur harus bilangan bulat
  positif. Status pohon harus ada di daftar.
- **Diameter dan tinggi** harus angka positif dan berada dalam batas.
- **Koordinat** harus berpasangan dan berada di wilayah Indonesia. Pemeriksa juga mendeteksi
  lintang–bujur yang tertukar, serta titik yang berjarak lebih dari 2 km dari pusat sebaran
  pohon di petaknya.
- **Format CSV dari Excel Indonesia** dikenali: pemisah `;`, koma desimal, dan encoding cp1252.

## Memperbarui daftar jenis

Kalau ada surat edaran baru:

```bash
pip install openpyxl
python alat/ekstrak_jenis.py Lampiran_Daftar_Jenis_Kayu.xlsx > config/daftar_jenis.json
```

## Tes

```bash
python -m unittest -v
```

Data di `tests/data/` adalah salinan **anonim**: QR code dan koordinatnya diganti. Repo ini
publik, jadi data lapangan asli disimpan di `data/input/`, yang tidak masuk Git.
