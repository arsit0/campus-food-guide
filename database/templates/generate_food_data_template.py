#!/usr/bin/env python3
"""Generate an initial Excel collection workbook for 中深觅食 V1.0.

The default creates one 100-restaurant / 100-dish master template.
For separate collectors, pass each person's own non-overlapping ranges.

Example:
  python generate_food_data_template.py --restaurant-start 1 --restaurant-count 34 \
      --dish-start 1 --dish-count 100 --output food_data_A.xlsx

Requires: openpyxl
"""
import argparse
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter


RESTAURANT_HEADERS = [
    "import_code", "name", "address", "latitude", "longitude",
    "location_source", "location_accuracy_m", "location_note",
    "description", "source_url",
]
DISH_HEADERS = [
    "import_code", "restaurant_import_code", "dish_name", "category_name",
    "description", "price", "initial_score", "source_url",
]
CATEGORY_HEADERS = ["category_name", "description", "sort_order"]


def parse_args():
    parser = argparse.ArgumentParser(description="Generate a 中深觅食 V1.0 collection workbook.")
    parser.add_argument("--restaurant-start", type=int, default=1, help="First R code number, e.g. 1 for R0001.")
    parser.add_argument("--restaurant-count", type=int, default=100, help="Number of restaurant codes to prefill.")
    parser.add_argument("--dish-start", type=int, default=1, help="First D code number, e.g. 101 for D0101.")
    parser.add_argument("--dish-count", type=int, default=100, help="Number of dish codes to prefill.")
    parser.add_argument("--output", default="food_data_template.xlsx", help="Output .xlsx path.")
    return parser.parse_args()


def validate_range(label, start, count):
    if start < 1:
        raise ValueError(f"{label}-start must be at least 1.")
    if count < 1:
        raise ValueError(f"{label}-count must be at least 1.")
    end = start + count - 1
    if end > 9999:
        raise ValueError(f"{label} code range exceeds the four-digit format.")
    return end


def setup_sheet(ws, headers, widths, last_row):
    ws.append(headers)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{last_row}"
    ws.row_dimensions[1].height = 26
    for col, (header, width) in enumerate(zip(headers, widths), start=1):
        cell = ws.cell(row=1, column=col)
        cell.fill = PatternFill("solid", fgColor="2F5597")
        cell.font = Font(name="等线", bold=True, color="FFFFFF")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(col)].width = width


def main():
    args = parse_args()
    restaurant_end = validate_range("restaurant", args.restaurant_start, args.restaurant_count)
    dish_end = validate_range("dish", args.dish_start, args.dish_count)

    wb = Workbook()
    restaurants = wb.active
    restaurants.title = "restaurants"
    dishes = wb.create_sheet("dishes")
    categories = wb.create_sheet("categories")

    restaurant_last_row = args.restaurant_count + 1
    dish_last_row = args.dish_count + 1

    setup_sheet(
        restaurants,
        RESTAURANT_HEADERS,
        [16, 24, 36, 16, 16, 28, 20, 30, 34, 32],
        restaurant_last_row,
    )
    setup_sheet(
        dishes,
        DISH_HEADERS,
        [16, 22, 24, 20, 34, 14, 16, 32],
        dish_last_row,
    )
    setup_sheet(categories, CATEGORY_HEADERS, [24, 40, 16], last_row=2)

    for row, number in enumerate(range(args.restaurant_start, restaurant_end + 1), start=2):
        restaurants.cell(row=row, column=1, value=f"R{number:04d}")
    for row, number in enumerate(range(args.dish_start, dish_end + 1), start=2):
        dishes.cell(row=row, column=1, value=f"D{number:04d}")

    lat = DataValidation(type="decimal", operator="between", formula1="-90", formula2="90", allow_blank=True)
    lon = DataValidation(type="decimal", operator="between", formula1="-180", formula2="180", allow_blank=True)
    price = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True)
    score = DataValidation(type="decimal", operator="between", formula1="1", formula2="5", allow_blank=True)

    restaurants.add_data_validation(lat)
    restaurants.add_data_validation(lon)
    dishes.add_data_validation(price)
    dishes.add_data_validation(score)

    lat.add(f"D2:D{restaurant_last_row}")
    lon.add(f"E2:E{restaurant_last_row}")
    price.add(f"F2:F{dish_last_row}")
    score.add(f"G2:G{dish_last_row}")

    for ws in (restaurants, dishes, categories):
        ws.sheet_view.showGridLines = True
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.font = Font(name="等线", size=10)
                cell.alignment = Alignment(vertical="center")

    output = Path(args.output)
    if not output.is_absolute():
        output = Path(__file__).resolve().parent / output
    output.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output)
    print(f"Generated: {output}")
    print(f"Restaurant codes: R{args.restaurant_start:04d}–R{restaurant_end:04d}")
    print(f"Dish codes: D{args.dish_start:04d}–D{dish_end:04d}")
    print("Ensure each collector receives globally non-overlapping code ranges.")


if __name__ == "__main__":
    main()
