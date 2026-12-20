"""Theme constants and CSS/Plotly helpers for LogPilot AI.

Design language:
- Dark navy base
- Electric blue primary accent
- Cyan secondary accent
- Red/amber/green semantic states for severity
"""
from __future__ import annotations

COLORS = {
    "bg_deep":      "#0a1220",
    "bg_surface":   "#0f1a2e",
    "bg_elevated":  "#16243d",
    "border":       "#1e3054",
    "text":         "#e6edf7",
    "text_muted":   "#8b9bb4",
    "primary":      "#3b82f6",
    "primary_dim":  "#1d4ed8",
    "accent":       "#06b6d4",
    "critical":     "#ef4444",
    "error":        "#f97316",
    "warning":      "#eab308",
    "info":         "#06b6d4",
    "success":      "#22c55e",
}

LEVEL_COLORS = {
    "Critical":    COLORS["critical"],
    "Error":       COLORS["error"],
    "Warning":     COLORS["warning"],
    "Information": COLORS["info"],
    "Verbose":     COLORS["text_muted"],
    "LogAlways":   COLORS["text_muted"],
}


def inject_css(st) -> None:
    """Inject global CSS into the Streamlit page."""
    css = f"""
    <style>
        .stApp {{
            background: linear-gradient(180deg, {COLORS['bg_deep']} 0%, #0b1626 100%);
            color: {COLORS['text']};
        }}
        section[data-testid="stSidebar"] {{
            background: {COLORS['bg_surface']};
            border-right: 1px solid {COLORS['border']};
        }}
        h1, h2, h3, h4, h5 {{
            color: {COLORS['text']};
        }}
        div[data-testid="stMetric"] {{
            background: {COLORS['bg_surface']};
            border: 1px solid {COLORS['border']};
            border-radius: 10px;
            padding: 14px 16px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.3);
        }}
        div[data-testid="stMetric"] label {{
            color: {COLORS['text_muted']} !important;
            font-size: 0.78rem;
            text-transform: uppercase;
            letter-spacing: 0.06em;
        }}
        div[data-testid="stMetricValue"] {{
            color: {COLORS['text']} !important;
            font-size: 1.7rem;
            font-weight: 700;
        }}
        div[data-testid="stDataFrame"] {{
            border: 1px solid {COLORS['border']};
            border-radius: 8px;
        }}
        .stButton > button {{
            background: {COLORS['primary']};
            color: white;
            border: none;
            border-radius: 6px;
            font-weight: 600;
        }}
        .stButton > button:hover {{
            background: {COLORS['primary_dim']};
            color: white;
        }}
        hr {{
            border-color: {COLORS['border']};
        }}
        code {{
            color: {COLORS['accent']};
            background: {COLORS['bg_elevated']};
        }}
    </style>
    """
    st.markdown(css, unsafe_allow_html=True)


def plotly_layout(title: str = "") -> dict:
    """Common Plotly layout for dark theme."""
    return {
        "title": title,
        "paper_bgcolor": COLORS["bg_surface"],
        "plot_bgcolor": COLORS["bg_surface"],
        "font": {"color": COLORS["text"], "size": 12},
        "margin": {"l": 40, "r": 20, "t": 50, "b": 40},
        "xaxis": {"gridcolor": COLORS["border"], "linecolor": COLORS["border"]},
        "yaxis": {"gridcolor": COLORS["border"], "linecolor": COLORS["border"]},
        "showlegend": False,
    }