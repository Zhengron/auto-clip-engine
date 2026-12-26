from pathlib import Path

from openpyxl import load_workbook


BOOK = Path(__file__).resolve().parents[2] / "governance" / "consulting_and_requirements" / "editing_sop_standardized_template_20260711_revised.xlsx"


def main() -> None:
    workbook = load_workbook(BOOK, data_only=True)
    for worksheet in workbook.worksheets:
        print(f"SHEET\t{worksheet.title}\t{worksheet.max_row}\t{worksheet.max_column}")
    worksheet = workbook["07_文案素材库"]
    for row in range(1, worksheet.max_row + 1):
        values = [worksheet.cell(row, column).value for column in (1, 2, 3, 4, 5, 6, 7, 8)]
        if any(value not in (None, "") for value in values):
            print(f"ROW\t{row}\t" + "\t".join("" if value is None else str(value).replace("\n", " / ") for value in values))


if __name__ == "__main__":
    main()
