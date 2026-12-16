"""Validator CSV hasil timber cruising untuk SIPUHH LHC.

Hanya membaca dan memeriksa — tidak pernah menyentuh SIPUHH.
Biasanya dipanggil lewat `python -m src.periksa` (pemeriksaan wajib sebelum otomasi).
"""

from __future__ import annotations

import csv
import difflib
import io
import json
import math
import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path

ERROR = "ERROR"
PERINGATAN = "PERINGATAN"
INFO = "INFO"

AKAR = Path(__file__).resolve().parent.parent
FILE_JENIS_BAWAAN = AKAR / "config" / "daftar_jenis.json"

# Nama kolom internal → nama yang diterima di header CSV (huruf kecil, spasi → _)
ALIAS_KOLOM = {
    "id": ["id"],
    "header": ["header"],
    "no_petak": ["nomor_petak", "no_petak", "petak"],
    "jalur": ["nomor_jalur", "no_jalur", "jalur"],
    "no_pohon": ["nomor_pohon", "no_pohon"],
    "status": ["status_pohon", "status"],
    "qrcode": ["qrcode_pohon", "qrcode", "barcode", "id_barcode"],
    "jenis": ["jenis_pohon", "jenis", "jenis_kayu"],
    "diameter": ["diameter_pohon", "diameter"],
    "tbc": ["tinggi_pohon", "tbc", "tinggi"],
    "volume": ["volume_pohon", "volume"],
    "lintang": ["latitude_pohon", "latitude", "lintang", "lat"],
    "bujur": ["longitude_pohon", "longitude", "bujur", "lon", "lng"],
}
KOLOM_WAJIB = ["no_petak", "no_pohon", "jenis", "diameter", "tbc"]

REFERENSI_BAWAAN = {
    "file_daftar_jenis": str(FILE_JENIS_BAWAAN),
    "daftar_jenis": None,          # daftar nama (opsional) — menimpa file_daftar_jenis
    "padanan_jenis": {},           # nama lapangan → nama dagang resmi, mis. {"Sarangan Batu": "..."}
    "daftar_petak": [],
    "panjang_no_petak": None,
    "daftar_status": [],
    "diameter_min_cm": None,
    "diameter_max_cm": 300,
    "tbc_max_m": 60,
    "angka_bentuk": 0.6,
    "pembulatan_volume": "bawah",  # "bawah" (dipotong) atau "biasa"
    "toleransi_volume_m3": 0.0,
    "batas_lintang": [-11.5, 6.5],
    "batas_bujur": [94.5, 141.5],
    "maks_jarak_dari_tengah_m": 2000,
}


@dataclass
class Temuan:
    baris: int | None  # nomor baris di file (header = 1); None = temuan tingkat file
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
# Daftar jenis kayu
# --------------------------------------------------------------------------- #

class DaftarJenis:
    """Acuan nama dagang resmi + kelompok + nama daerah (untuk saran)."""

    def __init__(self, entri: list[dict]):
        self.resmi: dict[str, dict] = {}
        self.daerah: dict[str, list[dict]] = {}
        for e in entri:
            self.resmi[_kunci(e["nama_dagang"])] = e
            for nama in e.get("nama_daerah", []):
                self.daerah.setdefault(_kunci(nama), []).append(e)

    @classmethod
    def dari_referensi(cls, ref: dict) -> "DaftarJenis | None":
        if ref.get("daftar_jenis"):
            return cls([{"nama_dagang": n, "kelompok": ""} for n in ref["daftar_jenis"]])
        path = ref.get("file_daftar_jenis")
        if path and Path(path).exists():
            return cls(json.loads(Path(path).read_text(encoding="utf-8")))
        return None

    def cari(self, nama: str) -> dict | None:
        return self.resmi.get(_kunci(nama))

    def saran(self, nama: str) -> str:
        k = _kunci(nama)
        usul = []
        # nama daerah persis, atau diawali nama daerah ("Sarangan Batu" → "sarangan")
        kata = k.split()
        for i in range(len(kata), 0, -1):
            for e in self.daerah.get(" ".join(kata[:i]), []):
                usul.append(f"'{e['nama_dagang']}' ({e['kelompok']}; nama daerahnya "
                            f"'{' '.join(kata[:i])}')")
            if usul:
                break
        for m in difflib.get_close_matches(k, list(self.resmi), n=2, cutoff=0.75):
            e = self.resmi[m]
            teks = f"'{e['nama_dagang']}' ({e['kelompok']})"
            if not any(teks.split(" (")[0] in u for u in usul):
                usul.append(teks)
        return (" Kemungkinan: " + "; ".join(usul[:4]) + ".") if usul else ""


def _kunci(teks: str) -> str:
    return re.sub(r"\s+", " ", (teks or "").strip()).lower()


# --------------------------------------------------------------------------- #
# Pembacaan file & angka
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


def petakan_header(header: list[str]) -> dict[int, str]:
    """Indeks kolom CSV → nama kolom internal."""
    balik = {alias: internal for internal, daftar in ALIAS_KOLOM.items() for alias in daftar}
    return {i: balik[h] for i, h in enumerate(header) if h in balik}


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


def hitung_volume(diameter_cm: float, tbc_m: float, angka_bentuk: float = 0.6,
                  pembulatan: str = "bawah") -> float:
    """V = ¼ · π · D² · T · f  (D dalam meter), dibulatkan ke 2 desimal."""
    d = diameter_cm / 100
    v = 0.25 * math.pi * d * d * tbc_m * angka_bentuk
    if pembulatan == "bawah":
        return math.floor(v * 100 + 1e-9) / 100
    return round(v, 2)


def jarak_m(lat1, lon1, lat2, lon2) -> float:
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def muat_referensi(path: Path | None) -> dict:
    ref = dict(REFERENSI_BAWAAN)
    if path:
        isi = json.loads(path.read_text(encoding="utf-8"))
        ref.update({k: v for k, v in isi.items() if not k.startswith("_")})
        if ref.get("file_daftar_jenis") and not Path(ref["file_daftar_jenis"]).is_absolute():
            ref["file_daftar_jenis"] = str(AKAR / ref["file_daftar_jenis"])
    return ref


def muat_sudah_masuk(path: Path | None) -> set[str]:
    """Nomor/QR pohon yang sudah ada di SIPUHH: kolom qrcode_pohon / nomor_pohon, atau satu per baris."""
    if not path:
        return set()
    teks, _ = baca_teks(path)
    baris = [r for r in csv.reader(io.StringIO(teks), delimiter=tebak_pemisah(teks)) if r]
    if not baris:
        return set()
    peta = petakan_header([normalisasi_header(h) for h in baris[0]])
    for kolom in ("qrcode", "no_pohon"):
        idx = [i for i, k in peta.items() if k == kolom]
        if idx:
            i = idx[0]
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
        header = [normalisasi_header(h) for h in next(pembaca)]
    except StopIteration:
        hasil.tambah(None, "", "(file)", "", ERROR, "File kosong.")
        return hasil
    peta = petakan_header(header)

    hilang = [k for k in KOLOM_WAJIB if k not in peta.values()]
    for k in hilang:
        hasil.tambah(None, "", ALIAS_KOLOM[k][0], "", ERROR,
                     f"Kolom wajib '{ALIAS_KOLOM[k][0]}' tidak ada di header.")
    if hilang:
        return hasil

    jenis_acuan = DaftarJenis.dari_referensi(ref)
    _info_referensi(hasil, ref, jenis_acuan)
    konteks = {
        "jenis": jenis_acuan,
        "petak": {str(p).strip() for p in ref["daftar_petak"]},
        "status": {s.strip().upper() for s in ref["daftar_status"]},
        "pohon": {},   # (petak, no_pohon) → baris
        "qr": {},      # qrcode → baris
        "padanan": {_kunci(k): v for k, v in (ref.get("padanan_jenis") or {}).items()},
        "dipadankan": {},  # (asal, tujuan) → jumlah baris
    }

    for no_baris, sel in enumerate(pembaca, start=2):
        if not any(c.strip() for c in sel):
            continue
        mentah = {k: "" for k in ALIAS_KOLOM}
        mentah.update({peta[i]: sel[i] for i in peta if i < len(sel)})
        mentah["_ada"] = set(peta.values())
        if len(sel) > len(header):
            hasil.tambah(no_baris, mentah["no_pohon"], "(baris)", "", ERROR,
                         f"Baris punya {len(sel)} kolom, header {len(header)}. "
                         "Kemungkinan ada koma desimal di file berpemisah koma.")
            continue
        bersih = _validasi_baris(hasil, no_baris, mentah, ref, konteks, sudah_masuk)
        bersih["_baris"] = no_baris
        hasil.baris_data.append(bersih)

    for (asal, tujuan), jml in konteks["dipadankan"].items():
        hasil.tambah(None, "", "jenis_pohon", asal, INFO,
                     f"'{asal}' diubah menjadi '{tujuan}' sesuai padanan_jenis ({jml} baris).")
    if not hasil.baris_data:
        hasil.tambah(None, "", "(file)", "", ERROR, "Tidak ada baris data.")
    else:
        _cek_antarbaris(hasil, ref)
    return hasil


def _info_referensi(hasil, ref, jenis_acuan):
    if not ref["daftar_petak"]:
        hasil.tambah(None, "", "nomor_petak", "", INFO,
                     "Daftar petak belum diisi di referensi; keterdaftaran petak tidak dicek.")
    if jenis_acuan is None:
        hasil.tambah(None, "", "jenis_pohon", "", INFO,
                     "Daftar jenis tidak ditemukan; kecocokan jenis tidak dicek.")


def _validasi_baris(hasil, n, mentah, ref, ktx, sudah_masuk) -> dict:
    no_pohon = rapikan_teks(mentah["no_pohon"])
    ada = mentah["_ada"]
    bersih: dict = {"id": rapikan_teks(mentah["id"]), "header": rapikan_teks(mentah["header"]),
                    "no_pohon": no_pohon}

    def lapor(kolom, nilai, tingkat, pesan):
        hasil.tambah(n, no_pohon, kolom, nilai, tingkat, pesan)

    # --- petak --------------------------------------------------------------
    petak = rapikan_teks(mentah["no_petak"])
    if not petak:
        lapor("nomor_petak", "", ERROR, "Nomor petak kosong.")
    else:
        panjang = ref.get("panjang_no_petak")
        if panjang and petak.isdigit() and len(petak) < panjang:
            usul = petak.zfill(panjang)
            lapor("nomor_petak", petak, PERINGATAN,
                  f"Kemungkinan nol di depan hilang (Excel). Dianggap '{usul}'.")
            petak = usul
        if ktx["petak"] and petak not in ktx["petak"]:
            lapor("nomor_petak", petak, ERROR, "Petak tidak ada di daftar petak terdaftar.")
        if bersih["header"] and petak.lower() not in bersih["header"].lower():
            lapor("header", bersih["header"], PERINGATAN,
                  f"Header tidak memuat nomor petak '{petak}'.")
    bersih["no_petak"] = petak

    # --- jalur --------------------------------------------------------------
    jalur = rapikan_teks(mentah["jalur"])
    if "jalur" in ada:
        if not jalur:
            lapor("nomor_jalur", "", ERROR, "Nomor jalur kosong.")
        elif not jalur.isdigit() or int(jalur) <= 0:
            lapor("nomor_jalur", jalur, ERROR, "Nomor jalur harus bilangan bulat positif.")
    bersih["jalur"] = jalur

    # --- nomor pohon --------------------------------------------------------
    if not no_pohon:
        lapor("nomor_pohon", "", ERROR, "Nomor pohon kosong.")
    else:
        kunci = (petak, no_pohon)
        if kunci in ktx["pohon"]:
            lapor("nomor_pohon", no_pohon, ERROR,
                  f"Nomor pohon ganda di petak {petak}; sudah ada di baris {ktx['pohon'][kunci]}.")
        else:
            ktx["pohon"][kunci] = n
        if _rusak_excel(no_pohon):
            lapor("nomor_pohon", no_pohon, ERROR,
                  "Nomor pohon terlihat dirusak Excel (notasi ilmiah / '.0'). "
                  "Format kolom sebagai Teks lalu ekspor ulang.")

    # --- QR code ------------------------------------------------------------
    qr = rapikan_teks(mentah["qrcode"]).upper()
    if "qrcode" in ada:
        if not qr:
            lapor("qrcode_pohon", "", ERROR, "QR code pohon kosong.")
        elif _rusak_excel(qr):
            lapor("qrcode_pohon", qr, ERROR,
                  "QR code terlihat dirusak Excel (notasi ilmiah). Format kolom sebagai Teks.")
        elif not re.fullmatch(r"[0-9A-Z]+", qr):
            lapor("qrcode_pohon", qr, ERROR, "QR code hanya boleh huruf dan angka tanpa spasi.")
        if qr:
            if qr in ktx["qr"]:
                lapor("qrcode_pohon", qr, ERROR, f"QR code ganda; sudah dipakai di baris {ktx['qr'][qr]}.")
            else:
                ktx["qr"][qr] = n
    bersih["qrcode"] = qr
    if (qr and qr in sudah_masuk) or (not qr and no_pohon in sudah_masuk):
        lapor("qrcode_pohon" if qr else "nomor_pohon", qr or no_pohon, ERROR,
              "Pohon ini sudah pernah dimasukkan ke SIPUHH.")

    # --- status -------------------------------------------------------------
    status = rapikan_teks(mentah["status"]).upper()
    if "status" in ada:
        if not status:
            lapor("status_pohon", "", ERROR, "Status pohon kosong.")
        elif ktx["status"] and status not in ktx["status"]:
            lapor("status_pohon", status, ERROR,
                  f"Status tidak dikenal. Pilihan: {', '.join(sorted(ktx['status']))}.")
    bersih["status"] = status

    # --- jenis --------------------------------------------------------------
    jenis_mentah = mentah["jenis"]
    jenis = rapikan_teks(jenis_mentah)
    kelompok = ""
    if not jenis:
        lapor("jenis_pohon", "", ERROR, "Jenis kayu kosong.")
    elif ktx["jenis"]:
        tujuan = ktx["padanan"].get(_kunci(jenis))
        if tujuan:
            kunci = (jenis, tujuan)
            ktx["dipadankan"][kunci] = ktx["dipadankan"].get(kunci, 0) + 1
            jenis = tujuan
        e = ktx["jenis"].cari(jenis)
        if e is None:
            sumber = " (hasil padanan_jenis — periksa referensi)" if tujuan else ""
            lapor("jenis_pohon", jenis_mentah, ERROR,
                  f"Jenis tidak ada di daftar nama dagang resmi{sumber}." + ktx["jenis"].saran(jenis))
        else:
            if not tujuan and jenis != jenis_mentah.strip():
                lapor("jenis_pohon", jenis_mentah, PERINGATAN,
                      f"Spasi berlebih dirapikan menjadi '{e['nama_dagang']}'.")
            jenis, kelompok = e["nama_dagang"], e.get("kelompok", "")
    bersih["jenis"], bersih["kelompok"] = jenis, kelompok

    # --- diameter -----------------------------------------------------------
    diameter = _cek_angka(lapor, mentah, "diameter", "diameter_pohon", wajib=True)
    if diameter is not None:
        dmin, dmax = ref.get("diameter_min_cm"), ref.get("diameter_max_cm")
        if diameter <= 0:
            lapor("diameter_pohon", mentah["diameter"], ERROR, "Diameter harus lebih dari 0.")
        elif dmin is not None and diameter < dmin:
            lapor("diameter_pohon", mentah["diameter"], ERROR,
                  f"Diameter di bawah batas minimal {dmin} cm.")
        elif dmax is not None and diameter > dmax:
            lapor("diameter_pohon", mentah["diameter"], ERROR,
                  f"Diameter di atas {dmax} cm — periksa salah ketik (mm vs cm?).")
    bersih["diameter"] = diameter

    # --- tinggi -------------------------------------------------------------
    tbc = _cek_angka(lapor, mentah, "tbc", "tinggi_pohon", wajib=True)
    if tbc is not None:
        if tbc <= 0:
            lapor("tinggi_pohon", mentah["tbc"], ERROR, "Tinggi pohon harus lebih dari 0.")
        elif ref.get("tbc_max_m") and tbc > ref["tbc_max_m"]:
            lapor("tinggi_pohon", mentah["tbc"], PERINGATAN,
                  f"Tinggi di atas {ref['tbc_max_m']} m — mohon dicek.")
    bersih["tbc"] = tbc

    # --- volume -------------------------------------------------------------
    volume = _cek_angka(lapor, mentah, "volume", "volume_pohon", wajib=False)
    volume_hitung = None
    if diameter and tbc and diameter > 0 and tbc > 0:
        volume_hitung = hitung_volume(diameter, tbc, ref["angka_bentuk"], ref["pembulatan_volume"])
        if volume is not None and abs(volume - volume_hitung) > ref["toleransi_volume_m3"] + 1e-9:
            lapor("volume_pohon", mentah["volume"], PERINGATAN,
                  f"Volume tidak sama dengan hitungan ulang {volume_hitung} m³ "
                  f"(¼·π·D²·T·{ref['angka_bentuk']}, pembulatan {ref['pembulatan_volume']}).")
    bersih["volume"], bersih["volume_hitung"] = volume, volume_hitung

    # --- koordinat ----------------------------------------------------------
    lintang = _cek_angka(lapor, mentah, "lintang", "latitude_pohon", wajib=False)
    bujur = _cek_angka(lapor, mentah, "bujur", "longitude_pohon", wajib=False)
    if (lintang is None) != (bujur is None):
        lapor("latitude/longitude", f"{mentah['lintang']} / {mentah['bujur']}", ERROR,
              "Latitude dan longitude harus diisi berpasangan.")
    elif lintang is not None:
        lmin, lmax = ref["batas_lintang"]
        bmin, bmax = ref["batas_bujur"]
        if bmin <= lintang <= bmax and lmin <= bujur <= lmax:
            lapor("latitude/longitude", f"{lintang} / {bujur}", ERROR,
                  "Latitude dan longitude tampaknya tertukar.")
            lintang = bujur = None
        else:
            if not lmin <= lintang <= lmax:
                lapor("latitude_pohon", lintang, ERROR, "Latitude di luar wilayah Indonesia.")
                lintang = None
            if bujur is not None and not bmin <= bujur <= bmax:
                lapor("longitude_pohon", bujur, ERROR, "Longitude di luar wilayah Indonesia.")
                bujur = None
    bersih["lintang"], bersih["bujur"] = lintang, bujur
    return bersih


def _cek_antarbaris(hasil: HasilValidasi, ref: dict) -> None:
    data = hasil.baris_data
    header = {d["header"] for d in data if d["header"]}
    if len(header) > 1:
        hasil.tambah(None, "", "header", ", ".join(sorted(header)), PERINGATAN,
                     "File berisi lebih dari satu header/blok — pastikan memang disengaja.")

    # Titik yang jauh dari pusat sebaran pohon (pengganti sementara cek "di dalam petak")
    maks = ref.get("maks_jarak_dari_tengah_m")
    titik = [d for d in data if d["lintang"] is not None and d["bujur"] is not None]
    if maks and len(titik) >= 5:
        for petak in {d["no_petak"] for d in titik}:
            kel = [d for d in titik if d["no_petak"] == petak]
            if len(kel) < 5:
                continue
            tlat = statistics.median(d["lintang"] for d in kel)
            tlon = statistics.median(d["bujur"] for d in kel)
            for d in kel:
                j = jarak_m(d["lintang"], d["bujur"], tlat, tlon)
                if j > maks:
                    hasil.tambah(d["_baris"], d["no_pohon"], "latitude/longitude",
                                 f"{d['lintang']} / {d['bujur']}", PERINGATAN,
                                 f"Titik berjarak {j / 1000:.1f} km dari pusat sebaran pohon "
                                 f"petak {petak} — kemungkinan salah koordinat.")


def _rusak_excel(teks: str) -> bool:
    return bool(re.fullmatch(r"\d+([.,]\d+)?[eE][+-]?\d+", teks)) or teks.endswith(".0")


def _cek_angka(lapor, mentah, kolom, nama_tampil, wajib):
    teks = mentah[kolom]
    if not teks.strip():
        if wajib:
            lapor(nama_tampil, "", ERROR, f"Kolom {nama_tampil} kosong.")
        return None
    nilai = parse_angka(teks)
    if nilai is None:
        lapor(nama_tampil, teks, ERROR, f"'{teks}' bukan angka.")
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
        w.writerow(["baris", "nomor_pohon", "kolom", "nilai", "tingkat", "pesan"])
        for t in sorted(hasil.temuan, key=lambda t: (urutan[t.tingkat], t.baris or 0)):
            w.writerow([t.baris or "", t.no_pohon, t.kolom, t.nilai, t.tingkat, t.pesan])
