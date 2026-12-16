import shutil
import tempfile
import unittest
from pathlib import Path

from src.validasi import (ERROR, PERINGATAN, hitung_volume, muat_sudah_masuk,
                          parse_angka, tulis_laporan, validasi_file)

DATA = Path(__file__).parent / "data"
REF = {
    "daftar_jenis": ["Meranti Merah", "Keruing", "Bangkirai", "Kapur"],
    "daftar_petak": ["012", "013"],
    "panjang_no_petak": 3,
}


def temuan(hasil, baris, kolom, tingkat=ERROR):
    return [t for t in hasil.temuan if t.baris == baris and t.kolom == kolom and t.tingkat == tingkat]


class TestParseAngka(unittest.TestCase):
    def test_format(self):
        self.assertEqual(parse_angka("45,5"), 45.5)
        self.assertEqual(parse_angka("45.5"), 45.5)
        self.assertEqual(parse_angka("1.234,5"), 1234.5)
        self.assertEqual(parse_angka("1,234.5"), 1234.5)
        self.assertEqual(parse_angka(" 12 "), 12.0)
        self.assertIsNone(parse_angka("abc"))
        self.assertIsNone(parse_angka(""))
        self.assertIsNone(parse_angka("nan"))

    def test_volume(self):
        self.assertAlmostEqual(hitung_volume(50, 15, 0.7), 2.0617, places=3)


class TestFileBerisiKesalahan(unittest.TestCase):
    """Uji bertahap #1: semua kesalahan sengaja harus tertangkap."""

    @classmethod
    def setUpClass(cls):
        cls.h = validasi_file(DATA / "contoh_salah.csv", REF)

    def test_pemisah_dan_encoding(self):
        self.assertEqual(self.h.pemisah, ";")
        self.assertEqual(self.h.encoding, "utf-8")

    def test_baris_benar_lolos(self):
        self.assertEqual([t for t in self.h.temuan if t.baris == 2 and t.tingkat == ERROR], [])

    def test_nol_depan_petak(self):
        self.assertTrue(temuan(self.h, 2, "no_petak", PERINGATAN))
        self.assertEqual(self.h.baris_data[0]["no_petak"], "012")

    def test_jenis_dirapikan(self):
        self.assertTrue(temuan(self.h, 3, "jenis", PERINGATAN))
        self.assertEqual(self.h.baris_data[1]["jenis"], "Meranti Merah")
        self.assertEqual(self.h.baris_data[1]["diameter"], 45.5)

    def test_pohon_ganda(self):
        self.assertTrue(temuan(self.h, 4, "no_pohon"))

    def test_jenis_salah_ketik_dengan_saran(self):
        t = temuan(self.h, 5, "jenis")
        self.assertTrue(t)
        self.assertIn("Meranti Merah", t[0].pesan)

    def test_diameter_bukan_angka(self):
        self.assertTrue(temuan(self.h, 6, "diameter"))

    def test_petak_kosong(self):
        self.assertTrue(temuan(self.h, 7, "no_petak"))

    def test_tbc_negatif(self):
        self.assertTrue(temuan(self.h, 8, "tbc"))

    def test_volume_tidak_cocok(self):
        self.assertTrue(temuan(self.h, 9, "volume", PERINGATAN))

    def test_koordinat_tertukar(self):
        self.assertTrue(temuan(self.h, 10, "lintang/bujur"))

    def test_nomor_dirusak_excel(self):
        self.assertTrue(temuan(self.h, 11, "no_pohon"))

    def test_diameter_terlalu_besar(self):
        self.assertTrue(temuan(self.h, 12, "diameter"))

    def test_hitungan_baris_bermasalah(self):
        self.assertEqual(self.h.baris_bermasalah(), {4, 5, 6, 7, 8, 10, 11, 12})


class TestFileLain(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir)

    def tulis(self, nama, teks, encoding="utf-8"):
        p = self.dir / nama
        p.write_bytes(teks.encode(encoding))
        return p

    def test_cp1252_dan_pemisah_koma(self):
        p = self.tulis("a.csv", "no_petak,no_pohon,jenis,diameter,tbc\n12,P1,Kayu é,50,15\n", "cp1252")
        h = validasi_file(p)
        self.assertEqual(h.encoding, "cp1252")
        self.assertEqual(h.pemisah, ",")
        self.assertEqual(h.baris_data[0]["jenis"], "Kayu é")
        self.assertEqual(h.jumlah_error, 0)

    def test_koma_desimal_di_file_koma(self):
        p = self.tulis("b.csv", "no_petak,no_pohon,jenis,diameter,tbc\n12,P1,Kapur,45,5,15\n")
        h = validasi_file(p)
        self.assertTrue(temuan(h, 2, "(baris)"))

    def test_kolom_wajib_hilang(self):
        p = self.tulis("c.csv", "No Petak;No Pohon;Jenis;Diameter\n12;P1;Kapur;40\n")
        h = validasi_file(p)
        self.assertTrue([t for t in h.temuan if t.kolom == "tbc" and t.tingkat == ERROR])

    def test_sudah_masuk(self):
        p = self.tulis("d.csv", "no_petak;no_pohon;jenis;diameter;tbc\n12;P1;Kapur;40;10\n")
        lama = self.tulis("lama.csv", "no_pohon\nP1\nP2\n")
        h = validasi_file(p, sudah_masuk=muat_sudah_masuk(lama))
        self.assertTrue(temuan(h, 2, "no_pohon"))

    def test_laporan_ditulis(self):
        h = validasi_file(DATA / "contoh_salah.csv", REF)
        out = self.dir / "out" / "laporan.csv"
        tulis_laporan(h, out)
        isi = out.read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(isi[0], "baris;no_pohon;kolom;nilai;tingkat;pesan")
        self.assertIn("ERROR", isi[1])


if __name__ == "__main__":
    unittest.main()
