import unittest

from src.parser import parse_identificador
from src.validator import validar_identificador


class TestValidator(unittest.TestCase):
    def test_identificador_valido_com_sufixo(self):
        parsed = parse_identificador("BR-SP-2024/000123-A")
        res = validar_identificador(parsed, ano_referencia=2026)
        self.assertTrue(res.valido)
        self.assertEqual(res.status, "VALIDO")
        self.assertEqual(parsed.chave_canonica, "BR-SP-2024-000123-A")

    def test_snake_case_com_sufixo_colado(self):
        parsed = parse_identificador("br_sp_2024_123a")
        res = validar_identificador(parsed, ano_referencia=2026)
        self.assertEqual(parsed.chave_canonica, "BR-SP-2024-000123-A")
        self.assertEqual(res.status, "VALIDO")

    def test_uf_invalida(self):
        parsed = parse_identificador("BR-XX-2024/000555")
        res = validar_identificador(parsed, ano_referencia=2026)
        self.assertFalse(res.valido)
        self.assertEqual(res.status, "REVISAO_MANUAL")

    def test_pais_fora_do_padrao(self):
        parsed = parse_identificador("AR-BA-2024/000077")
        res = validar_identificador(parsed, ano_referencia=2026)
        self.assertFalse(res.valido)
        self.assertEqual(res.status, "REVISAO_MANUAL")

    def test_ano_futuro(self):
        parsed = parse_identificador("BR-SP-2031/000001")
        res = validar_identificador(parsed, ano_referencia=2026)
        self.assertFalse(res.valido)
        self.assertEqual(res.status, "REVISAO_MANUAL")

    def test_vazio_rejeitado(self):
        parsed = parse_identificador(None)
        res = validar_identificador(parsed, ano_referencia=2026)
        self.assertFalse(res.valido)
        self.assertEqual(res.status, "REJEITADO")

    def test_formato_curto_suspeito(self):
        parsed = parse_identificador("BRPR2012024")
        res = validar_identificador(parsed, ano_referencia=2026)
        self.assertEqual(res.status, "REVISAO_MANUAL")


if __name__ == "__main__":
    unittest.main()