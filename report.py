"""
report.py - the Excel working paper ("arbeidspapir") for the audit file.

working_paper(front, sheets) -> bytes of an .xlsx file
    front:  list of (label, value) rows for the front sheet (client, period, materiality, conclusions ...)
    sheets: {sheet name: DataFrame}
"""
import io

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill

HEADER_FILL = PatternFill("solid", start_color="DDE5F0")


def _fit_columns(ws, max_width=60):
    for col in ws.columns:
        width = max((len(str(c.value)) if c.value is not None else 0) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), max_width)


def working_paper(front, sheets):
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as xl:
        pd.DataFrame(front, columns=["Item", "Value"]).to_excel(xl, sheet_name="Front sheet", index=False)
        for name, df in sheets.items():
            if df is None or len(df) == 0:
                df = pd.DataFrame({"note": ["Nothing to show"]})
            df = df.copy()
            for c in df.columns:      # Excel does not accept time zones; keep dates readable
                if pd.api.types.is_datetime64_any_dtype(df[c]):
                    df[c] = df[c].dt.tz_localize(None) if getattr(df[c].dt, "tz", None) else df[c]
            df.to_excel(xl, sheet_name=name[:31], index=False)

        for ws in xl.book.worksheets:
            ws.freeze_panes = "A2"
            for cell in ws[1]:
                cell.font = Font(bold=True)
                cell.fill = HEADER_FILL
            _fit_columns(ws)
        front_ws = xl.book["Front sheet"]
        front_ws.column_dimensions["B"].width = 110
        for row in front_ws.iter_rows(min_row=2):
            row[1].alignment = Alignment(wrap_text=True, vertical="top")
            row[0].alignment = Alignment(vertical="top")
            if row[1].value is None or row[1].value == "":
                row[0].font = Font(bold=True, size=12)
    return buffer.getvalue()
