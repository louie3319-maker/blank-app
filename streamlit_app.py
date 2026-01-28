import re
import textwrap
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from pathlib import Path
import streamlit as st
import pandas as pd
# Headless-safe backend for cloud environments
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
from fpdf import FPDF
# -----------------------------
# Page configuration
# -----------------------------
st.set_page_config(
    page_title="Form 1065 Estimator",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)
# -----------------------------
# Clean Professional UI Styling
# -----------------------------
st.markdown("""
<style>
/* Layout */
.block-container { padding-top: 1.1rem; padding-bottom: 2rem; }
[data-testid="stSidebar"] { border-right: 1px solid rgba(49,51,63,0.10); }
/* Typography */
h1, h2, h3 { letter-spacing: -0.02em; }
.main-header {
    font-size: 2.15rem;
    font-weight: 800;
    text-align: left;
    margin: 0.15rem 0 0.10rem 0;
}
.subheader {
    color:#6b7280;
    margin: 0 0 0.85rem 0;
    font-size: 0.98rem;
}
/* Cards */
.card {
    border: 1px solid rgba(49,51,63,0.12);
    border-radius: 14px;
    padding: 16px 18px;
    background: rgba(255,255,255,0.72);
    margin-bottom: 14px;
}
.card-tight {
    border: 1px solid rgba(49,51,63,0.12);
    border-radius: 14px;
    padding: 12px 14px;
    background: rgba(255,255,255,0.72);
    margin-bottom: 12px;
}
/* Metrics – tile feel */
div[data-testid="metric-container"] {
    border: 1px solid rgba(49,51,63,0.10);
    border-radius: 14px;
    padding: 12px 14px;
    background: rgba(255,255,255,0.60);
}
/* Buttons */
.stButton>button, .stDownloadButton>button {
    border-radius: 12px !important;
    padding: 0.70rem 1rem !important;
}
/* Tabs */
button[data-baseweb="tab"] { font-weight: 600; }
/* Dataframe */
[data-testid="stDataFrame"] {
    border: 1px solid rgba(49,51,63,0.10);
    border-radius: 14px;
    overflow: hidden;
}
/* Remove decorative separators */
hr { display: none !important; }
div[data-testid="stDecoration"] { display: none !important; }
div[data-testid="stHeaderDecoration"] { display: none !important; }
div[data-testid="stHeadingDecoration"] { display: none !important; }
.stHeadingDecoration { display: none !important; }
h1 > div[data-testid="stDecoration"],
h2 > div[data-testid="stDecoration"],
h3 > div[data-testid="stDecoration"] { display: none !important; }
</style>
""", unsafe_allow_html=True)     
# -----------------------------
# Data models
# -----------------------------
@dataclass
class Task:
    name: str
    base_hours: float
    staff_level: str
    quantity_based: bool = False
    complexity_scaled: bool = False
    description: str = ""
    def calculate_hours(self, quantity: int = 1, complexity_mult: float = 1.0) -> float:
        hours = float(self.base_hours)
        if self.quantity_based:
            hours *= int(quantity)
        if self.complexity_scaled:
            hours *= float(complexity_mult)
        return float(hours)
@dataclass
class AddOn:
    name: str
    base_hours: float
    staff_level: str
    quantity_based: bool = False
    description: str = ""
    category: str = "Other"
    def calculate_hours(self, quantity: int = 1) -> float:
        if self.quantity_based:
            return float(self.base_hours) * int(quantity)
        return float(self.base_hours)
# -----------------------------
# Session state initialization
# -----------------------------
if "config" not in st.session_state:
    st.session_state.config = {
        "rates": {
            "Associate / Staff": 75.0,
            "Senior": 110.0,
            "Manager": 150.0,
            "Partner": 250.0
        },
        "target_margin": 0.35,
        "complexity_multipliers": {
            "Low": 0.8,
            "Medium": 1.0,
            "High": 1.3
        }
    }
if "tasks" not in st.session_state:
    st.session_state.tasks = [
        Task("Engagement setup / planning", 2.0, "Manager", False, False),
        Task("Client data intake & admin", 4.0, "Associate / Staff", False, True),
        Task("Book-to-tax reconciliation", 8.0, "Senior", False, True),
        Task("Federal Form 1065 prep", 12.0, "Senior", False, True),
        Task("K-1 preparation", 1.5, "Senior", True, True),
        Task("State return preparation", 4.0, "Senior", True, True),
        Task("Internal meetings / status check-ins", 3.0, "Manager", False, False),
        Task("Manager review", 6.0, "Manager", False, True),
        Task("Partner review", 3.0, "Partner", False, True),
        Task("E-file / delivery / wrap-up", 2.0, "Associate / Staff", False, False),
    ]
if "add_ons" not in st.session_state:
    st.session_state.add_ons = [
        AddOn("Extension filing", 1.0, "Associate / Staff", False, category="Compliance"),
        AddOn("Additional state return(s)", 4.0, "Senior", True, category="Multi-state"),
        AddOn("Amended return", 10.0, "Senior", False, category="Compliance"),
        AddOn("Special allocations / complex capital accounts", 8.0, "Manager", False, category="Complexity"),
        AddOn("Foreign reporting package", 6.0, "Senior", False, category="International"),
        AddOn("Notice response / correspondence", 4.0, "Manager", False, category="Controversy"),
        AddOn("Partner buy/sell transaction analysis", 10.0, "Manager", False, category="Transactions"),
        AddOn("Book cleanup / TB tie-out assistance", 12.0, "Senior", False, category="Clean-up"),
    ]
# -----------------------------
# Utilities
# -----------------------------
def sanitize_filename_component(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return "Client"
    cleaned = re.sub(r"[^A-Za-z0-9_\-]+", "_", text)
    return cleaned.strip("_") or "Client"
def money(x: float) -> str:
    return f"${x:,.2f}"
def hours_fmt(x: float) -> str:
    return f"{x:.1f}"
def safe_pdf_bytes(pdf: FPDF) -> bytes:
    out = pdf.output(dest="S")
    if isinstance(out, (bytes, bytearray)):
        return bytes(out)
    return out.encode("latin-1", errors="replace")
def fig_to_png_bytes(fig) -> bytes:
    buf = BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    buf.seek(0)
    return buf.getvalue()
def _currency_axis(x, pos):
    return f"${x:,.0f}"
def _wrap_label(s: str, width: int = 30) -> str:
    return "\n".join(textwrap.wrap(s, width=width)) if s else s
# ✅ PDF Unicode-safe sanitizer (fixes your error)
def pdf_safe_text(s: str) -> str:
    """
    FPDF built-in fonts (Helvetica) are NOT Unicode.
    Convert common Unicode punctuation/bullets to ASCII equivalents and
    strip any remaining unsupported characters.
    """
    if s is None:
        return ""
    replacements = {
        "•": "- ",
        "–": "-",
        "—": "-",
        "−": "-",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "…": "...",
        "\u00a0": " ",   # non-breaking space
    }
    for k, v in replacements.items():
        s = s.replace(k, v)
    return s.encode("latin-1", errors="ignore").decode("latin-1")
# -----------------------------
# Core calculations
# -----------------------------
def calculate_estimate(client_name: str, num_k1s: int, num_states: int, complexity: str, selected_addons: dict):
    config = st.session_state.config
    tasks = st.session_state.tasks
    add_ons = st.session_state.add_ons
    num_k1s = int(num_k1s)
    num_states = int(num_states)
    complexity_mult = float(config["complexity_multipliers"][complexity])
    task_details = []
    total_cost = 0.0
    cost_by_level = {level: 0.0 for level in config["rates"].keys()}
    cost_by_task = {}
    # Base Tasks
    for task in tasks:
        quantity = 1
        if task.name == "K-1 preparation":
            quantity = num_k1s
        elif task.name == "State return preparation":
            quantity = num_states
        hrs = task.calculate_hours(quantity=quantity, complexity_mult=complexity_mult)
        rate = float(config["rates"][task.staff_level])
        cost = hrs * rate
        task_details.append({
            "name": task.name,
            "staff_level": task.staff_level,
            "hours": hrs,
            "rate": rate,
            "cost": cost,
            "type": "Base Task"
        })
        total_cost += cost
        cost_by_level[task.staff_level] += cost
        cost_by_task[task.name] = cost
    # Add-Ons
    for addon_name, quantity in selected_addons.items():
        q = int(quantity)
        if q <= 0:
            continue
        addon = next((a for a in add_ons if a.name == addon_name), None)
        if not addon:
            continue
        hrs = addon.calculate_hours(quantity=q)
        rate = float(config["rates"][addon.staff_level])
        cost = hrs * rate
        task_details.append({
            "name": addon.name,
            "staff_level": addon.staff_level,
            "hours": hrs,
            "rate": rate,
            "cost": cost,
            "type": "Add-On"
        })
        total_cost += cost
        cost_by_level[addon.staff_level] += cost
        cost_by_task[addon.name] = cost
    # Pricing
    margin = float(config["target_margin"])
    margin = max(0.0, min(margin, 0.95))
    client_fee = total_cost / (1 - margin) if margin < 1.0 else total_cost
    profit = client_fee - total_cost
    return {
        "client_name": client_name,
        "num_k1s": num_k1s,
        "num_states": num_states,
        "complexity": complexity,
        "complexity_mult": complexity_mult,
        "task_details": task_details,
        "total_cost": total_cost,
        "client_fee": client_fee,
        "profit": profit,
        "margin": margin,
        "cost_by_level": cost_by_level,
        "cost_by_task": cost_by_task
    }
# -----------------------------
# Professional Charts
# -----------------------------
def create_charts(estimate):
    charts = {}
    fmt = FuncFormatter(_currency_axis)
    plt.rcParams.update({
        "font.size": 9,
        "axes.titlesize": 11,
        "axes.titleweight": "bold",
        "axes.labelsize": 9,
        "axes.edgecolor": "0.80",
        "axes.linewidth": 0.8,
        "grid.color": "0.90",
        "grid.linewidth": 0.8,
        "xtick.color": "0.35",
        "ytick.color": "0.35",
    })
    # 1) Cost by Staff Level (horizontal)
    fig1, ax1 = plt.subplots(figsize=(6.2, 3.4))
    levels_all = list(estimate["cost_by_level"].keys())
    costs_all = [estimate["cost_by_level"][lvl] for lvl in levels_all]
    levels = [lvl for lvl, c in zip(levels_all, costs_all) if c > 0]
    costs = [c for c in costs_all if c > 0]
    if costs:
        ax1.barh(levels, costs)
        ax1.set_title("Cost by Staff Level")
        ax1.set_xlabel("Cost")
        ax1.xaxis.set_major_formatter(fmt)
        ax1.grid(axis="x", alpha=1.0)
        ax1.set_axisbelow(True)
        max_cost = max(costs)
        pad = max_cost * 0.01 if max_cost else 0
        for i, v in enumerate(costs):
            ax1.text(v + pad, i, f"${v:,.0f}", va="center", fontsize=9, color="0.20")
        ax1.spines["top"].set_visible(False)
        ax1.spines["right"].set_visible(False)
    fig1.tight_layout()
    charts["by_level"] = fig1
    # 2) Cost vs Profit
    fig2, ax2 = plt.subplots(figsize=(6.2, 3.4))
    categories = ["Internal Cost", "Profit"]
    values = [estimate["total_cost"], estimate["profit"]]
    ax2.bar(categories, values)
    ax2.set_title("Cost vs Profit")
    ax2.set_ylabel("Amount")
    ax2.yaxis.set_major_formatter(fmt)
    ax2.grid(axis="y", alpha=1.0)
    ax2.set_axisbelow(True)
    ymax = max(values) if values else 0
    pad = ymax * 0.02 if ymax else 0
    for i, v in enumerate(values):
        ax2.text(i, v + pad, f"${v:,.0f}", ha="center", va="bottom", fontsize=9, color="0.20")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    fig2.tight_layout()
    charts["cost_profit"] = fig2
    # 3) Top Tasks by Cost
    fig3, ax3 = plt.subplots(figsize=(7.2, 3.8))
    sorted_tasks = sorted(estimate["cost_by_task"].items(), key=lambda x: x[1], reverse=True)[:10]
    if sorted_tasks:
        names = [_wrap_label(t[0], width=28) for t in sorted_tasks]
        vals = [t[1] for t in sorted_tasks]
        ax3.barh(names, vals)
        ax3.set_title("Top Tasks by Cost")
        ax3.set_xlabel("Cost")
        ax3.xaxis.set_major_formatter(fmt)
        ax3.grid(axis="x", alpha=1.0)
        ax3.set_axisbelow(True)
        ax3.invert_yaxis()
        max_v = max(vals) if vals else 0
        pad = max_v * 0.01 if max_v else 0
        for i, v in enumerate(vals):
            ax3.text(v + pad, i, f"${v:,.0f}", va="center", fontsize=9, color="0.20")
        ax3.spines["top"].set_visible(False)
        ax3.spines["right"].set_visible(False)
    fig3.tight_layout()
    charts["by_task"] = fig3
    return charts
# PDF Generator Report
def generate_pdf(estimate, charts, firm_name: str = "JIN Partners, LLP") -> bytes:
    """
    Goal:
      - Put as much as possible on page 1.
      - If add-ons make Task Breakdown longer and the final chart won't fit, move ONLY the final chart to page 2.
      - Fix subtotals row so it never overlaps/jumbles.
      - Never stretch charts (preserve aspect ratio) and center them.
    Layout:
      Page 1:
        header + client summary + metric tiles + two overview charts
        then Task Breakdown table (if it fits)
        then Top Cost Drivers (if it fits)
      Page 2+:
        Only used if needed:
          - if table doesn't fit page 1, continue table
          - if final chart doesn't fit after table, move it to page 2
    """
    # ---------------- helpers ----------------
    def _set_fill_gray(pdf, g: int):
        pdf.set_fill_color(g, g, g)
    def _set_text_gray(pdf, g: int):
        pdf.set_text_color(g, g, g)
    def _content_w(pdf):
        return pdf.w - pdf.l_margin - pdf.r_margin
    def _bottom_limit(pdf):
        return pdf.h - pdf.b_margin
    def _hr(pdf, y_gap: float = 1.4):
        pdf.ln(y_gap)
        x1 = pdf.l_margin
        x2 = pdf.w - pdf.r_margin
        y = pdf.get_y()
        pdf.set_draw_color(220, 220, 220)
        pdf.line(x1, y, x2, y)
        pdf.ln(2.2)
    def _section_title(pdf, title: str, space_before: float = 0.0):
        if space_before:
            pdf.ln(space_before)
        pdf.set_font("Helvetica", "B", 11)
        _set_text_gray(pdf, 25)
        pdf.cell(0, 6.0, pdf_safe_text(title), ln=1)
        _set_text_gray(pdf, 0)
    def _metric_tile(pdf, label: str, value: str, w: float, h: float = 11.0):
        _set_fill_gray(pdf, 245)
        pdf.set_draw_color(225, 225, 225)
        x = pdf.get_x()
        y = pdf.get_y()
        pdf.rect(x, y, w, h, style="FD")
        pdf.set_xy(x + 2.0, y + 1.6)
        _set_text_gray(pdf, 95)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(w - 4.0, 3.8, pdf_safe_text(label), ln=2)
        pdf.set_x(x + 2.0)
        _set_text_gray(pdf, 15)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(w - 4.0, 5.6, pdf_safe_text(value), ln=0)
        pdf.set_xy(x + w, y)
    def _add_header(pdf):
        _set_fill_gray(pdf, 30)
        pdf.set_draw_color(30, 30, 30)
        pdf.rect(0, 0, pdf.w, 20, style="F")
        pdf.set_xy(pdf.l_margin, 6.2)
        pdf.set_font("Helvetica", "B", 13)
        pdf.set_text_color(255, 255, 255)
        pdf.cell(0, 6, pdf_safe_text(firm_name), ln=0)
        pdf.set_xy(pdf.l_margin, 12.5)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(225, 225, 225)
        pdf.cell(0, 5, pdf_safe_text("Form 1065 Engagement Estimate (Internal)"), ln=0)
        pdf.set_xy(pdf.w - pdf.r_margin - 60, 6.5)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(235, 235, 235)
        pdf.cell(60, 5, pdf_safe_text(datetime.now().strftime("%b %d, %Y")), ln=0, align="R")
        pdf.set_text_color(0, 0, 0)
        pdf.set_xy(pdf.l_margin, 24)
    def _place_chart(pdf, fig, x, y, w, h=None, center=False):
        """
        No distortion: never pass both w & h to pdf.image.
        Fit within (w, h) by shrinking width if height is limiting.
        """
        tmp_dir = Path(".streamlit_tmp")
        tmp_dir.mkdir(exist_ok=True)
        key = f"chart_{abs(hash((x, y, w, h, center, id(fig))))}"
        tmp_path = tmp_dir / f"{key}.png"
        tmp_path.write_bytes(fig_to_png_bytes(fig))
        try:
            from PIL import Image
            with Image.open(tmp_path) as im:
                px_w, px_h = im.size
            aspect = (px_w / px_h) if px_h else 1.0
            target_w = float(w)
            target_h = float(h) if h is not None else None
            if target_h is None:
                draw_w = target_w
            else:
                draw_w_by_h = target_h * aspect
                draw_w = min(target_w, draw_w_by_h)
            draw_x = x + (target_w - draw_w) / 2.0 if center else x
            pdf.image(str(tmp_path), x=draw_x, y=y, w=draw_w)
        except Exception:
            pdf.image(str(tmp_path), x=x, y=y, w=w)
    def _two_col_rows(pdf, left_rows, right_rows, left_x, right_x, y0, row_h=5.0):
        rows = max(len(left_rows), len(right_rows))
        k_w_left = 34
        k_w_right = 40
        for i in range(rows):
            y = y0 + i * row_h
            if i < len(left_rows):
                k, v = left_rows[i]
                pdf.set_xy(left_x, y)
                pdf.set_font("Helvetica", "", 9)
                _set_text_gray(pdf, 105)
                pdf.cell(k_w_left, row_h, pdf_safe_text(k), ln=0)
                pdf.set_font("Helvetica", "B", 9)
                _set_text_gray(pdf, 15)
                pdf.cell(0, row_h, pdf_safe_text(v), ln=0)
            if i < len(right_rows):
                k, v = right_rows[i]
                pdf.set_xy(right_x, y)
                pdf.set_font("Helvetica", "", 9)
                _set_text_gray(pdf, 105)
                pdf.cell(k_w_right, row_h, pdf_safe_text(k), ln=0)
                pdf.set_font("Helvetica", "B", 9)
                _set_text_gray(pdf, 15)
                pdf.cell(0, row_h, pdf_safe_text(v), ln=0)
        _set_text_gray(pdf, 0)
        pdf.set_y(y0 + rows * row_h + 1.2)
    # ---------------- data ----------------
    df = pd.DataFrame(estimate["task_details"]).copy()
    if not df.empty:
        df["hours"] = df["hours"].astype(float)
        df["rate"] = df["rate"].astype(float)
        df["cost"] = df["cost"].astype(float)
        df["__grp"] = df["type"].map({"Base Task": 0, "Add-On": 1}).fillna(9).astype(int)
        df = df.sort_values(["__grp", "cost"], ascending=[True, False]).drop(columns=["__grp"])
    base_total = float(df.loc[df["type"] == "Base Task", "cost"].sum()) if not df.empty else 0.0
    addon_total = float(df.loc[df["type"] == "Add-On", "cost"].sum()) if not df.empty else 0.0
    # ---------------- pdf init ----------------
    pdf = FPDF(orientation="P", unit="mm", format="Letter")
    pdf.set_auto_page_break(auto=True, margin=10)
    pdf.set_left_margin(10)
    pdf.set_right_margin(10)
    # =========================
    # PAGE 1: header + summary + overview charts
    # =========================
    pdf.add_page()
    _add_header(pdf)
    cw = _content_w(pdf)
    client = (estimate.get("client_name") or "Client").strip()
    pdf.set_font("Helvetica", "B", 12)
    _set_text_gray(pdf, 15)
    pdf.cell(0, 6.2, pdf_safe_text(client), ln=1)
    _set_text_gray(pdf, 0)
    left_x = pdf.l_margin
    right_x = pdf.l_margin + cw * 0.54
    y0 = pdf.get_y() + 0.6
    left_rows = [
        ("K-1s:", str(int(estimate.get("num_k1s", 0)))),
        ("States:", str(int(estimate.get("num_states", 0)))),
        ("Complexity:", f"{estimate.get('complexity','Medium')} (x{float(estimate.get('complexity_mult',1.0)):.1f})"),
    ]
    right_rows = [
        ("Target margin:", f"{float(estimate.get('margin',0))*100:.1f}%"),
        ("Base / add-ons:", f"{money(base_total)} / {money(addon_total)}"),
    ]
    _two_col_rows(pdf, left_rows, right_rows, left_x, right_x, y0, row_h=5.0)
    gap = 2.0
    tile_w = (cw - 3 * gap) / 4
    pdf.set_xy(pdf.l_margin, pdf.get_y() + 0.4)
    _metric_tile(pdf, "Internal cost", money(float(estimate.get("total_cost", 0.0))), tile_w)
    pdf.set_x(pdf.get_x() + gap)
    _metric_tile(pdf, "Client fee", money(float(estimate.get("client_fee", 0.0))), tile_w)
    pdf.set_x(pdf.get_x() + gap)
    _metric_tile(pdf, "Expected profit", money(float(estimate.get("profit", 0.0))), tile_w)
    pdf.set_x(pdf.get_x() + gap)
    _metric_tile(pdf, "Profit margin", f"{float(estimate.get('margin',0))*100:.1f}%", tile_w)
    pdf.ln(12.5)
    _hr(pdf, y_gap=1.2)
    _section_title(pdf, "Cost Overview")
    chart_top_y = pdf.get_y() + 0.6
    box_gap = 6.0
    box_w = (cw - box_gap) / 2
    box_h = 64
    _place_chart(pdf, charts["by_level"], x=pdf.l_margin, y=chart_top_y, w=box_w, h=box_h, center=True)
    _place_chart(pdf, charts["cost_profit"], x=pdf.l_margin + box_w + box_gap, y=chart_top_y, w=box_w, h=box_h, center=True)
    # Where table starts on page 1
    pdf.set_y(chart_top_y + box_h + 4)
    # ---------------- Table config ----------------
    col_task = cw * 0.40
    col_type = cw * 0.12
    col_lvl  = cw * 0.18
    col_hrs  = cw * 0.08
    col_rate = cw * 0.10
    col_cost = cw * 0.12
    header_h = 6.0
    row_h = 5.0
    def _draw_table_header():
        _section_title(pdf, "Task Breakdown", space_before=0.2)
        pdf.set_font("Helvetica", "B", 8.3)
        _set_fill_gray(pdf, 242)
        pdf.set_draw_color(220, 220, 220)
        pdf.cell(col_task, header_h, pdf_safe_text("Task"), border=1, fill=True)
        pdf.cell(col_type, header_h, pdf_safe_text("Type"), border=1, fill=True)
        pdf.cell(col_lvl,  header_h, pdf_safe_text("Level"), border=1, fill=True)
        pdf.cell(col_hrs,  header_h, pdf_safe_text("Hrs"), border=1, fill=True, align="R")
        pdf.cell(col_rate, header_h, pdf_safe_text("Rate"), border=1, fill=True, align="R")
        pdf.cell(col_cost, header_h, pdf_safe_text("Cost"), border=1, fill=True, align="R")
        pdf.ln()
        pdf.set_font("Helvetica", "", 8)
    def _draw_subtotals_row():
        """
        FIX: clean subtotals row (no jumbled overlap).
        Use merged left cell + one right cost cell.
        """
        pdf.set_font("Helvetica", "B", 8.3)
        _set_fill_gray(pdf, 242)
        pdf.set_draw_color(220, 220, 220)
        left_merge = col_task + col_type + col_lvl + col_hrs + col_rate
        pdf.cell(left_merge, header_h, pdf_safe_text("Subtotals (Base / Add-ons)"), border=1, fill=True)
        val = f"{money(base_total)} / {money(addon_total)}"
        pdf.cell(col_cost, header_h, pdf_safe_text(val), border=1, fill=True, align="R")
        pdf.ln(5)
    # ---------------- Placement logic ----------------
    has_bottom_chart = "by_task" in charts
    # How much vertical space the chart needs to look good (title + padding + chart)
    min_chart_h = 70.0
    chart_title_h = 6.0
    chart_pad = 2.0
    chart_block_needed = (chart_title_h + chart_pad + min_chart_h) if has_bottom_chart else 0.0
    # How tall is the entire table?
    table_header_block = (6.0 + header_h)  # section title + table header
    table_rows_h = len(df) * row_h
    subtotals_block = header_h + 5.0
    table_total_h = table_header_block + table_rows_h + subtotals_block
    # Available space on page 1 from current Y
    y_start = pdf.get_y()
    avail_page1 = _bottom_limit(pdf) - y_start
    # Decide where to put chart:
    # 1) Try: table + chart on page 1
    # 2) Else: table on page 1, chart on page 2
    # 3) If table doesn't fit page 1, paginate table to page 2+ and then chart after (or new page if needed)
    want_chart_on_page1 = False
    if has_bottom_chart and (table_total_h + chart_block_needed <= avail_page1):
        want_chart_on_page1 = True
    # ---------------- Render table ----------------
    # If the full table fits on page 1 (regardless of chart), keep it there.
    table_fits_page1 = (table_total_h <= avail_page1) if len(df) > 0 else True
    def _render_table_rows_with_pagination(reserve_after: float):
        """
        Render table with page-break support.
        reserve_after: keep this much empty space on the current page (e.g., for the chart block).
        """
        _draw_table_header()
        zebra = False
        for _, r in df.iterrows():
            if pdf.get_y() + row_h > _bottom_limit(pdf) - reserve_after:
                pdf.add_page()
                _add_header(pdf)
                _draw_table_header()
            zebra = not zebra
            _set_fill_gray(pdf, 250 if zebra else 255)
            pdf.set_draw_color(235, 235, 235)
            task = pdf_safe_text(str(r["name"]))
            if len(task) > 48:
                task = pdf_safe_text(task[:47] + "...")
            ttype = pdf_safe_text(str(r["type"]).replace("Base Task", "Base").replace("Add-On", "Add-on"))
            lvl = pdf_safe_text(str(r["staff_level"]))
            hrs = float(r["hours"])
            rate = float(r["rate"])
            cost = float(r["cost"])
            pdf.cell(col_task, row_h, task, border=1, fill=True)
            pdf.cell(col_type, row_h, ttype, border=1, fill=True)
            pdf.cell(col_lvl,  row_h, lvl, border=1, fill=True)
            pdf.cell(col_hrs,  row_h, pdf_safe_text(hours_fmt(hrs)), border=1, fill=True, align="R")
            pdf.cell(col_rate, row_h, pdf_safe_text(f"${rate:,.0f}"), border=1, fill=True, align="R")
            pdf.cell(col_cost, row_h, pdf_safe_text(f"${cost:,.0f}"), border=1, fill=True, align="R")
            pdf.ln()
        # Subtotals row page-break safe
        if pdf.get_y() + (header_h + 5.0) > _bottom_limit(pdf) - reserve_after:
            pdf.add_page()
            _add_header(pdf)
            _draw_table_header()
        _draw_subtotals_row()
    if len(df) > 0:
        if table_fits_page1:
            # Render on page 1.
            reserve = chart_block_needed if want_chart_on_page1 else 0.0
            _render_table_rows_with_pagination(reserve_after=reserve)
        else:
            # Table doesn't fit page 1 -> start it on page 2
            pdf.add_page()
            _add_header(pdf)
            _render_table_rows_with_pagination(reserve_after=0.0)
    # ---------------- Render bottom chart ----------------
    if has_bottom_chart:
        if want_chart_on_page1:
            _section_title(pdf, "Top Cost Drivers", space_before=0.2)
            y = pdf.get_y() + 0.8
            avail_h = max(min_chart_h, _bottom_limit(pdf) - y)
            _place_chart(pdf, charts["by_task"], x=pdf.l_margin, y=y, w=cw, h=avail_h, center=True)
        else:
            # Move ONLY the last chart to page 2 (or next page if already on page 2+)
            pdf.add_page()
            _add_header(pdf)
            _section_title(pdf, "Top Cost Drivers", space_before=0.2)
            y = pdf.get_y() + 0.8
            avail_h = max(min_chart_h, _bottom_limit(pdf) - y)
            _place_chart(pdf, charts["by_task"], x=pdf.l_margin, y=y, w=cw, h=avail_h, center=True)
    return safe_pdf_bytes(pdf)
# -----------------------------
# Client Proposal Letter PDF
def _break_long_words(s: str, chunk: int = 35) -> str:
    if not s:
        return ""
    parts = s.split(" ")
    fixed = []
    for p in parts:
        if len(p) > chunk:
            fixed.append(" ".join([p[i:i+chunk] for i in range(0, len(p), chunk)]))
        else:
            fixed.append(p)
    return " ".join(fixed)
def generate_client_proposal_letter_pdf(
    estimate: dict,
    firm_name: str,
    preparer_name: str,
    preparer_title: str,
    preparer_email: str,
    assumptions=None,
    exclusions=None,
    next_steps=None,
) -> bytes:
    """
    One-page, client-ready proposal letter with a cleaner layout.
    Notes:
      - hard one-page layout (auto page breaks disabled)
      - fee callout box
      - compact 2-column bullet sections
    """
    # ---------- defaults ----------
    assumptions = assumptions or [
        "Client will provide complete and accurate accounting records, trial balance, and supporting schedules.",
        "Scope is limited to the Form 1065 return, K-1s, and selected add-ons.",
        "Estimate assumes timely responses to information requests and standard processing timelines.",
    ]
    exclusions = exclusions or [
        "Bookkeeping, CFO services, and audit/review/compilation services are not included unless separately scoped.",
        "Tax authority representation is not included unless added separately.",
    ]
    next_steps = next_steps or [
        "Confirm scope and add-ons included in this proposal.",
        "Provide organizers, prior-year return(s), and current-year trial balance/source data.",
        "We will provide an engagement letter for signature to begin work.",
    ]
    # ---------- helpers ----------
    def cw(pdf: FPDF) -> float:
        return pdf.w - pdf.l_margin - pdf.r_margin
    def bottom(pdf: FPDF) -> float:
        return pdf.h - pdf.b_margin
    def set_text_gray(pdf: FPDF, g: int):
        pdf.set_text_color(g, g, g)
    def header_bar(pdf: FPDF):
        # dark top band
        pdf.set_fill_color(30, 30, 30)
        pdf.rect(0, 0, pdf.w, 18, style="F")
        pdf.set_xy(pdf.l_margin, 5.2)
        pdf.set_font("Helvetica", "B", 13)
        pdf.set_text_color(255, 255, 255)
        pdf.cell(0, 6, pdf_safe_text(firm_name), ln=0)
        pdf.set_xy(pdf.w - pdf.r_margin - 60, 5.2)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(230, 230, 230)
        pdf.cell(60, 6, pdf_safe_text(datetime.now().strftime("%B %d, %Y")), ln=0, align="R")
        # subline under bar
        pdf.set_xy(pdf.l_margin, 18.8)
        pdf.set_text_color(90, 90, 90)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 5, pdf_safe_text("Tax | Advisory | Compliance"), ln=1)
        pdf.set_text_color(0, 0, 0)
    def line(pdf: FPDF, text: str, h: float = 5.2, bold: bool = False, color_gray: int | None = None):
        pdf.set_x(pdf.l_margin)
        if color_gray is not None:
            set_text_gray(pdf, color_gray)
        pdf.set_font("Helvetica", "B" if bold else "", pdf.font_size_pt)
        pdf.cell(cw(pdf), h, pdf_safe_text(_break_long_words(text)), ln=1)
        if color_gray is not None:
            set_text_gray(pdf, 0)
    def paragraph(pdf: FPDF, text: str, line_h: float = 4.8, color_gray: int | None = None):
        if color_gray is not None:
            set_text_gray(pdf, color_gray)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(cw(pdf), line_h, pdf_safe_text(_break_long_words(text)))
        if color_gray is not None:
            set_text_gray(pdf, 0)
    def hr(pdf: FPDF, y_gap: float = 1.5):
        pdf.ln(y_gap)
        pdf.set_draw_color(220, 220, 220)
        y = pdf.get_y()
        pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
        pdf.ln(2.0)
    def fee_box(pdf: FPDF, fee_value: str, subtitle: str):
        box_h = 18
        x = pdf.l_margin
        y = pdf.get_y()
        w = cw(pdf)
        # light box
        pdf.set_fill_color(245, 245, 245)
        pdf.set_draw_color(225, 225, 225)
        pdf.rect(x, y, w, box_h, style="FD")
        # left label
        pdf.set_xy(x + 3, y + 3.0)
        set_text_gray(pdf, 95)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(w * 0.45, 4.6, pdf_safe_text("Estimated professional fee"), ln=2)
        # big fee
        set_text_gray(pdf, 15)
        pdf.set_font("Helvetica", "B", 16)
        pdf.set_x(x + 3)
        pdf.cell(w * 0.45, 7.0, pdf_safe_text(fee_value), ln=0)
        # right-side note
        pdf.set_xy(x + w * 0.52, y + 3.0)
        set_text_gray(pdf, 60)
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(w * 0.46, 4.6, pdf_safe_text(subtitle))
        set_text_gray(pdf, 0)
        pdf.set_y(y + box_h + 4)
    def section_title(pdf: FPDF, title: str):
        pdf.set_font("Helvetica", "B", 10.5)
        set_text_gray(pdf, 25)
        pdf.cell(0, 5.4, pdf_safe_text(title), ln=1)
        set_text_gray(pdf, 0)
    def bullets_two_col(pdf: FPDF, items: list[str], col_gap: float = 6.0, line_h: float = 4.6):
        """
        Render bullets in two columns (compact).
        Assumes items are short-ish (we keep them that way for 1-page).
        """
        if not items:
            return
        w_total = cw(pdf)
        col_w = (w_total - col_gap) / 2
        x_left = pdf.l_margin
        x_right = pdf.l_margin + col_w + col_gap
        y_start = pdf.get_y()
        pdf.set_font("Helvetica", "", 9)
        set_text_gray(pdf, 35)
        # split items into two balanced columns
        half = (len(items) + 1) // 2
        left_items = items[:half]
        right_items = items[half:]
        def draw_col(x0: float, y0: float, col_items: list[str]) -> float:
            y = y0
            for s in col_items:
                pdf.set_xy(x0, y)
                # bullet
                pdf.cell(3.2, line_h, pdf_safe_text("-"), ln=0)
                # text (wrap within col width)
                pdf.set_xy(x0 + 3.2, y)
                txt = pdf_safe_text(_break_long_words(s))
                pdf.multi_cell(col_w - 3.2, line_h, txt)
                y = pdf.get_y()
            return y
        y_left_end = draw_col(x_left, y_start, left_items)
        y_right_end = draw_col(x_right, y_start, right_items)
        # move cursor to below whichever column is longer
        pdf.set_y(max(y_left_end, y_right_end) + 1.0)
        set_text_gray(pdf, 0)
    # ---------- build pdf ----------
    pdf = FPDF(orientation="P", unit="mm", format="Letter")
    # HARD 1-PAGE: disable auto page breaks, set margins for better density
    pdf.set_auto_page_break(auto=False)
    pdf.set_left_margin(16)
    pdf.set_right_margin(16)
    pdf.set_top_margin(14)
    pdf.set_auto_page_break(auto=False, margin=14)
    pdf.add_page()
    header_bar(pdf)
    client = (estimate.get("client_name") or "").strip() or "Client"
    k1s = int(estimate.get("num_k1s", 0))
    states = int(estimate.get("num_states", 0))
    complexity = estimate.get("complexity", "Medium")
    mult = float(estimate.get("complexity_mult", 1.0))
    fee = float(estimate.get("client_fee", 0.0))
    pdf.set_y(28)
    # Client block (compact)
    pdf.set_font("Helvetica", "B", 11)
    line(pdf, client, h=5.2, bold=True, color_gray=15)
    pdf.set_font("Helvetica", "", 9.5)
    line(pdf, "Attn: Managing Partner / Tax Contact", h=4.8, color_gray=70)
    pdf.ln(1.5)
    pdf.set_font("Helvetica", "B", 10.5)
    line(pdf, "Re: Proposal for Form 1065 Partnership Tax Services", h=5.0, bold=True, color_gray=20)
    pdf.ln(1.0)
    pdf.set_font("Helvetica", "", 9.5)
    paragraph(
        pdf,
        f"Thank you for the opportunity to support {client} with partnership tax compliance. "
        "Below is our proposed scope and estimated fee.",
        line_h=4.8,
        color_gray=20
    )
    hr(pdf, y_gap=1.2)
    # Fee callout
    fee_box(
        pdf,
        fee_value=money(fee),
        subtitle="This estimate is based on the information currently available and may be adjusted if scope changes."
    )
    # Snapshot line (compact “at a glance”)
    pdf.set_font("Helvetica", "", 9.5)
    set_text_gray(pdf, 40)
    line(pdf, f"Scope snapshot: {k1s} K-1(s) | {states} state return(s) | Complexity: {complexity} (x{mult:.1f})", h=4.8)
    set_text_gray(pdf, 0)
    pdf.ln(1.0)
    # Sections in compact 2-col bullets
    section_title(pdf, "Scope of Services")
    bullets_two_col(pdf, [
        "Prepare Federal Form 1065 partnership return for the applicable tax year.",
        f"Prepare and deliver {k1s} partner Schedule K-1(s).",
        f"Prepare {states} state return(s) to the extent applicable and selected in scope.",
        "Coordinate deliverables and e-file/delivery as applicable.",
    ])
    section_title(pdf, "Assumptions")
    bullets_two_col(pdf, assumptions)
    section_title(pdf, "Exclusions")
    bullets_two_col(pdf, exclusions)
    section_title(pdf, "Next Steps")
    bullets_two_col(pdf, next_steps)
    # Closing + signature (tight)
    # If we're getting near the bottom, tighten spacing slightly (failsafe)
    remaining = bottom(pdf) - pdf.get_y()
    if remaining < 28:
        close_line_h = 4.6
        sig_gap = 5.0
    else:
        close_line_h = 4.8
        sig_gap = 6.0
    pdf.ln(1.0)
    pdf.set_font("Helvetica", "", 9.5)
    paragraph(
        pdf,
        "We appreciate the opportunity to work with you. Please let us know if you would like to refine the scope "
        "or add/remove optional services, and we will update the estimate accordingly.",
        line_h=close_line_h,
        color_gray=25
    )
    pdf.ln(2.0)
    pdf.set_font("Helvetica", "", 9.5)
    line(pdf, "Sincerely,", h=4.8, color_gray=25)
    pdf.ln(sig_gap)
    # Signature block
    pdf.set_font("Helvetica", "B", 10.5)
    line(pdf, (preparer_name.strip() if preparer_name.strip() else firm_name), h=5.0, bold=True, color_gray=15)
    pdf.set_font("Helvetica", "", 9.5)
    if preparer_title.strip():
        line(pdf, preparer_title.strip(), h=4.6, color_gray=40)
    line(pdf, firm_name, h=4.6, color_gray=40)
    if preparer_email.strip():
        line(pdf, preparer_email.strip(), h=4.6, color_gray=80)
    return safe_pdf_bytes(pdf)

# -----------------------------
# Main App Header (✅ left aligned + subtitle directly under)
# -----------------------------
st.markdown("""
<div class="header-wrapper">
    <h1 class="main-header">Form 1065 Engagement Estimator</h1>
    <div class="subheader">Internal scoping tool for estimating cost, fee, and expected profit for 1065 engagements.</div>
</div>
""", unsafe_allow_html=True)
# -----------------------------
# Sidebar (same structure)
# -----------------------------
with st.sidebar:
    st.header("Configuration")
    with st.expander("Hourly Rates", expanded=True):
        for level in list(st.session_state.config["rates"].keys()):
            st.session_state.config["rates"][level] = st.number_input(
                level,
                min_value=0.0,
                value=float(st.session_state.config["rates"][level]),
                step=5.0,
                format="%.2f",
                key="rate_" + level.replace(" ", "_").replace("/", "_")
            )
    with st.expander("Target Margin", expanded=True):
        margin_pct = st.slider(
            "Profit Margin %",
            min_value=0,
            max_value=80,
            value=int(st.session_state.config["target_margin"] * 100),
            step=1
        )
        st.session_state.config["target_margin"] = margin_pct / 100
        fee_mult = 1 / (1 - st.session_state.config["target_margin"]) if st.session_state.config["target_margin"] < 0.99 else 1.0
        st.caption(f"Implied fee multiplier: **{fee_mult:.2f}x**")
    with st.expander("Complexity Multipliers"):
        for lvl in ["Low", "Medium", "High"]:
            st.session_state.config["complexity_multipliers"][lvl] = st.number_input(
                f"{lvl} Complexity",
                min_value=0.1,
                max_value=3.0,
                value=float(st.session_state.config["complexity_multipliers"][lvl]),
                step=0.1,
                format="%.1f",
                key="mult_" + lvl
            )
# -----------------------------
# Tabs (keep structure)
# -----------------------------
tab1, tab2, tab3, tab4, tab5 = st.tabs(["Engagement Details", "Add-Ons", "Analysis", "Export Report", "Client Proposal"])
# -----------------------------
# Tab 1: Engagement Details (✅ no empty ovals, ✅ no tip sentence)
# -----------------------------
with tab1:
   
    st.header("Client & Engagement Information")
    col1, col2 = st.columns(2, gap="large")
    with col1:
        client_name = st.text_input("Client Name", value="ABC Partnership")
        num_k1s = st.number_input("Number of K-1s", min_value=1, value=5, step=1)
    with col2:
        complexity = st.selectbox("Complexity Level", ["Low", "Medium", "High"], index=1)
        num_states = st.number_input("Number of States", min_value=1, value=1, step=1)
    st.markdown('</div>', unsafe_allow_html=True)
# -----------------------------
# Tab 2: Add-Ons (search + categories)
# -----------------------------
with tab2:
    
    st.header("Optional Add-On Services")
    st.write("Select additional services to include in scope. Quantity appears only when applicable.")
    search = st.text_input("Search add-ons", value="")
    st.markdown('</div>', unsafe_allow_html=True)
    categories = sorted(set(a.category for a in st.session_state.add_ons))
    selected_addons = {}
    default_open = {"Multi-state", "Compliance"}
    for cat in categories:
        with st.expander(cat, expanded=(cat in default_open)):
            cols = st.columns(2, gap="large")
            cat_addons = [a for a in st.session_state.add_ons if a.category == cat]
            visible_addons = []
            for a in cat_addons:
                if search and search.lower() not in a.name.lower():
                    continue
                visible_addons.append(a)
            if not visible_addons:
                st.caption("No add-ons match your search.")
                continue
            for idx, addon in enumerate(visible_addons):
                with cols[idx % 2]:
                    row = st.columns([6, 2])
                    selected = row[0].checkbox(addon.name, key=f"addon_{cat}_{idx}")
                    qty = 1
                    if selected and addon.quantity_based:
                        qty = row[1].number_input(
                            "Qty",
                            min_value=1,
                            value=1,
                            step=1,
                            key=f"qty_{cat}_{idx}",
                            label_visibility="collapsed"
                        )
                    else:
                        row[1].write("")
                    selected_addons[addon.name] = int(qty) if selected else 0
# -----------------------------
# Tab 3: Results (cards + CSV export + visuals)
# -----------------------------
with tab3:
    estimate = calculate_estimate(client_name, int(num_k1s), int(num_states), complexity, selected_addons)
    
    # Top Metrics Section
    
    st.header("Engagement Summary")
    c1, c2, c3, c4 = st.columns(4, gap="large")
    c1.metric("Internal Cost", money(estimate["total_cost"]))
    c2.metric("Client Fee", money(estimate["client_fee"]))
    c3.metric("Expected Profit", money(estimate["profit"]))
    c4.metric("Profit Margin", f"{estimate['margin']*100:.1f}%")
    st.markdown('</div>', unsafe_allow_html=True)
    
    # Task Breakdown Section
    
    st.subheader("Task Breakdown")
    df = pd.DataFrame(estimate["task_details"]).copy()
    df["hours"] = df["hours"].astype(float)
    df["rate"] = df["rate"].astype(float)
    df["cost"] = df["cost"].astype(float)
    base_total = df.loc[df["type"] == "Base Task", "cost"].sum()
    addon_total = df.loc[df["type"] == "Add-On", "cost"].sum()
    df_display = df.copy()
    df_display["hours"] = df_display["hours"].map(hours_fmt)
    df_display["rate"] = df_display["rate"].map(lambda x: f"${x:.2f}")
    df_display["cost"] = df_display["cost"].map(lambda x: f"${x:,.2f}")
    st.dataframe(
        df_display[["name", "type", "staff_level", "hours", "rate", "cost"]],
        hide_index=True,
        use_container_width=True
    )
    col_left, col_right = st.columns([3, 1])
    with col_right:
        csv_bytes = df.to_csv(index=False).encode("utf-8")
        st.download_button(
            "Export CSV",
            data=csv_bytes,
            file_name=f"task_breakdown_{sanitize_filename_component(client_name)}_{datetime.now().strftime('%Y%m%d')}.csv",
            mime="text/csv",
            use_container_width=True
        )
    st.markdown('</div>', unsafe_allow_html=True)
    # Visual Analysis Section - REDESIGNED
    st.markdown("""
    <style>
    .analysis-header {
        font-size: 1.5rem;
        font-weight: 700;
        margin-bottom: 0.5rem;
        color: #1f2937;
    }
    .analysis-subtext {
        color: #6b7280;
        font-size: 0.95rem;
        margin-bottom: 1.5rem;
    }
    .chart-card {
        border: 1px solid rgba(49,51,63,0.12);
        border-radius: 16px;
        padding: 20px;
        background: linear-gradient(135deg, rgba(255,255,255,0.9) 0%, rgba(249,250,251,0.9) 100%);
        margin-bottom: 20px;
        box-shadow: 0 1px 3px rgba(0,0,0,0.05);
        transition: all 0.3s ease;
    }
    .chart-card:hover {
        box-shadow: 0 4px 12px rgba(0,0,0,0.08);
        transform: translateY(-2px);
    }
    .chart-title {
        font-size: 1.1rem;
        font-weight: 600;
        color: #374151;
        margin-bottom: 8px;
    }
    .chart-subtitle {
        font-size: 0.875rem;
        color: #6b7280;
        margin-bottom: 12px;
    }
    .chart-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
        gap: 20px;
        margin-bottom: 20px;
    }
    </style>
    """, unsafe_allow_html=True)
    
    st.markdown('<div class="analysis-header">Visual Analysis</div>', unsafe_allow_html=True)
    
    
    charts = create_charts(estimate)
    
    # Top Row - Two Charts Side by Side
    
    
    col1, col2 = st.columns(2, gap="medium")
    
    with col1:
    
        st.markdown('<div class="chart-title">Cost by Staff Level</div>', unsafe_allow_html=True)
        st.markdown('<div class="chart-subtitle">Internal resource allocation across team hierarchy</div>', unsafe_allow_html=True)
        st.pyplot(charts["by_level"], use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)
    
    with col2:
        st.markdown('<div class="chart-title">Cost vs Profit</div>', unsafe_allow_html=True)
        st.markdown('<div class="chart-subtitle">Revenue breakdown and profitability margin</div>', unsafe_allow_html=True)
        st.pyplot(charts["cost_profit"], use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)
    
    st.markdown('</div>', unsafe_allow_html=True)
    
    # Bottom Row - Smaller Full Width Chart
    st.markdown('<div class="chart-title">Top Cost Drivers</div>', unsafe_allow_html=True)
    st.markdown('<div class="chart-subtitle">Tasks ranked by internal cost impact</div>', unsafe_allow_html=True)
    
    # Create smaller container for the chart
    col_spacer1, col_chart, col_spacer2 = st.columns([2, 6, 2])
    with col_chart:
        st.pyplot(charts["by_task"], use_container_width=True)
    
    st.markdown('</div>', unsafe_allow_html=True)
    
    # Close all figures
    for f in charts.values():
        plt.close(f)
# -----------------------------
# Tab 4: Export PDF (Estimate Report)
# -----------------------------
with tab4:
    
    st.header("Export PDF Report")
    st.write("Generate a PDF report including summary, task table, and charts.")
    st.markdown("</div>", unsafe_allow_html=True)
    
    if st.button("Generate PDF Report", type="primary", use_container_width=True):
        with st.spinner("Generating PDF..."):
            try:
                estimate = calculate_estimate(client_name, int(num_k1s), int(num_states), complexity, selected_addons)
                charts = create_charts(estimate)
                pdf_bytes = generate_pdf(estimate, charts)
                for f in charts.values():
                    plt.close(f)
                filename = "1065_Estimate_{}_{}.pdf".format(
                    sanitize_filename_component(estimate["client_name"]),
                    datetime.now().strftime("%Y%m%d")
                )
                st.success("PDF generated successfully.")
                st.download_button(
                    label="Download PDF",
                    data=pdf_bytes,
                    file_name=filename,
                    mime="application/pdf",
                    use_container_width=True
                )
            except Exception as e:
                st.error("Error generating PDF: " + str(e))
    st.markdown("</div>", unsafe_allow_html=True)
# -----------------------------
# Tab 5: Client Proposal Letter (JIN Partners, LLP)
# -----------------------------
with tab5:
   
    st.header("Client Proposal Letter")
    st.write("Generate a client-ready proposal letter (PDF) using the current estimate.")
    colA, colB = st.columns(2, gap="large")
    with colA:
        preparer_name = st.text_input("Preparer name", value="JIN Partners, LLP")
        preparer_title = st.text_input("Title (optional)", value="Tax Services")
    with colB:
        preparer_email = st.text_input("Email (optional)", value="")
    st.markdown("</div>", unsafe_allow_html=True)
    
    if st.button("Generate Proposal Letter (PDF)", type="primary", use_container_width=True):
        with st.spinner("Generating proposal letter..."):
            try:
                estimate = calculate_estimate(client_name, int(num_k1s), int(num_states), complexity, selected_addons)
                proposal_pdf = generate_client_proposal_letter_pdf(
                    estimate=estimate,
                    firm_name="JIN Partners, LLP",
                    preparer_name=preparer_name,
                    preparer_title=preparer_title,
                    preparer_email=preparer_email,
                )
                filename = "Proposal_Letter_{}_{}.pdf".format(
                    sanitize_filename_component(estimate["client_name"]),
                    datetime.now().strftime("%Y%m%d")
                )
                st.success("Proposal letter generated successfully.")
                st.download_button(
                    label="Download Proposal Letter",
                    data=proposal_pdf,
                    file_name=filename,
                    mime="application/pdf",
                    use_container_width=True
                )
            except Exception as e:
                st.error("Error generating proposal letter: " + str(e))
    st.markdown("</div>", unsafe_allow_html=True)
