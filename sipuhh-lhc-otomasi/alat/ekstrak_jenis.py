"""Ubah lampiran daftar jenis kayu (xlsx, surat edaran kementerian) menjadi JSON acuan.

Pemakaian (butuh: pip install openpyxl):
    python alat/ekstrak_jenis.py Lampiran_Daftar_Jenis_Kayu.xlsx > config/daftar_jenis.json

Setiap sheet = satu kelompok jenis. Baris dengan "Nama Dagang" memulai jenis baru;
baris di bawahnya (Nama Dagang kosong) menambah nama botani / nama daerah ke jenis itu.
"""

import json
import re
import sys

import openpyxl

KELOMPOK = {
    "Indah Satu (I)": "Indah I",
    "Indah Dua (II)": "Indah II",
    "Komersial Satu (I)": "Komersial I",
    "Komersial Dua (II)": "Komersial II",
}


def rapi(teks) -> str:
    return re.sub(r"\s+", " ", str(teks)).strip()


def ekstrak(path: str) -> list[dict]:
    wb = openpyxl.load_workbook(path, read_only=True)
    hasil = []
    for ws in wb.worksheets:
        if ws.title not in KELOMPOK:
            raise SystemExit(f"Sheet tidak dikenal: {ws.title!r}")
        jenis = None
        for baris in list(ws.iter_rows(values_only=True))[1:]:
            baris = list(baris) + [None] * 8
            if baris[1]:
                jenis = {"nama_dagang": rapi(baris[1]), "kelompok": KELOMPOK[ws.title],
                         "nama_botani": [], "nama_daerah": []}
                hasil.append(jenis)
            if jenis is None:
                continue
            if baris[2]:
                jenis["nama_botani"].append(rapi(baris[2]))
            if baris[5]:
                for nama in re.split(r"[;,]", str(baris[5])):
                    nama = rapi(nama)
                    if nama and nama.lower() not in (n.lower() for n in jenis["nama_daerah"]):
                        jenis["nama_daerah"].append(nama)
    return hasil


if __name__ == "__main__":
    print(json.dumps(ekstrak(sys.argv[1]), ensure_ascii=False, indent=1))
