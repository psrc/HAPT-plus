import io
import zipfile

import pandas as pd


def read_hud_income_limits(path):
    """Read a HUD Income Limits workbook, dropping its core-properties part (malformed dates break openpyxl)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(buf, 'w') as zout:
        for item in zin.infolist():
            if item.filename != 'docProps/core.xml':
                zout.writestr(item, zin.read(item.filename))
    buf.seek(0)
    return pd.read_excel(buf)
