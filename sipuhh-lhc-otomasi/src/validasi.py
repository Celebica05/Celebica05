"""Validator CSV hasil timber cruising untuk SIPUHH LHC.

Hanya membaca dan memeriksa — tidak pernah menyentuh SIPUHH.

Pemakaian:
    python -m src.validasi data/input/cruising.csv
    python -m src.validasi data/input/cruising.csv --referensi config/referensi.json \
        --sudah-masuk data/input/sudah_masuk.csv

Kode keluar: 0 = tidak ada ERROR, 1 = ada ERROR, 2 = file tidak bisa dibaca.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import io
import json
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ERROR = "ERROR"
PERINGATAN = "PERINGATAN"
INFO = "INFO"

KOLOM_WAJIB = ["no_petak", "no_pohon", "jenis", "diameter", "tbc"]
KOLOM_OPSIONAL = ["volume", "lintang", "bujur"]

REFERENSI_BAWAAN = {
    "daftar_petak": [],
    "panjang_no_petak": None,
    "daftar_jenis": [],
    "diameter_min_cm": None,
    "diameter_max_cm": 300,
    "tbc_max_m": 60,
    "angka_bentuk": 0.7,
    "toleransi_volume_persen": 5,
    "batas_lintang": [-11.5, 6.5],
    "batas_bujur": [94.5, 141.5],
}


@dataclass
class Temuan:
    baris: int | None  # nomor baris di file (header = 1); None untuk temuan tingkat file
    no_pohon: str
    kolom: str
    nilai: str
    tingkat: str
    pesan: str


@dataclass
class HasilValidasi:
    temuan: list[Temuan] = field(default_factory=list)
    baris_data: list[dict] = field(default_factory=list)  # nilai sudah dinormalisasi
    encoding: str = ""
    pemisah: str = ""

    def tambah(self, baris, no_pohon, kolom, nilai, tingkat, pesan):
        self.temuan.append(Temuan(baris, no_pohon, kolom, str(nilai), tingkat, pesan))

    @property
    def jumlah_error(self) -> int:
        return sum(t.tingkat == ERROR for t in self.temuan)

    @property
    def jumlah_peringatan(self) -> int:
        return sum(t.tingkat == PERINGATAN for t in self.temuan)

    def baris_bermasalah(self) -> set[int]:
        return {t.baris for t in self.temuan if t.tingkat == ERROR and t.baris}


# --------------------------------------------------------------------------- #
# Pembacaan file
# --------------------------------------------------------------------------- #

def baca_teks(path: Path) -> tuple[str, str]:
    """Baca file; coba UTF-8 dulu, lalu cp1252 (bawaan Excel Windows)."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace"), "cp1252"


def tebak_pemisah(teks: str) -> str:
    baris_awal = teks.splitlines()[0] if teks else ""
    kandidat = {p: baris_awal.count(p) for p in (";", ",", "\t")}
    return max(kandidat, key=kandidat.get) if any(kandidat.values()) else ","


def normalisasi_header(nama: str) -> str:
    return re.sub(r"\s+", "_", nama.strip().lower())


def parse_angka(teks: str) -> float | None:
    """'45,5' → 45.5 ; '1.234,5' → 1234.5 ; '45.5' → 45.5 ; teks lain → None."""
    s = (teks or "").strip().replace(" ", "")
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):  # 1.234,5
            s = s.replace(".", "").replace(",", ".")
        else:  # 1,234.5
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        nilai = float(s)
    except ValueError:
        return None
    return nilai if math.isfinite(nilai) else None


def rapikan_teks(teks: str) -> str:
    return re.sub(r"\s+", " ", (teks or "").strip())


def hitung_volume(diameter_cm: float, tbc_m: float, angka_bentuk: float) -> float:
    """V = 1/4 · π · D² · T · f  (D dalam meter)."""
    d = diameter_cm / 100
    return 0.25 * math.pi * d * d * tbc_m * angka_bentuk


def muat_referensi(path: Path | None) -> dict:
    ref = dict(REFERENSI_BAWAAN)
    if path:
        isi = json.loads(path.read_text(encoding="utf-8"))
        ref.update({k: v for k, v in isi.items() if not k.startswith("_")})
    return ref


def muat_sudah_masuk(path: Path | None) -> set[str]:
    """File berisi nomor pohon yang sudah ada di SIPUHH (kolom no_pohon, atau satu per baris)."""
    if not path:
        return set()
    teks, _ = baca_teks(path)
    pembaca = csv.reader(io.StringIO(teks), delimiter=tebak_pemisah(teks))
    baris = [r for r in pembaca if r]
    if not baris:
        return set()
    header = [normalisasi_header(h) for h in baris[0]]
    if "no_pohon" in header:
        i = header.index("no_pohon")
        return {rapikan_teks(r[i]) for r in baris[1:] if len(r) > i and r[i].strip()}
    return {rapikan_teks(r[0]) for r in baris if r[0].strip()}


# --------------------------------------------------------------------------- #
# Validasi
# --------------------------------------------------------------------------- #

def validasi_file(path: Path, referensi: dict | None = None,
                  sudah_masuk: set[str] | None = None) -> HasilValidasi:
    ref = dict(REFERENSI_BAWAAN, **(referensi or {}))
    sudah_masuk = sudah_masuk or set()
    hasil = HasilValidasi()

    teks, hasil.encoding = baca_teks(path)
    if hasil.encoding != "utf-8":
        hasil.tambah(None, "", "(file)", hasil.encoding, PERINGATAN,
                     "File bukan UTF-8; dibaca sebagai cp1252. Periksa huruf khusus pada hasil.")
    hasil.pemisah = tebak_pemisah(teks)

    pembaca = csv.reader(io.StringIO(teks), delimiter=hasil.pemisah)
    try:
        header_asli = next(pembaca)
    except StopIteration:
        hasil.tambah(None, "", "(file)", "", ERROR, "File kosong.")
        return hasil
    header = [normalisasi_header(h) for h in header_asli]

    hilang = [k for k in KOLOM_WAJIB if k not in header]
    for k in hilang:
        hasil.tambah(None, "", k, "", ERROR, f"Kolom wajib '{k}' tidak ada di header.")
    if hilang:
        return hasil

    _peringatan_referensi_kosong(hasil, ref)

    peta_jenis = {rapikan_teks(j).lower(): j for j in ref["daftar_jenis"]}
    petak_terdaftar = {str(p).strip() for p in ref["daftar_petak"]}
    pohon_terlihat: dict[str, int] = {}

    for no_baris, sel in enumerate(pembaca, start=2):
        if not any(c.strip() for c in sel):
            continue
        mentah = {h: (sel[i] if i < len(sel) else "") for i, h in enumerate(header)}
        if len(sel) > len(header):
            hasil.tambah(no_baris, mentah.get("no_pohon", ""), "(baris)", "", ERROR,
                         f"Baris punya {len(sel)} kolom, header {len(header)}. "
                         "Kemungkinan ada koma desimal di file berpemisah koma.")
            continue

        bersih = _validasi_baris(hasil, no_baris, mentah, ref, peta_jenis,
                                 petak_terdaftar, pohon_terlihat, sudah_masuk)
        bersih["_baris"] = no_baris
        hasil.baris_data.append(bersih)

    if not hasil.baris_data:
        hasil.tambah(None, "", "(file)", "", ERROR, "Tidak ada baris data.")
    return hasil


def _peringatan_referensi_kosong(hasil: HasilValidasi, ref: dict) -> None:
    if not ref["daftar_petak"]:
        hasil.tambah(None, "", "no_petak", "", INFO,
                     "Daftar petak belum diisi di referensi; keterdaftaran petak tidak dicek.")
    if not ref["daftar_jenis"]:
        hasil.tambah(None, "", "jenis", "", INFO,
                     "Daftar jenis belum diisi di referensi; kecocokan jenis tidak dicek.")


def _validasi_baris(hasil, n, mentah, ref, peta_jenis, petak_terdaftar,
                    pohon_terlihat, sudah_masuk) -> dict:
    no_pohon = rapikan_teks(mentah.get("no_pohon", ""))
    bersih: dict = {"no_pohon": no_pohon}

    def lapor(kolom, nilai, tingkat, pesan):
        hasil.tambah(n, no_pohon, kolom, nilai, tingkat, pesan)

    # --- no_petak -----------------------------------------------------------
    petak = rapikan_teks(mentah.get("no_petak", ""))
    if not petak:
        lapor("no_petak", "", ERROR, "Nomor petak kosong.")
    else:
        panjang = ref.get("panjang_no_petak")
        if panjang and petak.isdigit() and len(petak) < panjang:
            usul = petak.zfill(panjang)
            lapor("no_petak", petak, PERINGATAN,
                  f"Kemungkinan nol di depan hilang (Excel). Dianggap '{usul}'.")
            petak = usul
        if petak_terdaftar and petak not in petak_terdaftar:
            lapor("no_petak", petak, ERROR, "Petak tidak ada di daftar petak terdaftar.")
    bersih["no_petak"] = petak

    # --- no_pohon -----------------------------------------------------------
    if not no_pohon:
        lapor("no_pohon", "", ERROR, "Nomor pohon kosong.")
    else:
        if no_pohon in pohon_terlihat:
            lapor("no_pohon", no_pohon, ERROR,
                  f"Nomor pohon ganda; sudah ada di baris {pohon_terlihat[no_pohon]}.")
        else:
            pohon_terlihat[no_pohon] = n
        if no_pohon in sudah_masuk:
            lapor("no_pohon", no_pohon, ERROR, "Nomor pohon sudah pernah dimasukkan ke SIPUHH.")
        if re.fullmatch(r"\d+(\.\d+)?[eE][+-]?\d+", no_pohon) or no_pohon.endswith(".0"):
            lapor("no_pohon", no_pohon, ERROR,
                  "Nomor pohon terlihat dirusak Excel (notasi ilmiah / '.0'). "
                  "Format kolom sebagai Teks lalu ekspor ulang.")

    # --- jenis --------------------------------------------------------------
    jenis_mentah = mentah.get("jenis", "")
    jenis = rapikan_teks(jenis_mentah)
    if not jenis:
        lapor("jenis", "", ERROR, "Jenis kayu kosong.")
    elif peta_jenis:
        resmi = peta_jenis.get(jenis.lower())
        if resmi is None:
            mirip = difflib.get_close_matches(jenis.lower(), list(peta_jenis), n=1, cutoff=0.75)
            saran = f" Mungkin maksudnya '{peta_jenis[mirip[0]]}'?" if mirip else ""
            lapor("jenis", jenis_mentah, ERROR, f"Jenis tidak ada di daftar aplikasi.{saran}")
        else:
            if resmi != jenis_mentah:
                lapor("jenis", jenis_mentah, PERINGATAN,
                      f"Penulisan dirapikan menjadi '{resmi}' (spasi/huruf besar-kecil).")
            jenis = resmi
    bersih["jenis"] = jenis

    # --- diameter -----------------------------------------------------------
    diameter = _cek_angka(lapor, mentah, "diameter", wajib=True)
    if diameter is not None:
        dmin, dmax = ref.get("diameter_min_cm"), ref.get("diameter_max_cm")
        if diameter <= 0:
            lapor("diameter", mentah["diameter"], ERROR, "Diameter harus lebih dari 0.")
        elif dmin is not None and diameter < dmin:
            lapor("diameter", mentah["diameter"], ERROR, f"Diameter di bawah batas minimal {dmin} cm.")
        elif dmax is not None and diameter > dmax:
            lapor("diameter", mentah["diameter"], ERROR,
                  f"Diameter di atas {dmax} cm — periksa salah ketik (mm vs cm?).")
    bersih["diameter"] = diameter

    # --- tbc ----------------------------------------------------------------
    tbc = _cek_angka(lapor, mentah, "tbc", wajib=True)
    if tbc is not None:
        if tbc <= 0:
            lapor("tbc", mentah["tbc"], ERROR, "Tinggi bebas cabang harus lebih dari 0.")
        elif ref.get("tbc_max_m") and tbc > ref["tbc_max_m"]:
            lapor("tbc", mentah["tbc"], PERINGATAN,
                  f"Tinggi bebas cabang di atas {ref['tbc_max_m']} m — mohon dicek.")
    bersih["tbc"] = tbc

    # --- volume -------------------------------------------------------------
    volume = _cek_angka(lapor, mentah, "volume", wajib=False)
    volume_hitung = None
    if diameter and tbc and diameter > 0 and tbc > 0:
        volume_hitung = round(hitung_volume(diameter, tbc, ref["angka_bentuk"]), 2)
        if volume is not None and volume_hitung > 0:
            selisih = abs(volume - volume_hitung) / volume_hitung * 100
            if selisih > ref["toleransi_volume_persen"]:
                lapor("volume", mentah["volume"], PERINGATAN,
                      f"Volume berbeda {selisih:.1f}% dari hitungan ulang "
                      f"({volume_hitung} m³, angka bentuk {ref['angka_bentuk']}).")
    bersih["volume"] = volume
    bersih["volume_hitung"] = volume_hitung

    # --- koordinat ----------------------------------------------------------
    lintang = _cek_angka(lapor, mentah, "lintang", wajib=False)
    bujur = _cek_angka(lapor, mentah, "bujur", wajib=False)
    if (lintang is None) != (bujur is None) and ("lintang" in mentah or "bujur" in mentah):
        lapor("lintang/bujur", f"{mentah.get('lintang', '')} / {mentah.get('bujur', '')}",
              ERROR, "Lintang dan bujur harus diisi berpasangan.")
    elif lintang is not None and bujur is not None:
        lmin, lmax = ref["batas_lintang"]
        bmin, bmax = ref["batas_bujur"]
        if bmin <= lintang <= bmax and lmin <= bujur <= lmax:
            lapor("lintang/bujur", f"{lintang} / {bujur}", ERROR,
                  "Lintang dan bujur tampaknya tertukar.")
        else:
            if not lmin <= lintang <= lmax:
                lapor("lintang", lintang, ERROR, "Lintang di luar wilayah Indonesia.")
            if not bmin <= bujur <= bmax:
                lapor("bujur", bujur, ERROR, "Bujur di luar wilayah Indonesia.")
    bersih["lintang"], bersih["bujur"] = lintang, bujur
    return bersih


def _cek_angka(lapor, mentah, kolom, wajib):
    teks = mentah.get(kolom, "")
    if not teks.strip():
        if wajib:
            lapor(kolom, "", ERROR, f"Kolom {kolom} kosong.")
        return None
    nilai = parse_angka(teks)
    if nilai is None:
        lapor(kolom, teks, ERROR, f"'{teks}' bukan angka.")
    return nilai


# --------------------------------------------------------------------------- #
# Laporan
# --------------------------------------------------------------------------- #

def tulis_laporan(hasil: HasilValidasi, path: Path) -> None:
    """Tulis laporan berpemisah ';' + BOM agar langsung rapi di Excel Indonesia."""
    path.parent.mkdir(parents=True, exist_ok=True)
    urutan = {ERROR: 0, PERINGATAN: 1, INFO: 2}
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["baris", "no_pohon", "kolom", "nilai", "tingkat", "pesan"])
        for t in sorted(hasil.temuan, key=lambda t: (urutan[t.tingkat], t.baris or 0)):
            w.writerow([t.baris or "", t.no_pohon, t.kolom, t.nilai, t.tingkat, t.pesan])


def ringkasan(hasil: HasilValidasi) -> str:
    total = len(hasil.baris_data)
    rusak = len(hasil.baris_bermasalah())
    return (f"Encoding: {hasil.encoding} | pemisah: {hasil.pemisah!r}\n"
            f"Baris data: {total} | lolos: {total - rusak} | bermasalah: {rusak}\n"
            f"ERROR: {hasil.jumlah_error} | PERINGATAN: {hasil.jumlah_peringatan}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Validasi CSV timber cruising untuk SIPUHH LHC.")
    p.add_argument("csv", type=Path)
    p.add_argument("--referensi", type=Path, help="JSON daftar petak/jenis & batas.")
    p.add_argument("--sudah-masuk", type=Path, help="CSV nomor pohon yang sudah ada di SIPUHH.")
    p.add_argument("--laporan", type=Path, default=Path("data/output/laporan_validasi.csv"))
    a = p.parse_args(argv)

    try:
        hasil = validasi_file(a.csv, muat_referensi(a.referensi), muat_sudah_masuk(a.sudah_masuk))
    except (OSError, json.JSONDecodeError) as e:
        print(f"Gagal membaca file: {e}", file=sys.stderr)
        return 2
    tulis_laporan(hasil, a.laporan)
    print(ringkasan(hasil))
    print(f"Laporan: {a.laporan}")
    return 1 if hasil.jumlah_error else 0


if __name__ == "__main__":
    sys.exit(main())
