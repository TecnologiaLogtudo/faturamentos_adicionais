import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.services.excel_reader import ExcelReader


class ExcelReaderGroupedTreatmentTest(unittest.TestCase):
    def _create_workbook(self, path):
        base = pd.DataFrame(
            [
                ["Senha Ravex", "Tipo de custo", "Nota fiscal", "Transporte"],
                ["123", "Descarga", "NF001", "9001"],
                ["456", "Descarga", "NF002", "9002"],
            ]
        )
        zle = pd.DataFrame(
            {
                "Nº transporte": ["9001", "9002"],
                "Valor Frete": [10.5, 20.25],
                "Centro": ["BA01", "BA01"],
                "Código de imposto": ["", "IT"],
            }
        )
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            base.to_excel(writer, sheet_name="Base", index=False, header=False)
            zle.to_excel(writer, sheet_name="ZLE", index=False)

    def test_ba_pe_ce_use_grouped_treatment_and_cte_gerado_mapping(self):
        expected_headers = [
            "Senha Ravex",
            "Tipo de custo",
            "Nota fiscal",
            "Nº Transporte",
            "Valor Frete",
            "Tipo Cte",
            "Código de imposto",
            "CTe gerado",
        ]

        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "entrada.xlsx"
            self._create_workbook(input_path)

            for uf in ("Bahia", "Pernambuco", "Ceará"):
                reader = ExcelReader()
                payload = reader.read(str(input_path), uf=uf)
                mapping = reader.auto_map_columns()

                self.assertEqual(payload["headers"], expected_headers)
                self.assertTrue(Path(payload["file_info"]["full_path"]).exists())
                self.assertEqual(Path(payload["file_info"]["full_path"]).name, "Processado_Agrupado_entrada.xlsx")
                self.assertEqual(mapping["nota_fiscal"], 2)
                self.assertEqual(mapping["tipo_adc"], 1)
                self.assertEqual(mapping["valor_cte"], 4)
                self.assertEqual(mapping["senha_ravex"], 0)
                self.assertEqual(mapping["transporte"], 3)
                self.assertEqual(mapping["cte_output"], 7)

    def test_bahia_xls_finds_base_sheet_by_headers_when_name_is_not_standard(self):
        raw_sheet = pd.DataFrame(
            [
                ["Relatório de faturamentos adicionais", None, None, None, None],
                ["Senha Ravex", "Tipo de custo", "Nota fiscal", "Transporte", "Valor aprovado"],
                ["123", "Descarga", "NF001", "9001", 10.5],
            ]
        )
        parsed_sheet = pd.DataFrame(
            [["123", "Descarga", "NF001", "9001", 10.5]],
            columns=["Senha Ravex", "Tipo de custo", "Nota fiscal", "Transporte", "Valor aprovado"],
        )

        def fake_read_excel(_path, sheet_name=None, header=0, **_kwargs):
            if sheet_name is None and header is None:
                return {"relatorio (58)": raw_sheet}
            if sheet_name == "relatorio (58)" and header == 1:
                return parsed_sheet
            raise AssertionError(f"Leitura inesperada: sheet_name={sheet_name!r}, header={header!r}")

        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "relatorio (58).xls"
            input_path.write_bytes(b"arquivo xls legado")

            with patch("pandas.read_excel", side_effect=fake_read_excel):
                payload = ExcelReader().read(input_path, uf="Bahia")

        self.assertEqual(payload["headers"][0:5], [
            "Senha Ravex",
            "Tipo de custo",
            "Nota fiscal",
            "Nº Transporte",
            "Valor Frete",
        ])
        self.assertEqual(payload["data"][0][0], "123")
        self.assertEqual(payload["data"][0][2], "NF001")
        self.assertEqual(payload["file_info"]["extension"], "xlsx")

    def test_bahia_finds_page_1_header_below_first_ten_rows(self):
        introductory_rows = [
            [f"Linha de apresentação {number}", None, None, None, None]
            for number in range(14)
        ]
        raw_sheet = pd.DataFrame(
            introductory_rows
            + [
                ["Senha\nRavex", "Tipo de  custo", "Nota fiscal", "Transporte ADC", "Valor aprovado"],
                ["123", "Descarga", "NF001", "9001", 10.5],
            ]
        )
        parsed_sheet = pd.DataFrame(
            [["123", "Descarga", "NF001", "9001", 10.5]],
            columns=["Senha\nRavex", "Tipo de  custo", "Nota fiscal", "Transporte ADC", "Valor aprovado"],
        )

        def fake_read_excel(_path, sheet_name=None, header=0, **_kwargs):
            if sheet_name is None and header is None:
                return {"Page 1": raw_sheet}
            if sheet_name == "Page 1" and header == 14:
                return parsed_sheet
            raise AssertionError(f"Leitura inesperada: sheet_name={sheet_name!r}, header={header!r}")

        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "relatorio (58).xls"
            input_path.write_bytes(b"arquivo xls legado")

            with patch("pandas.read_excel", side_effect=fake_read_excel):
                payload = ExcelReader().read(input_path, uf="Bahia")

        self.assertEqual(payload["headers"][0:5], [
            "Senha Ravex",
            "Tipo de custo",
            "Nota fiscal",
            "Nº Transporte",
            "Valor Frete",
        ])
        self.assertEqual(payload["data"][0][0], "123")

    def test_pending_blocks_does_not_open_legacy_xls_with_openpyxl(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "entrada.xls"
            input_path.write_bytes(b"arquivo xls legado")

            with patch("openpyxl.load_workbook") as load_workbook:
                pending = ExcelReader().get_pending_blocks(input_path)

        self.assertEqual(pending, [])
        load_workbook.assert_not_called()

    def test_sheet_content_wins_over_a_misleading_base_sheet_name(self):
        wrong_base = pd.DataFrame([["capa", "sem dados"]])
        page_1 = pd.DataFrame([
            ["Senha Ravex", "Tipo de custo", "Nota fiscal", "Transporte", "Valor aprovado"],
            ["123", "Descarga", "NF001", "9001", 10.5],
        ])
        parsed_page_1 = pd.DataFrame(
            [["123", "Descarga", "NF001", "9001", 10.5]],
            columns=["Senha Ravex", "Tipo de custo", "Nota fiscal", "Transporte", "Valor aprovado"],
        )

        def fake_read_excel(_path, sheet_name=None, header=0, **_kwargs):
            if sheet_name is None and header is None:
                return {"Base - capa": wrong_base, "Page 1": page_1}
            if sheet_name == "Page 1" and header == 0:
                return parsed_page_1
            raise AssertionError(f"Leitura inesperada: sheet_name={sheet_name!r}, header={header!r}")

        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "entrada.xls"
            input_path.write_bytes(b"arquivo xls legado")
            with patch("pandas.read_excel", side_effect=fake_read_excel):
                payload = ExcelReader().read(input_path, uf="Bahia")

        self.assertEqual(payload["data"][0][0], "123")

    def test_grouped_error_preserves_the_reason_and_sheet_names(self):
        unknown_sheet = pd.DataFrame([["campo desconhecido", "outro campo"]])

        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "entrada.xls"
            input_path.write_bytes(b"arquivo xls legado")

            with patch("pandas.read_excel", return_value={"Planilha1": unknown_sheet}):
                with self.assertRaisesRegex(
                    Exception,
                    "Não foi possível identificar a aba base.*Planilha1",
                ):
                    ExcelReader().read(input_path, uf="Bahia")


if __name__ == "__main__":
    unittest.main()
