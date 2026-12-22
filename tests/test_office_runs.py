# -*- coding: utf-8 -*-
"""L'XML di Word, Excel e PowerPoint letto a mano da un agente: le parole spezzate si ricompongono."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "app"))
from office import join_runs  # noqa: E402


def word(*pieces):
    return "<w:p>" + "".join(f'<w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">{p}</w:t></w:r>' for p in pieces) + "</w:p>"


def nodes(xml):
    return [t for t in re.findall(r"<(?:w:|a:)?(?:t|delText)(?: [^>]*)?>([^<]*)", xml) if t]


class Runs(unittest.TestCase):
    def test_una_parola_spezzata_torna_intera(self):
        self.assertEqual(nodes(join_runs(word("Il teste Fulg", "enzio Zam", "belli"))), ["Il teste Fulgenzio Zambelli"])

    def test_i_paragrafi_non_si_mescolano(self):
        self.assertEqual(nodes(join_runs(word("Ma", "rio") + word("Giu", "lia"))), ["Mario", "Giulia"])

    def test_i_tag_restano_tutti_e_un_paragrafo_intero_non_cambia(self):
        xml = word("Ma", "rio")
        self.assertEqual(re.findall(r"<[^>]+>", join_runs(xml)), re.findall(r"<[^>]+>", xml))
        for uguale in (word("Mario"), "testo normale <b>a</b><t>b</t>", ""):
            self.assertEqual(join_runs(uguale), uguale)

    def test_una_tabulazione_separa(self):
        xml = "<w:p><w:r><w:t>Mario</w:t><w:tab/><w:t>Verona</w:t></w:r></w:p>"
        self.assertEqual(nodes(join_runs(xml)), ["Mario Verona"])

    def test_powerpoint_excel_e_testo_cancellato(self):
        self.assertEqual(nodes(join_runs("<a:p><a:r><a:t>Ma</a:t></a:r><a:r><a:t>rio</a:t></a:r></a:p>")), ["Mario"])
        self.assertEqual(nodes(join_runs("<si><r><t>Ma</t></r><r><t>rio</t></r></si><si><t>Lecco</t></si>")), ["Mario", "Lecco"])
        self.assertEqual(nodes(join_runs("<w:p><w:delText>Ma</w:delText><w:delText>rio</w:delText></w:p>")), ["Mario"])

    def test_un_risultato_tagliato_a_meta(self):
        self.assertEqual(nodes(join_runs("<w:t>Ma</w:t><w:t>rio</w:t></w:p><w:p><w:t>Giu</w:t><w:t>lia</w:t>")), ["Mario", "Giulia"])


if __name__ == "__main__":
    unittest.main()
