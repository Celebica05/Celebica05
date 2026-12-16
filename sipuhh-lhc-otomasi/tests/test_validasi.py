import shutil
import tempfile
import unittest
from pathlib import Path

from src.periksa import BelumSiapInput, buat_rekap, pastikan_siap, periksa
from src.validasi import (ERROR, INFO, PERINGATAN, DaftarJenis, hitung_volume, muat_referensi,
                          muat_sudah_masuk, parse_angka, tulis_laporan, validasi_file)

DATA = Path(__file__).parent / "data"
REF = dict(muat_referensi(None), daftar_status=["POHON TEBANG"])


def temuan(hasil, baris, kolom, tingkat=ERROR):
    return [t for t in hasil.temuan if t.baris == baris and t.kolom == kolom and t.tingkat == tingkat]


class TestDasar(unittest.TestCase):
    def test_parse_angka(self):
        self.assertEqual(parse_angka("45,5"), 45.5)
        self.assertEqual(parse_angka("45.5"), 45.5)
        self.assertEqual(parse_angka("1.234,5"), 1234.5)
        self.assertEqual(parse_angka("1,234.5"), 1234.5)
        self.assertIsNone(parse_angka("abc"))
        self.assertIsNone(parse_angka(""))
        self.assertIsNone(parse_angka("nan"))

    def test_volume_rumus_lapangan(self):
        # Angka dari data contoh lapangan: ¼·π·D²·T·0,6 dipotong 2 desimal
        self.assertEqual(hitung_volume(75, 18), 4.77)
        self.assertEqual(hitung_volume(79, 19), 5.58)  # dibulatkan biasa jadi 5.59
        self.assertEqual(hitung_volume(79, 19, pembulatan="biasa"), 5.59)

    def test_daftar_jenis_lampiran(self):
        dj = DaftarJenis.dari_referensi(REF)
        self.assertEqual(len(dj.resmi), 544)
        self.assertEqual(dj.cari("MERANTI MERAH")["kelompok"], "Komersial I")
        self.assertEqual(dj.cari("Ulin")["kelompok"], "Indah I")
        self.assertIn("Saninten", dj.saran("Sarangan Batu"))


class TestDataContohAsli(unittest.TestCase):
    """Data contoh petak (salinan anonim dari CSV lapangan): hanya 'Sarangan Batu' yang belum ada di daftar resmi."""

    def test_temuan(self):
        h = validasi_file(DATA / "contoh_petak.csv", REF)
        self.assertEqual(len(h.baris_data), 50)
        error = [t for t in h.temuan if t.tingkat == ERROR]
        self.assertEqual({t.kolom for t in error}, {"jenis_pohon"})
        self.assertEqual({t.nilai for t in error}, {"Sarangan Batu"})
        self.assertEqual(h.jumlah_peringatan, 0)  # semua volume cocok dengan rumus

    def test_padanan_jenis_membuat_siap(self):
        ref = dict(REF, padanan_jenis={"sarangan batu": "Saninten"})
        h = validasi_file(DATA / "contoh_petak.csv", ref)
        self.assertEqual(h.jumlah_error, 0)
        self.assertTrue([t for t in h.temuan if t.tingkat == INFO and "Saninten" in t.pesan])
        rekap = {(r["tingkat"], r["nama"]): r for r in buat_rekap(h)}
        self.assertEqual(rekap[("TOTAL", "")]["jumlah_pohon"], 50)
        self.assertEqual(rekap[("TOTAL", "")]["total_volume_m3"], 248.11)
        self.assertEqual(rekap[("JENIS", "Saninten")]["jumlah_pohon"], 4)
        self.assertEqual(rekap[("KELOMPOK", "Indah II")]["jumlah_pohon"], 4)


class TestFileBerisiKesalahan(unittest.TestCase):
    """Uji bertahap #1: semua kesalahan sengaja harus tertangkap."""

    @classmethod
    def setUpClass(cls):
        cls.h = validasi_file(DATA / "contoh_salah.csv", REF)

    def test_baris_benar_lolos(self):
        self.assertEqual([t for t in self.h.temuan if t.baris == 2], [])

    def test_jenis_spasi_dirapikan(self):
        self.assertTrue(temuan(self.h, 3, "jenis_pohon", PERINGATAN))
        self.assertEqual(self.h.baris_data[1]["jenis"], "Meranti kuning")

    def test_nomor_pohon_ganda_di_petak(self):
        self.assertTrue(temuan(self.h, 4, "nomor_pohon"))

    def test_qrcode_ganda(self):
        self.assertTrue(temuan(self.h, 5, "qrcode_pohon"))

    def test_jenis_salah_ketik(self):
        t = temuan(self.h, 6, "jenis_pohon")
        self.assertTrue(t)
        self.assertIn("Meranti merah", t[0].pesan)

    def test_diameter_bukan_angka(self):
        self.assertTrue(temuan(self.h, 7, "diameter_pohon"))

    def test_petak_kosong(self):
        self.assertTrue(temuan(self.h, 8, "nomor_petak"))

    def test_tinggi_negatif(self):
        self.assertTrue(temuan(self.h, 9, "tinggi_pohon"))

    def test_volume_beda(self):
        self.assertTrue(temuan(self.h, 10, "volume_pohon", PERINGATAN))

    def test_koordinat_tertukar(self):
        self.assertTrue(temuan(self.h, 11, "latitude/longitude"))

    def test_qrcode_dirusak_excel(self):
        self.assertTrue(temuan(self.h, 12, "qrcode_pohon"))

    def test_diameter_terlalu_besar(self):
        self.assertTrue(temuan(self.h, 13, "diameter_pohon"))

    def test_status_tidak_dikenal(self):
        self.assertTrue(temuan(self.h, 14, "status_pohon"))

    def test_jalur_bukan_angka_dan_titik_jauh(self):
        self.assertTrue(temuan(self.h, 15, "nomor_jalur"))
        self.assertTrue(temuan(self.h, 15, "latitude/longitude", PERINGATAN))

    def test_nama_lapangan(self):
        self.assertTrue(temuan(self.h, 16, "jenis_pohon"))

    def test_jumlah_baris_bermasalah(self):
        self.assertEqual(self.h.baris_bermasalah(), {4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16})


class TestFileLain(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir)

    def tulis(self, nama, teks, encoding="utf-8"):
        p = self.dir / nama
        p.write_bytes(teks.encode(encoding))
        return p

    def test_excel_indonesia_titik_koma_koma_desimal_cp1252(self):
        p = self.tulis("a.csv", "Nomor Petak;Nomor Pohon;Jenis Pohon;Diameter Pohon;Tinggi Pohon;Volume Pohon;Catatan\n"
                                "J34;1;Kapur;79,0;19;5,58;dekat sungai Mahakam \u00b0\n", "cp1252")
        h = validasi_file(p, REF)
        self.assertEqual((h.encoding, h.pemisah), ("cp1252", ";"))
        self.assertEqual(h.jumlah_error, 0)
        self.assertEqual(h.baris_data[0]["volume"], 5.58)

    def test_nama_kolom_pendek_tetap_diterima(self):
        p = self.tulis("b.csv", "no_petak,no_pohon,jenis,diameter,tbc\n12,P1,Kapur,50,15\n")
        self.assertEqual(validasi_file(p, REF).jumlah_error, 0)

    def test_koma_desimal_di_file_koma(self):
        p = self.tulis("c.csv", "no_petak,no_pohon,jenis,diameter,tbc\n12,P1,Kapur,45,5,15\n")
        self.assertTrue(temuan(validasi_file(p, REF), 2, "(baris)"))

    def test_kolom_wajib_hilang(self):
        p = self.tulis("d.csv", "nomor_petak,nomor_pohon,jenis_pohon,diameter_pohon\nJ34,1,Kapur,40\n")
        h = validasi_file(p, REF)
        self.assertTrue([t for t in h.temuan if t.kolom == "tinggi_pohon" and t.tingkat == ERROR])

    def test_sudah_masuk_berdasar_qrcode(self):
        lama = self.tulis("lama.csv", "qrcode_pohon\nCONTOH000000000000000000001\n")
        h = validasi_file(DATA / "contoh_petak.csv", REF, muat_sudah_masuk(lama))
        self.assertTrue(temuan(h, 2, "qrcode_pohon"))

    def test_laporan_ditulis(self):
        out = self.dir / "laporan.csv"
        tulis_laporan(validasi_file(DATA / "contoh_salah.csv", REF), out)
        isi = out.read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(isi[0], "baris;nomor_pohon;kolom;nilai;tingkat;pesan")
        self.assertIn("ERROR", isi[1])


class TestGerbangSebelumOtomasi(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_menolak_bila_ada_error(self):
        with self.assertRaises(BelumSiapInput):
            pastikan_siap(DATA / "contoh_petak.csv", folder_output=self.dir)
        self.assertFalse((self.dir / "contoh_petak_bersih.csv").exists())

    def test_lolos_dan_menulis_file_bersih(self):
        ref = self.dir / "ref.json"
        ref.write_text('{"padanan_jenis": {"Sarangan Batu": "Saninten"}}')
        hasil, berkas = pastikan_siap(DATA / "contoh_petak.csv", referensi_path=ref, folder_output=self.dir)
        baris = berkas["bersih"].read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(baris), 51)
        self.assertTrue(baris[0].startswith("baris_asal,header,nomor_petak"))
        self.assertIn("Saninten,Indah II,80,18,5.42", baris[7])

    def test_file_bersih_lama_dihapus_bila_gagal(self):
        lama = self.dir / "contoh_petak_bersih.csv"
        lama.write_text("lama")
        periksa(DATA / "contoh_petak.csv", folder_output=self.dir)
        self.assertFalse(lama.exists())


if __name__ == "__main__":
    unittest.main()
