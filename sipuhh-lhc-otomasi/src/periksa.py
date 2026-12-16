"""Pemeriksaan wajib CSV sebelum setiap otomasi input ke SIPUHH LHC.

    python -m src.periksa data/input/Tes_J34.csv
    python -m src.periksa data/input/Tes_J34.csv --referensi config/referensi.json \
        --sudah-masuk data/input/sudah_masuk.csv

Menghasilkan di data/output/:
  <nama>_laporan_validasi.csv  semua temuan (ERROR / PERINGATAN / INFO)
  <nama>_rekap.csv             jumlah pohon & volume per petak, kelompok, jenis
  <nama>_bersih.csv            data siap input (hanya dibuat bila tidak ada ERROR)

Kode keluar: 0 = siap input, 1 = ada ERROR, 2 = file tidak bisa dibaca.
Modul otomasi (src/input_sipuhh.py) WAJIB memanggil pastikan_siap() sebelum bekerja.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

from src.validasi import (AKAR, ERROR, HasilValidasi, muat_referensi, muat_sudah_masuk,
                          tulis_laporan, validasi_file)

KOLOM_BERSIH = [
    ("baris_asal", "_baris"), ("header", "header"), ("nomor_petak", "no_petak"),
    ("nomor_jalur", "jalur"), ("nomor_pohon", "no_pohon"), ("status_pohon", "status"),
    ("qrcode_pohon", "qrcode"), ("jenis_pohon", "jenis"), ("kelompok_jenis", "kelompok"),
    ("diameter_pohon", "diameter"), ("tinggi_pohon", "tbc"), ("volume_pohon", "volume_final"),
    ("latitude_pohon", "lintang"), ("longitude_pohon", "bujur"),
]


class BelumSiapInput(Exception):
    """CSV masih mengandung ERROR; otomasi tidak boleh dijalankan."""


def angka(n) -> str:
    if n is None:
        return ""
    return str(int(n)) if float(n).is_integer() else repr(round(n, 9))


def buat_rekap(hasil: HasilValidasi) -> list[dict]:
    """Baris rekap: tingkat petak (TOTAL), per kelompok, lalu per jenis."""
    grup = defaultdict(lambda: {"pohon": 0, "volume": 0.0})
    for d in hasil.baris_data:
        v = d["volume"] if d["volume"] is not None else (d["volume_hitung"] or 0.0)
        for kunci in ((d["no_petak"], "TOTAL", ""),
                      (d["no_petak"], "KELOMPOK", d["kelompok"] or "(tanpa kelompok)"),
                      (d["no_petak"], "JENIS", d["jenis"])):
            grup[kunci]["pohon"] += 1
            grup[kunci]["volume"] += v
    urutan = {"TOTAL": 0, "KELOMPOK": 1, "JENIS": 2}
    return [{"nomor_petak": p, "tingkat": t, "nama": nm, "jumlah_pohon": g["pohon"],
             "total_volume_m3": round(g["volume"], 2)}
            for (p, t, nm), g in sorted(grup.items(), key=lambda x: (x[0][0], urutan[x[0][1]], x[0][2]))]


def tulis_rekap(rekap: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["nomor_petak", "tingkat", "nama", "jumlah_pohon", "total_volume_m3"])
        for r in rekap:
            w.writerow([r["nomor_petak"], r["tingkat"], r["nama"], r["jumlah_pohon"],
                        str(r["total_volume_m3"]).replace(".", ",")])


def tulis_bersih(hasil: HasilValidasi, path: Path) -> None:
    """File mesin (UTF-8, pemisah koma, desimal titik) untuk modul otomasi."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([k for k, _ in KOLOM_BERSIH])
        for d in hasil.baris_data:
            d = dict(d, volume_final=d["volume"] if d["volume"] is not None else d["volume_hitung"])
            w.writerow([angka(d[s]) if isinstance(d[s], float) else d[s] for _, s in KOLOM_BERSIH])


def periksa(csv_path: Path, referensi_path: Path | None = None,
            sudah_masuk_path: Path | None = None, folder_output: Path | None = None) -> tuple[HasilValidasi, dict]:
    folder_output = folder_output or AKAR / "data" / "output"
    hasil = validasi_file(csv_path, muat_referensi(referensi_path), muat_sudah_masuk(sudah_masuk_path))
    stem = csv_path.stem
    berkas = {"laporan": folder_output / f"{stem}_laporan_validasi.csv",
              "rekap": folder_output / f"{stem}_rekap.csv",
              "bersih": folder_output / f"{stem}_bersih.csv"}
    tulis_laporan(hasil, berkas["laporan"])
    tulis_rekap(buat_rekap(hasil), berkas["rekap"])
    if hasil.jumlah_error == 0 and hasil.baris_data:
        tulis_bersih(hasil, berkas["bersih"])
    else:
        berkas["bersih"].unlink(missing_ok=True)  # jangan tinggalkan file bersih lama
        berkas["bersih"] = None
    return hasil, berkas


def pastikan_siap(csv_path: Path, **kw) -> tuple[HasilValidasi, dict]:
    """Gerbang wajib sebelum otomasi: berhenti (raise) bila masih ada ERROR."""
    hasil, berkas = periksa(csv_path, **kw)
    if hasil.jumlah_error or not hasil.baris_data:
        raise BelumSiapInput(
            f"{hasil.jumlah_error} ERROR di {csv_path.name}. Perbaiki dulu; lihat {berkas['laporan']}")
    return hasil, berkas


def cetak_ringkasan(hasil: HasilValidasi, berkas: dict) -> None:
    total = len(hasil.baris_data)
    rusak = len(hasil.baris_bermasalah())
    print(f"Encoding: {hasil.encoding} | pemisah: {hasil.pemisah!r}")
    print(f"Baris data: {total} | lolos: {total - rusak} | bermasalah: {rusak}")
    print(f"ERROR: {hasil.jumlah_error} | PERINGATAN: {hasil.jumlah_peringatan}")
    for t in [t for t in hasil.temuan if t.tingkat == ERROR][:10]:
        lokasi = f"baris {t.baris}" if t.baris else "file"
        print(f"  ✗ {lokasi} [{t.kolom}] {t.nilai!r}: {t.pesan}")
    if hasil.jumlah_error > 10:
        print(f"  … dan {hasil.jumlah_error - 10} ERROR lain (lihat laporan).")
    print("\nRekap:")
    for r in buat_rekap(hasil):
        if r["tingkat"] != "JENIS":
            label = f"Petak {r['nomor_petak']}" if r["tingkat"] == "TOTAL" else f"  {r['nama']}"
            print(f"  {label:<28}{r['jumlah_pohon']:>5} pohon {r['total_volume_m3']:>10.2f} m³")
    print()
    for nama, p in berkas.items():
        if p:
            print(f"{nama.capitalize():<8}: {p}")
    print("\nSTATUS: " + ("SIAP INPUT ✓" if hasil.jumlah_error == 0 and total
                          else "BELUM SIAP — perbaiki ERROR dulu ✗"))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Periksa CSV timber cruising sebelum input SIPUHH LHC.")
    p.add_argument("csv", type=Path)
    p.add_argument("--referensi", type=Path, help="JSON pengaturan (lihat config/referensi.contoh.json).")
    p.add_argument("--sudah-masuk", type=Path, help="CSV nomor/QR pohon yang sudah ada di SIPUHH.")
    p.add_argument("--output", type=Path, help="Folder hasil (bawaan: data/output).")
    a = p.parse_args(argv)
    try:
        hasil, berkas = periksa(a.csv, a.referensi, a.sudah_masuk, a.output)
    except (OSError, json.JSONDecodeError) as e:
        print(f"Gagal membaca file: {e}", file=sys.stderr)
        return 2
    cetak_ringkasan(hasil, berkas)
    return 0 if hasil.jumlah_error == 0 and hasil.baris_data else 1


if __name__ == "__main__":
    sys.exit(main())
