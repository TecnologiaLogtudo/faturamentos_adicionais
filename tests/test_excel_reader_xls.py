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


class ExcelReaderXlsTest(unittest.TestCase):
    def test_reads_legacy_xls_with_xlrd(self):
        legacy_sheet = pd.DataFrame(
            [["NF001", 123.45, None]],
            columns=["Nota fiscal", "Valor Frete", "CTe gerado"],
        )

        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "relatorio (58).xls"
            input_path.write_bytes(b"legacy xls placeholder")

            with patch("pandas.read_excel", return_value=legacy_sheet) as read_excel:
                payload = ExcelReader().read(input_path)

        read_excel.assert_called_once_with(input_path, sheet_name=0, engine="xlrd")
        self.assertEqual(
            payload["headers"],
            ["Nota fiscal", "Valor Frete", "CTe gerado"],
        )
        self.assertEqual(payload["data"], [["NF001", 123.45, ""]])
        self.assertEqual(payload["file_info"]["extension"], "xls")
        self.assertEqual(payload["file_info"]["name"], "relatorio (58).xls")


if __name__ == "__main__":
    unittest.main()
