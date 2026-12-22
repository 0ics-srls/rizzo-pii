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

    def test_un_valore_visto_solo_in_parte_si_copre_intero(self):
        """22/12: nella tabella il modello vedeva solo il cognome e il nome usciva in chiaro."""
        def trova(t):
            v = "Fulgenzio Zambelli" if "teste" in t else "Zambelli"
            return [(m.start(), m.end(), "FULLNAME") for m in re.finditer(v, t)]
        testi = ["Il teste Fulgenzio Zambelli", "| Fulgenzio Zambelli | Lecco |"]
        out, mapping = anonymize_batch(testi, trova)
        self.assertEqual(out[1], "| [FULLNAME_1] | Lecco |")
        self.assertEqual([restore(t, mapping) for t in out], testi)

    def test_un_valore_noto_a_cavallo_di_un_altro_si_copre_tutto(self):
        def trova(t):
            v = "Verdi" if t == "Verdi Luca" else "Luca Neri" if "Neri" in t else "Verdi Luca"
            return [(m.start(), m.end(), "FULLNAME") for m in re.finditer(v, t)]
        out, _ = anonymize_batch(["sig. Verdi Luca", "Verdi Luca Neri"], trova)
        self.assertNotRegex(out[1], "Verdi|Luca|Neri")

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

    def test_la_cartella_di_lavoro_e_quella_dell_utente_si_coprono(self):
        out, _ = self.check([
            " - Primary working directory: C:\\Users\\anna\\Clienti\\Causa Rossi\n - Is a git repository: true",
            r"Read file C:\Users\anna\Clienti\Causa Rossi\atti\contratto.txt",
            r"Scratchpad directory: C:\Users\anna\AppData\Local\Temp",
        ])
        self.assertEqual(out[0], " - Primary working directory: [DIR_1]\n - Is a git repository: true")
        self.assertEqual(out[1], r"Read file [DIR_1]\atti\contratto.txt")
        self.assertNotIn("anna", " ".join(out))

    def test_la_stessa_cartella_scritta_in_altri_modi(self):
        modi = [r"C:\Clienti\Causa Rossi", "C:/Clienti/Causa Rossi", "/c/Clienti/Causa Rossi", "/mnt/c/clienti/causa rossi",
                r"C:\\Clienti\\Causa Rossi", "file:///C:/Clienti/Causa Rossi"]
        out, mapping = self.check(["Working directory: " + modi[0], *(f'cat "{m}/a.txt"' for m in modi[1:])])
        self.assertNotIn("rossi", " ".join(out).lower())
        self.assertEqual({k.split("#")[0].strip("[]") for k in mapping}, {"DIR_1"})

    def test_un_commento_dopo_il_percorso_non_ne_fa_parte(self):
        out, _ = self.check(["Scratchpad directory: C:\\Users\\anna\\tmp\\pad — always use it for files; not `/tmp`: never.",
                             "Work folder: C:\\Users\\anna is where files go: read `a` first"])
        self.assertEqual(out[0], "Scratchpad directory: [DIR_1] — always use it for files; not `/tmp`: never.")
        self.assertIn("is where files go: read `a` first", out[1])

    def test_la_punteggiatura_in_fondo_non_fa_un_altro_soggetto(self):
        trova = lambda t: [(m.start(), m.end(), "ORG") for m in re.finditer(r"Alfa S\.r\.l\.?", t)]
        testi = ["Alfa S.r.l., Milano", "Per Alfa S.r.l"]
        out, mapping = anonymize_batch(testi, trova)
        self.assertEqual(out, ["[ORG_1], Milano", "Per [ORG_1#2]"])
        self.assertEqual([restore(t, mapping) for t in out], testi)

    def test_una_citta_trovata_si_copre_anche_nell_xml(self):
        out, _ = self.check(["nato a Verona", "<t>verona</t>"])
        self.assertNotIn("verona", out[1])

    def test_un_nome_utente_con_lo_spazio(self):
        out, _ = self.check(["Working directory: C:\\Users\\Mario Rossi\\Documents\\x", r"C:\Users\Mario Rossi\AppData\a.log"])
        self.assertNotIn("Rossi", " ".join(out))

    def test_mac_linux_e_cartelle_di_rete(self):
        out, _ = self.check(["cartella: \\\\server\\Studio\\Causa Rossi", r"\\server\Studio\Causa Rossi\a.docx", "/Users/anna/b", "cd /home/luca && ls"])
        testo = " ".join(out)
        for parola in ("Causa", "anna", "luca"):
            self.assertNotIn(parola, testo)
        self.assertIn("&& ls", testo)

    def test_un_dato_a_cavallo_della_cartella_resta_coperto(self):
        testi = ["Working directory: C:\\Clienti\\Mario", "C:\\Clienti\\Mario Rossi"]
        out, _ = self.check(testi)
        self.assertNotIn("Rossi", out[1])

    def test_indirizzi_web_e_percorsi_di_sistema_restano(self):
        testi = ["https://example.com/home/page e C:\\Windows\\System32, /usr/bin/env, C:\\Users\\Public\\x", "Nota: directory vuota"]
        self.assertEqual(self.check(testi)[0], testi)

    def test_la_cache_non_ricalcola_e_non_tiene_il_testo(self):
        calls, cache = [], SpanCache(max_entries=1)
        compute = lambda t: calls.append(t) or [(0, 1, "AGE")]  # noqa: E731
        cache.get_or("a", compute); cache.get_or("a", compute); cache.get_or("b", compute); cache.get_or("a", compute)
        self.assertEqual(calls, ["a", "b", "a"])
        self.assertNotIn("Mario", repr(cache._data))


if __name__ == "__main__":
    unittest.main()
