from __future__ import annotations

import shutil
from pathlib import Path
from typing import List

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from .config import ALLOWED_NICHES, BASE_DIR, OUTPUT_DIR
from .models import CreatorRecord, ProofRecord

TEMPLATE_FILE = BASE_DIR / "Onboarding Format (1) 1.xlsx"
TEMPLATE_BACKUP = OUTPUT_DIR / "Onboarding_Template_Backup.xlsx"

HEADER_ROW_1 = [
    ("A", "Date"),
    ("B", "Priority"),
    ("C", "Full Name"),
    ("D", "Channel Name"),
    ("E", "Influencer Niche"),
    ("F", "Gender"),
    ("G", "Influencer Tiers"),
    ("H", "Primary Platform"),
    ("I", "Profile Links"),
    ("N", "Email Id"),
    ("O", "DM"),
    ("P", "Contact No."),
    ("Q", "1st Contact Date"),
    ("R", "1st Response"),
    ("S", "2nd Contact Date"),
    ("T", "2nd Response"),
    ("U", "3rd Contact Date"),
    ("V", "3rd Response"),
    ("W", "Brand's Counter"),
    ("X", "Status"),
    ("Y", "Locked Date"),
    ("Z", "Locked Commercial"),
    ("AA", "Deliverables"),
    ("AB", "Remarks"),
    ("AC", "Sir's Comments"),
    ("AD", "Location"),
    ("AH", "Regional/Primary Language"),
    ("AI", "Competitor Brands"),
]

HEADER_ROW_2 = [
    ("I", "Instagram"),
    ("J", "You Tube"),
    ("K", "Facebook"),
    ("L", "Linkedin"),
    ("M", "Snapchat"),
    ("AD", "Country"),
    ("AE", "State"),
    ("AF", "City"),
    ("AG", "Region"),
]

YELLOW_COLS = {"G", "H", "AA"}


def write_onboarding_workbook(
    output_path: Path,
    creators: List[CreatorRecord],
    proof_records: List[ProofRecord],
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    thin = Side(border_style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_font = Font(bold=True, size=10, color="111111")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    yellow_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
    best_fill = PatternFill(start_color="E8F5E9", end_color="E8F5E9", fill_type="solid")
    suspect_fill = PatternFill(start_color="FDECEA", end_color="FDECEA", fill_type="solid")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left_wrap = Alignment(horizontal="left", vertical="top", wrap_text=True)

    use_template = TEMPLATE_FILE.exists()
    if use_template:
        # Preserve a untouched backup copy of the original template once
        if not TEMPLATE_BACKUP.exists():
            shutil.copy2(TEMPLATE_FILE, TEMPLATE_BACKUP)
        wb = load_workbook(TEMPLATE_BACKUP)
        ws = wb["Sheet1"] if "Sheet1" in wb.sheetnames else wb.active
        # Clear any old data rows below row 2 while preserving headers & merges
        if ws.max_row >= 3:
            for r in range(3, ws.max_row + 1):
                for c_idx in range(1, 36):  # A..AI
                    ws.cell(row=r, column=c_idx).value = None
        # Extend existing native template dropdown validations down to row max(200, len+10)
        end_row = max(200, len(creators) + 10)
        for dv in ws.data_validations.dataValidation:
            sq = str(dv.sqref).strip()
            if sq.endswith("3") and ":" not in sq and sq[:-1].isalpha():
                col = sq[:-1]
                dv.sqref = f"{col}3:{col}{end_row}"
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = "Sheet1"

        # Row 1 headers
        for col_letter, title in HEADER_ROW_1:
            cell = ws[f"{col_letter}1"]
            cell.value = title
            cell.font = header_font
            cell.alignment = center
            cell.border = border
            cell.fill = yellow_fill if col_letter in YELLOW_COLS else white_fill

        # Row 2 sub-headers
        for col_letter, title in HEADER_ROW_2:
            cell = ws[f"{col_letter}2"]
            cell.value = title
            cell.font = header_font
            cell.alignment = center
            cell.border = border
            cell.fill = white_fill

        # Exact merges from Dermatouch template
        ws.merge_cells("I1:M1")
        ws.merge_cells("AD1:AG1")

        # Apply borders on merged regions
        for col_idx in range(9, 14):  # I..M
            ws.cell(row=1, column=col_idx).border = border
            ws.cell(row=1, column=col_idx).fill = white_fill
        for col_idx in range(30, 34):  # AD..AG
            ws.cell(row=1, column=col_idx).border = border
            ws.cell(row=1, column=col_idx).fill = white_fill

        # Dropdown validations
        dv_niche = DataValidation(type="list", formula1=f'"{",".join(ALLOWED_NICHES)}"', allow_blank=True)
        dv_tier = DataValidation(type="list", formula1='"Nano,Micro,Macro,Mega"', allow_blank=True)
        dv_plat = DataValidation(type="list", formula1='"Instagram,YouTube,Facebook,LinkedIn,Snapchat"', allow_blank=True)
        dv_prio = DataValidation(type="list", formula1='"High,Medium,Low"', allow_blank=True)
        dv_gender = DataValidation(type="list", formula1='"Male,Female,Other,Not found"', allow_blank=True)
        dv_lang = DataValidation(type="list", formula1='"Hindi,Gujarati,Marathi,English,Mixed,Not found"', allow_blank=True)
        for dv, rng in [
            (dv_niche, "E3:E500"),
            (dv_tier, "G3:G500"),
            (dv_plat, "H3:H500"),
            (dv_prio, "B3:B500"),
            (dv_gender, "F3:F500"),
            (dv_lang, "AH3:AH500"),
        ]:
            ws.add_data_validation(dv)
            dv.add(rng)

    # Populate creator rows starting at row 3
    for idx, c in enumerate(creators, start=3):
        remarks_parts = []
        if c.is_best_30:
            remarks_parts.append(f"[BEST 30] {c.best_30_reason}")
        if c.primary_followers is not None:
            remarks_parts.append(f"Followers: {c.primary_followers:,}")
        if c.avg_views_last_10 is not None:
            remarks_parts.append(f"Avg views (last 10): {c.avg_views_last_10:,}")
        if c.follower_quality_flag == "SUSPECT":
            remarks_parts.append(f"QUALITY FLAG: SUSPECT ({c.follower_quality_reason})")
        else:
            remarks_parts.append(f"Quality: {c.follower_quality_flag}")
        if c.language_source:
            remarks_parts.append(f"Lang method: {c.language_source}")
        remarks_text = " | ".join(remarks_parts)

        if c.competitor_mentions:
            comp_text = "\n".join(
                f"{m.brand} ({m.source_type}, {m.published_at or 'n/a'}): {m.video_url}"
                for m in c.competitor_mentions
            )
        else:
            comp_text = "None found (last 90 days)"

        row_values = {
            "A": c.date_checked,
            "B": c.priority,
            "C": c.full_name,
            "D": c.channel_name,
            "E": c.niche,
            "F": c.gender,
            "G": c.tier,
            "H": c.primary_platform,
            "I": c.profile_url("Instagram"),
            "J": c.profile_url("YouTube"),
            "K": c.profile_url("Facebook"),
            "L": c.profile_url("LinkedIn"),
            "M": c.profile_url("Snapchat"),
            "N": c.email,
            # Outreach columns O, Q..AA, AC intentionally left BLANK (not happened yet)
            "P": c.phone,
            "AB": remarks_text,
            "AD": c.country,
            "AE": c.state,
            "AF": c.city,
            "AG": c.region,
            "AH": c.language,
            "AI": comp_text,
        }
        for col_letter, val in row_values.items():
            cell = ws[f"{col_letter}{idx}"]
            cell.value = val
            cell.alignment = left_wrap
            cell.border = border
            if c.follower_quality_flag == "SUSPECT" and col_letter == "AB":
                cell.fill = suspect_fill
            elif c.is_best_30 and col_letter in {"B", "AB"}:
                cell.fill = best_fill

    # Sensible column widths
    widths = {
        "A": 12, "B": 10, "C": 20, "D": 24, "E": 16, "F": 11, "G": 14, "H": 16,
        "I": 30, "J": 30, "K": 26, "L": 26, "M": 26, "N": 26, "O": 10, "P": 16,
        "Q": 14, "R": 14, "S": 14, "T": 14, "U": 14, "V": 14, "W": 14, "X": 14,
        "Y": 14, "Z": 16, "AA": 16, "AB": 48, "AC": 18, "AD": 10, "AE": 16,
        "AF": 16, "AG": 12, "AH": 18, "AI": 48,
    }
    for col_letter, width in widths.items():
        ws.column_dimensions[col_letter].width = width
    ws.freeze_panes = "E3"
    ws.row_dimensions[1].height = 24
    ws.row_dimensions[2].height = 20

    # Second tab: Proof (exact 5 columns required by PDF)
    if "Proof" in wb.sheetnames:
        del wb["Proof"]
    ws_proof = wb.create_sheet(title="Proof")
    proof_headers = ["creator", "field", "value", "source link", "date checked"]
    proof_header_fill = PatternFill(start_color="DCE6F1", end_color="DCE6F1", fill_type="solid")
    for col_idx, h in enumerate(proof_headers, start=1):
        cell = ws_proof.cell(row=1, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = proof_header_fill
        cell.alignment = center
        cell.border = border

    for r_idx, pr in enumerate(proof_records, start=2):
        vals = [pr.creator, pr.field, pr.value, pr.source_link, pr.date_checked]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws_proof.cell(row=r_idx, column=c_idx, value=val)
            cell.alignment = left_wrap
            cell.border = border

    for idx, w in enumerate([26, 26, 48, 48, 14], start=1):
        ws_proof.column_dimensions[get_column_letter(idx)].width = w
    ws_proof.freeze_panes = "A2"

    wb.save(output_path)
    return output_path
