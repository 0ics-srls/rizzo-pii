# -*- coding: utf-8 -*-
"""La numerazione unica di batch.py, con un rilevatore finto: niente modello."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "app"))
from batch import SpanCache, anonymize_batch, restore  # noqa: E402

KNOWN = {"Mario Rossi": "FULLNAME", "Giulia Verdi": "FULLNAME", "VERONA": "CITY", "Verona": "CITY", "12": "AGE", "Claude": "FULLNAME"}


def detect(text):
    return [(m.start(), m.end(), lab) for v, lab in KNOWN.items() for m in re.finditer(re.escape(v), text)]


class Batch(unittest.TestCase):
    def check(self, texts, **kw):
        out, mapping = anonymize_batch(texts, detect, **kw)
        self.assertEqual([restore(t, mapping) for t in out], texts)
        return out, mapping

    def test_due_persone_in_due_testi_hanno_segnaposto_diversi(self):
        out, _ = self.check(["Scrivi a Mario Rossi.", "In copia Giulia Verdi e Mario Rossi."])
        self.assertEqual(out, ["Scrivi a [FULLNAME_1].", "In copia [FULLNAME_2] e [FULLNAME_1]."])

    def test_un_testo_aggiunto_in_fondo_non_cambia_i_precedenti(self):
        prima, _ = self.check(["Mario Rossi", "Verona"])
        dopo, _ = self.check(["Mario Rossi", "Verona", "Giulia Verdi"])
        self.assertEqual(dopo[:2], prima)

    def test_la_grafia_torna_com_era_e_il_soggetto_resta_uno(self):
        out, _ = self.check(["TRIBUNALE DI VERONA", "nato a Verona"])
        self.assertEqual(out, ["TRIBUNALE DI [CITY_1]", "nato a [CITY_1#2]"])

    def test_un_valore_noto_si_copre_dove_il_rilevatore_non_lo_vede(self):
        out, _ = self.check(["Mario Rossi", "file MARIO ROSSI.docx"])
        self.assertNotIn("ROSSI", out[1])

    def test_un_valore_breve_non_si_cerca_altrove(self):
        out, _ = anonymize_batch(["ha 12 anni", "x"], lambda t: [(3, 5, "AGE")] if "anni" in t else [])
        self.assertEqual(out[1], "x")
        out, _ = anonymize_batch(["ha 12 anni", "le 12 pagine"], lambda t: [(3, 5, "AGE")] if "anni" in t else [])
        self.assertEqual(out[1], "le 12 pagine")

    def test_l_elenco_copre_sempre_e_quello_ammesso_mai(self):
        out, _ = self.check(["Claude segue il progetto quercia rossa"], terms=["Quercia Rossa"], allowed=["Claude"])
        self.assertEqual(out, ["Claude segue il progetto [TERM_1]"])

    def test_un_segnaposto_gia_nel_testo_non_prende_il_valore_di_un_altro(self):
        out, mapping = self.check(["modello: [FULLNAME_1] firma", "Mario Rossi"])
        self.assertEqual(out[1], "[FULLNAME_2]")
        self.assertNotIn("[FULLNAME_1]", mapping)

    def test_la_cache_non_ricalcola_e_non_tiene_il_testo(self):
        calls, cache = [], SpanCache(max_entries=1)
        compute = lambda t: calls.append(t) or [(0, 1, "AGE")]  # noqa: E731
        cache.get_or("a", compute); cache.get_or("a", compute); cache.get_or("b", compute); cache.get_or("a", compute)
        self.assertEqual(calls, ["a", "b", "a"])
        self.assertNotIn("Mario", repr(cache._data))


if __name__ == "__main__":
    unittest.main()
