import streamlit as st
import pandas as pd
from datetime import datetime, timedelta, date
import os
import base64
import urllib.parse
import json
import requests
import csv
from io import StringIO
import ast
import re
import html as html_lib
import unicodedata
from streamlit_autorefresh import st_autorefresh
import gspread

# ==============================================================================
# ⚙️ CONFIGURAÇÃO DA PÁGINA (DESKTOP / WIDE — ATUALIZAÇÃO 5 MINUTOS)
# ==============================================================================
LOGO_ALOVE_URL = "https://raw.githubusercontent.com/expedicao-mi/A.L.O.V.E-/main/app_icon.png"
SHEET_ID = "10FluiIwlynIlPDA74QI8mpHSIrAc-62H1hZNRBsvfCA"

st.set_page_config(page_title="A.L.O.V.E. Desktop", page_icon="🚛", layout="wide", initial_sidebar_state="collapsed")
st_autorefresh(interval=300000, limit=None, key="refresh_desktop")


def render_html(html_str: str):
    linhas = [l.strip() for l in html_str.splitlines() if l.strip()]
    st.markdown(" ".join(linhas), unsafe_allow_html=True)


@st.cache_data(ttl=3600)
def carregar_logo_eldorado_html() -> str:
    base_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
    candidatos = [
        os.path.join(base_dir, "logo_eldorado.png"),
        "logo_eldorado.png",
        os.path.join(base_dir, "Sistema A.L.O.V.E", "Core", "logo_eldorado.png"),
    ]
    for cam in candidatos:
        try:
            if os.path.isfile(cam):
                with open(cam, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("ascii")
                return f'<img src="data:image/png;base64,{b64}" alt="Eldorado Brasil">'
        except Exception:
            pass
    return (
        '<svg viewBox="0 0 220 66" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Eldorado Brasil">'
        '<g fill="none" stroke="none">'
        '<path d="M36 9C19.5 9 7 21.5 7 37c0 12.2 8.2 22.3 19.6 25.1-7.4-4.7-12-12.5-12-21.3 0-12.6 9.8-22.4 22.3-22.4 4.2 0 7.9 1.1 10.9 2.9C44.5 14 40.7 9 36 9z" fill="#ffffff"/>'
        '<path d="M38.5 9.2c8.3 3.2 14.2 10.9 14.2 19.8 0 11.4-9.2 20.4-21 20.4-2.8 0-5.4-.5-7.7-1.4 3.5 3.6 8.6 5.8 14.4 5.8 11.8 0 21.3-9.1 21.3-20.5 0-11.2-8.7-21.4-21.2-24.1z" fill="#00D672"/>'
        '<path d="M12.5 51.8C17.9 59.1 26.6 63.5 36.6 63.5c9.2 0 17.5-4.1 22.8-10.6 1.3-1.6.1-3.6-1.7-2.4-6.3 4.3-13.5 6.8-21.4 6.8-9.5 0-17.9-2.4-23.8-5.5z" fill="#ffffff"/>'
        '</g>'
        '<text x="72" y="40" fill="#ffffff" font-family="Inter,Segoe UI,sans-serif" font-size="29" font-weight="600" letter-spacing="-0.4">Eldorado</text>'
        '<text x="148" y="59" fill="#00D672" font-family="Inter,Segoe UI,sans-serif" font-size="16.5" font-weight="600" letter-spacing="0.4">Brasil</text>'
        '</svg>'
    )


# ==============================================================================
# 🔧 UTILITÁRIOS E PARSERS RESILIENTES
# ==============================================================================
def norm_txt(s):
    s_str = str(s or "").strip().upper()
    return "".join(c for c in unicodedata.normalize("NFD", s_str) if unicodedata.category(c) != "Mn")


def forcar_par(valor):
    val_int = int(round(float(valor or 0)))
    return val_int + 1 if val_int % 2 != 0 else val_int


def fmt(n, casas=0):
    try:
        s = f"{float(n):,.{casas}f}"
    except Exception:
        return "0"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def safe_to_numeric(val):
    if pd.isna(val) or val == "" or val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = re.sub(r'[^\d,\.\-]', '', str(val).strip())
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except Exception:
        return 0.0


def parse_num_ptbr(v):
    if v is None or pd.isna(v):
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r'[^\d,\.\-]', '', str(v).strip())
    if not s or s in ["-", "."]:
        return 0.0
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    elif "." in s and len(s.split(".")[-1]) == 3:
        s = s.replace(".", "")
    try:
        return float(s)
    except Exception:
        return 0.0


def esc(x):
    return html_lib.escape(str(x))


def _limpar_coluna_gviz(col_norm: str, conhecidos: list) -> str:
    if not col_norm:
        return ""
    for k in conhecidos:
        if col_norm == k or col_norm.endswith(" " + k):
            return k
    partes = col_norm.split()
    if len(partes) >= 2 and (
        re.match(r"^\d{2}/\d{2}/\d{4}", partes[0])
        or partes[0] in ["ATUALIZADO_EM", "ATUALIZADO", "DATA_BASE"]
        or re.match(r"^\d{8}$", partes[0])
    ):
        return partes[-1]
    return col_norm


def _carregar_csv_publico_flexivel(worksheet_name: str, coluna_chave: str = "DESTINO"):
    chave_norm = norm_txt(coluna_chave)
    conhecidos = [
        chave_norm, "DESTINO", "PR_VEIC", "PR_TON", "00_VEIC", "00_TON", "01_VEIC", "01_TON",
        "FC_VEIC", "FC_TON", "TR_VEIC", "TR_TON", "TOTAL_VEIC", "TOTAL_TON",
        "META_DIA_T", "EXPEDIDO_ZLE_T", "SALDO_A_EXPEDIR_T", "ATINGIMENTO_%", "STATUS",
        "PLACA", "PESO", "TONELADAS", "MOTORISTA", "ETAPA_ATUAL", "TEMPO_RETIDO",
        "EQUIPAMENTO", "TAG", "TAG_ORIGINAL", "TIPO", "TIPO_EQUIPAMENTO", "STATUS_DISPONIBILIDADE",
        "STATUS_OPERACIONAL", "STATUS_OPERACAO", "DISPONIBILIDADE", "ATUALIZADO_EM", "ULTIMA_ATUALIZACAO",
        "HORIMETRO", "HORIMETRO_ATUAL", "META_PREVENTIVA", "SALDO_PREVENTIVA", "ALERTA_PREVENTIVA",
        "TIPO_PREVENTIVA", "OM_PREVENTIVA", "META_INSPECAO_125H", "SALDO_INSPECAO_125H",
        "ALERTA_INSPECAO_125H", "ALERTA_INSPECAO", "TIPO_INSPECAO", "OM_INSPECAO",
        "PERIODO", "POSTO_OFICIAL", "STATUS_ESCALA", "FLUXO", "PARAMETRO", "VALOR", "DATA",
        "MAQUINA", "LINHA", "STATUS_LINHA", "PRODUCAO_T", "DATA_HORA"
    ]
    sheet_encoded = urllib.parse.quote(worksheet_name)
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={sheet_encoded}"
    try:
        df_raw = pd.read_csv(url, header=None, dtype=str, on_bad_lines="skip").dropna(how="all")
        if df_raw.empty:
            return pd.DataFrame(), None

        primeira_linha = " ".join(norm_txt(x) for x in df_raw.iloc[0].dropna().tolist())
        if "PREV_CARR" in primeira_linha and "VOL_HOJE" in primeira_linha and chave_norm not in ["PREV_CARR", "DATA_REF"]:
            return pd.DataFrame(), None

        carimbo_att = None
        header_idx = -1
        for i in range(min(10, len(df_raw))):
            row_raw = df_raw.iloc[i].fillna("").astype(str).tolist()
            row_vals = [norm_txt(x) for x in row_raw]
            joined_norm = " ".join(row_vals)
            joined_raw = " ".join(row_raw)
            if "ATUALIZADO" in joined_norm and not carimbo_att:
                m_dt = re.search(r"\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}(?::\d{2})?", joined_raw)
                if m_dt:
                    carimbo_att = m_dt.group(0).strip()
            if any(c == chave_norm or c.endswith(" " + chave_norm) for c in row_vals):
                header_idx = i
                break

        if header_idx == -1:
            return pd.DataFrame(), carimbo_att

        raw_cols = [norm_txt(x) for x in df_raw.iloc[header_idx].fillna("").tolist()]
        cols = [_limpar_coluna_gviz(c, conhecidos) for c in raw_cols]
        dados = df_raw.iloc[header_idx + 1:].copy()
        dados.columns = cols
        dados = dados.loc[:, [c not in ["", "NAN"] for c in dados.columns]].dropna(how="all").reset_index(drop=True)
        if not carimbo_att and not dados.empty:
            for col_dt in ["ATUALIZADO_EM", "ULTIMA_ATUALIZACAO", "DATA_HORA"]:
                if col_dt in dados.columns:
                    v_dt = str(dados.iloc[0].get(col_dt, "")).strip()
                    if v_dt and v_dt.upper() not in ["NAN", "NONE", ""]:
                        carimbo_att = v_dt
                        break
        return dados, carimbo_att
    except Exception:
        return pd.DataFrame(), None


@st.cache_data(ttl=60)
def carregar_dados_nuvem(worksheet_name: str, cabecalho=0):
    sheet_encoded = urllib.parse.quote(worksheet_name)
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={sheet_encoded}&headers=1"
    try:
        df = pd.read_csv(url, header=cabecalho, on_bad_lines="skip")
        df = df.dropna(how="all", axis=1).dropna(how="all", axis=0)
        if not df.empty:
            cols_up = " ".join(norm_txt(c) for c in df.columns)
            if "PREV_CARR" in cols_up and "VOL_HOJE" in cols_up and norm_txt(worksheet_name) not in ["EXPEDICAO_PRODUCAO"]:
                return pd.DataFrame()
        return df
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=45)
def carregar_tabela_cega(worksheet_name: str, coluna_chave: str = "DESTINO"):
    import os

    try:
        cliente = None
        if hasattr(st, "secrets") and "gcp_service_account" in st.secrets:
            cliente = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
        elif os.path.exists("credentials.json"):
            cliente = gspread.service_account(filename="credentials.json")

        if cliente is not None:
            planilha = cliente.open_by_key(SHEET_ID)
            alvo_norm = norm_txt(worksheet_name)
            aba = None
            todas_abas = planilha.worksheets()
            for ws in todas_abas:
                if norm_txt(ws.title) == alvo_norm:
                    aba = ws
                    break
            if aba is None:
                termo_busca = alvo_norm.split("_")[0]
                for ws in todas_abas:
                    if termo_busca and termo_busca in norm_txt(ws.title):
                        aba = ws
                        break
            if aba is not None:
                linhas = aba.get_all_values()
                if linhas:
                    carimbo_att = None
                    if len(linhas[0]) >= 2 and "ATUALIZADO" in norm_txt(linhas[0][0]):
                        carimbo_att = str(linhas[0][1]).strip()

                    header_idx = -1
                    chave_norm = norm_txt(coluna_chave)
                    for i, row in enumerate(linhas[:10]):
                        if chave_norm in [norm_txt(x) for x in row]:
                            header_idx = i
                            break

                    if header_idx != -1:
                        cabecalho = [norm_txt(c) for c in linhas[header_idx]]
                        dados = []
                        for row in linhas[header_idx + 1:]:
                            if not any(str(c).strip() for c in row):
                                continue
                            if len(row) < len(cabecalho):
                                row = row + [""] * (len(cabecalho) - len(row))
                            elif len(row) > len(cabecalho):
                                row = row[:len(cabecalho)]
                            dados.append(row)
                        df = pd.DataFrame(dados, columns=cabecalho)
                        df = df.loc[:, df.columns != ""].reset_index(drop=True)
                        if not carimbo_att and not df.empty:
                            for col_dt in ["ULTIMA_ATUALIZACAO", "ATUALIZADO_EM", "DATA_HORA"]:
                                if col_dt in df.columns:
                                    v_dt = str(df.iloc[0][col_dt]).strip()
                                    if v_dt:
                                        carimbo_att = v_dt
                                        break
                        if not df.empty:
                            return df, carimbo_att
    except Exception:
        pass

    return _carregar_csv_publico_flexivel(worksheet_name, coluna_chave)


@st.cache_data(ttl=45)
def carregar_posicoes_ewm():
    meta_ewm = {"atualizado_em": "", "estoque_total_oficial": 0.0, "mb5b_ton": 0.0, "gr_zone_ton": 0.0}
    colunas_padrao = ["GRUPO", "POSICAO_SAP", "NOME_EXIBICAO", "STATUS", "MATERIAL_CLASSE", "TONELADAS"]

    def _extrair_linhas_ewm(linhas_raw):
        if not linhas_raw:
            return pd.DataFrame(), meta_ewm
        header_idx = -1
        for i, row in enumerate(linhas_raw[:10]):
            vals = [str(c).strip() for c in row]
            norms = [norm_txt(c) for c in vals]
            if "ATUALIZADO_EM" in norms or "GR_ZONE_TON" in norms or "ESTOQUE_TOTAL_OFICIAL" in norms:
                for j in range(0, len(norms) - 1, 2):
                    k_m, v_m = norms[j], vals[j + 1]
                    if k_m == "ATUALIZADO_EM" and v_m:
                        meta_ewm["atualizado_em"] = v_m
                    elif k_m == "ESTOQUE_TOTAL_OFICIAL":
                        meta_ewm["estoque_total_oficial"] = parse_num_ptbr(v_m)
                    elif k_m == "MB5B_TON":
                        meta_ewm["mb5b_ton"] = parse_num_ptbr(v_m)
                    elif k_m == "GR_ZONE_TON":
                        meta_ewm["gr_zone_ton"] = parse_num_ptbr(v_m)
            if "GRUPO" in norms and ("POSICAO_SAP" in norms or "NOME_EXIBICAO" in norms):
                header_idx = i
                break
        if header_idx == -1:
            return pd.DataFrame(), meta_ewm
        regs = []
        for row in linhas_raw[header_idx + 1:]:
            vals = [str(c).strip() if pd.notna(c) else "" for c in row]
            if not any(vals):
                continue
            vals = (vals + [""] * 6)[:6]
            if not vals[1] and not vals[2]:
                continue
            regs.append(vals)
        return pd.DataFrame(regs, columns=colunas_padrao), meta_ewm

    try:
        cliente = None
        if hasattr(st, "secrets") and "gcp_service_account" in st.secrets:
            cliente = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
        elif os.path.exists("credentials.json"):
            cliente = gspread.service_account(filename="credentials.json")
        if cliente is not None:
            planilha = cliente.open_by_key(SHEET_ID)
            for ws in planilha.worksheets():
                if norm_txt(ws.title) == "POSICOES_ESTOQUE_EWM":
                    df_g, meta_g = _extrair_linhas_ewm(ws.get_all_values())
                    if not df_g.empty:
                        return df_g, meta_g
                    break
    except Exception:
        pass

    try:
        url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={urllib.parse.quote('Posicoes_Estoque_EWM')}"
        df_raw = pd.read_csv(url, header=None, dtype=str, on_bad_lines="skip").dropna(how="all")
        if not df_raw.empty:
            primeira = " ".join(norm_txt(x) for x in df_raw.iloc[0].dropna().tolist())
            if not ("PREV_CARR" in primeira and "VOL_HOJE" in primeira):
                return _extrair_linhas_ewm(df_raw.fillna("").values.tolist())
    except Exception:
        pass
    return pd.DataFrame(), meta_ewm


@st.cache_data(ttl=60)
def carregar_parametros_ano():
    params_out, data_ref_out = {}, ""

    def _parse_linhas_param(linhas_raw):
        nonlocal data_ref_out
        for row in linhas_raw:
            vals = [str(c).strip() if pd.notna(c) else "" for c in row]
            if len(vals) < 3:
                continue
            k = norm_txt(vals[0])
            if not k or k in ["NAN", "NONE", "PARAMETRO", "CHAVE", "DESCRICAO"]:
                continue
            params_out[k] = parse_num_ptbr(vals[2])
            dp = vals[1].strip()
            if dp and dp not in ["-", "--", "nan", "None", "DATA"] and not data_ref_out:
                data_ref_out = dp

    try:
        cliente = None
        if hasattr(st, "secrets") and "gcp_service_account" in st.secrets:
            cliente = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
        elif os.path.exists("credentials.json"):
            cliente = gspread.service_account(filename="credentials.json")
        if cliente is not None:
            planilha = cliente.open_by_key(SHEET_ID)
            for ws in planilha.worksheets():
                if norm_txt(ws.title) == "PARAMETROS_ANO":
                    _parse_linhas_param(ws.get_all_values())
                    if params_out:
                        return params_out, data_ref_out
                    break
    except Exception:
        pass

    try:
        url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={urllib.parse.quote('Parametros_Ano')}"
        df_raw = pd.read_csv(url, header=None, dtype=str, on_bad_lines="skip").dropna(how="all")
        if not df_raw.empty:
            primeira = " ".join(norm_txt(x) for x in df_raw.iloc[0].dropna().tolist())
            if not ("PREV_CARR" in primeira and "VOL_HOJE" in primeira):
                _parse_linhas_param(df_raw.fillna("").values.tolist())
    except Exception:
        pass
    return params_out, data_ref_out


@st.cache_data(ttl=60)
def carregar_fechamento_mes():
    def _parse_meses(linhas_raw):
        itens = []
        for row in linhas_raw:
            vals = [str(c).strip() if pd.notna(c) else "" for c in row]
            if len(vals) < 3:
                continue
            mes_s = vals[0].strip()
            mes_u = norm_txt(mes_s)
            if not mes_s or mes_u in ["MES", "TOTAL", "NAN", "NONE"] or "TOTAL" in mes_u:
                continue
            m_dt = re.match(r"^(\d{1,2})/(\d{2,4})$", mes_s)
            if not m_dt:
                continue
            mm = int(m_dt.group(1))
            yy = int(m_dt.group(2))
            if yy < 100:
                yy += 2000
            if not (1 <= mm <= 12):
                continue
            prod_m = forcar_par(parse_num_ptbr(vals[1]))
            exp_m = forcar_par(parse_num_ptbr(vals[2]))
            dif_m = exp_m - prod_m
            itens.append({"mes_raw": f"{mm:02d}/{yy}", "mm": mm, "yy": yy, "prod": prod_m, "exp": exp_m, "dif": dif_m})
        return itens

    try:
        cliente = None
        if hasattr(st, "secrets") and "gcp_service_account" in st.secrets:
            cliente = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
        elif os.path.exists("credentials.json"):
            cliente = gspread.service_account(filename="credentials.json")
        if cliente is not None:
            planilha = cliente.open_by_key(SHEET_ID)
            for ws in planilha.worksheets():
                if norm_txt(ws.title) == "FECHAMENTO_MES":
                    res = _parse_meses(ws.get_all_values())
                    if res:
                        return res
                    break
    except Exception:
        pass

    try:
        url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={urllib.parse.quote('Fechamento_Mes')}"
        df_raw = pd.read_csv(url, header=None, dtype=str, on_bad_lines="skip").dropna(how="all")
        if not df_raw.empty:
            primeira = " ".join(norm_txt(x) for x in df_raw.iloc[0].dropna().tolist())
            if not ("PREV_CARR" in primeira and "VOL_HOJE" in primeira):
                return _parse_meses(df_raw.fillna("").values.tolist())
    except Exception:
        pass
    return []


@st.cache_data(ttl=45)
def carregar_prancheta_direto():
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid=806839882"
    try:
        return pd.read_csv(url, dtype=str, keep_default_na=False)
    except Exception:
        try:
            return carregar_dados_nuvem("Prancheta_Operacao_Core", cabecalho=0)
        except Exception:
            return pd.DataFrame()


@st.cache_data(ttl=60)
def carregar_csv_expedicao():
    try:
        r = requests.get(f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid=0", timeout=10)
        r.encoding = "utf-8"
        return list(csv.reader(StringIO(r.text)))
    except Exception:
        return []


def parse_robusto(texto):
    if not texto or str(texto).strip() in ["", "None"]:
        return {}
    try:
        return json.loads(str(texto).strip())
    except Exception:
        try:
            return ast.literal_eval(str(texto).strip())
        except Exception:
            return {}


def descobrir_letras_turnos(data_alvo):
    data_referencia = date(2026, 9, 22)
    dias_passados = (data_alvo - data_referencia).days
    turnos = {"08_16": "C", "16_00": "B", "madrugada": "D"}
    for letra, dia in [("C", (0 + dias_passados) % 6), ("B", (2 + dias_passados) % 6), ("A", (4 + dias_passados) % 6)]:
        if dia in [0, 1]:
            turnos["08_16"] = letra
        elif dia in [2, 3]:
            turnos["16_00"] = letra
    return turnos


def classificar_kpi(valor, tipo):
    if valor == 0.0:
        return "#94a3b8"
    if tipo == "alvura":
        return "#E74C3C" if valor < 88.50 else ("#FFD600" if valor < 88.70 else "#00D672")
    if tipo == "sujidade":
        return "#E74C3C" if valor > 2.50 else ("#FFD600" if valor > 2.00 else "#00D672")
    if tipo == "viscosidade":
        return "#E74C3C" if valor < 650.0 else ("#FFD600" if valor < 680.0 else "#00D672")
    if tipo == "ph":
        return "#E74C3C" if valor > 0 and (valor < 5.50 or valor > 8.50) else ("#FFD600" if valor > 0 and ((5.50 <= valor < 6.00) or (8.00 < valor <= 8.50)) else "#00D672")
    return "#00D672"


# ==============================================================================
# 🚀 CARREGAMENTO DE DADOS DO SERVIDOR
# ==============================================================================
agora_br = datetime.utcnow() - timedelta(hours=4)
hoje_date = agora_br.date()
ontem_date = hoje_date - timedelta(days=1)

if st.query_params.get("refresh") == "1":
    st.cache_data.clear()
    st.query_params.clear()
    st.rerun()


@st.cache_data(ttl=60)
def carregar_dados_otimizados():
    d_dash = carregar_dados_nuvem("Mobile_Dashboard", cabecalho=0)
    d_qual = carregar_dados_nuvem("Mobile_Qualidade", cabecalho=0)
    d_lin = carregar_dados_nuvem("Mobile_Linhas", cabecalho=0)
    if d_lin.empty:
        d_lin, _ = _carregar_csv_publico_flexivel("Mobile_Linhas", "LINHA")
    d_alert = carregar_dados_nuvem("Mobile_Alertas", cabecalho=0)
    d_cache = carregar_dados_nuvem("Cache_Painel", cabecalho=0)
    d_virada = carregar_dados_nuvem("Status_Virada_Turnos", cabecalho=0)
    d_baf = carregar_dados_nuvem("Bafometro_Status", cabecalho=0)
    if d_baf.empty:
        d_baf = carregar_dados_nuvem("Auditoria_Bafometro", cabecalho=0)
    d_bal, _ = carregar_tabela_cega("Balanco_Expedicao_Destino", "DESTINO")
    d_pat, h_pat = carregar_tabela_cega("Patio_Destino_Status", "DESTINO")
    if d_pat.empty:
        d_pat = carregar_dados_nuvem("Patio_Destino_Status", cabecalho=0)
    d_tr, _ = carregar_tabela_cega("Status_TR", "PLACA")
    if d_tr.empty:
        d_tr = carregar_dados_nuvem("Status_TR", cabecalho=0)
    d_disp_eq, h_disp_eq = carregar_tabela_cega("Disponibilidade_Equipamentos", "EQUIPAMENTO")
    if d_disp_eq.empty:
        d_disp_eq = carregar_dados_nuvem("Disponibilidade_Equipamentos", cabecalho=0)
    d_prev, h_prev = carregar_tabela_cega("Preventiva_Inspecao_Frota", "TAG")
    if d_prev.empty:
        d_prev, h_prev = carregar_tabela_cega("Preventiva_Inspecao", "TAG")
    d_rod, _ = carregar_tabela_cega("Rodizio_Frota", "EQUIPAMENTO")
    if d_rod.empty:
        d_rod = carregar_dados_nuvem("Rodizio_Frota", cabecalho=0)
    d_ewm, meta_ewm = carregar_posicoes_ewm()
    d_pran = carregar_prancheta_direto()
    return (
        d_dash, d_qual, d_lin, d_alert, d_cache, d_virada, d_bal, d_baf,
        d_pran, d_pat, h_pat, d_tr, d_disp_eq, h_disp_eq, d_prev, h_prev, d_rod, d_ewm, meta_ewm
    )


(
    df_dash, df_qual, df_linhas, df_alertas, df_cache, df_status_virada,
    df_balanco_dest, df_bafometro, df_prancheta, df_patio_dest, hora_att_patio,
    df_status_tr, df_disp_equip, hora_att_disp, df_prev_insp, hora_att_prev, df_rodizio,
    df_posicoes_ewm, meta_ewm_info
) = carregar_dados_otimizados()

cache_dict = {str(r.iloc[0]).strip(): str(r.iloc[1]).strip() for _, r in df_cache.iterrows()} if not df_cache.empty else {}
dados_segregados = parse_robusto(cache_dict.get("dados_segregados", "{}"))

# ==============================================================================
# ⚙️ TURNO EM OPERAÇÃO NO MOMENTO (ESCALA OFICIAL)
# ==============================================================================
mapa_turnos_hoje = descobrir_letras_turnos(hoje_date)
if agora_br.hour < 8:
    turno_op_letra = mapa_turnos_hoje["madrugada"]
    turno_op_janela = "00h - 08h"
    turno_op_periodo = "00:00 ÀS 08:00"
    turno_op_folga = hoje_date.weekday() in [6, 0]
elif agora_br.hour < 16:
    turno_op_letra = mapa_turnos_hoje["08_16"]
    turno_op_janela = "08h - 16h"
    turno_op_periodo = "08:00 ÀS 16:00"
    turno_op_folga = False
else:
    turno_op_letra = mapa_turnos_hoje["16_00"]
    turno_op_janela = "16h - 00h"
    turno_op_periodo = "16:00 ÀS 00:00"
    turno_op_folga = False

# ==============================================================================
# ⚙️ DASHBOARD & PREVISÕES
# ==============================================================================
ultima_att = None
vol_hoje = vol_ontem = prev_carr = prod_hoje_calc = prev_prod = estoque_total = 0


def pegar_val(chave_termo, padrao=0):
    if df_dash.empty:
        return padrao
    row_d = df_dash.iloc[0]
    for col_name in df_dash.columns:
        if chave_termo in col_name:
            return row_d.get(col_name, padrao)
    return padrao


if not df_dash.empty:
    df_dash.columns = [str(c).strip().upper() for c in df_dash.columns]
    ultima_att = str(pegar_val("DATA_HORA", "")).strip() or None
    vol_hoje = forcar_par(safe_to_numeric(pegar_val("EXPEDICAO_HOJE", 0)))
    vol_ontem = forcar_par(safe_to_numeric(pegar_val("EXPEDICAO_ONTEM", 0)))
    prev_carr = forcar_par(safe_to_numeric(pegar_val("PREV_EXPEDICAO", 0)))
    prod_hoje_calc = forcar_par(safe_to_numeric(pegar_val("PRODUCAO_HOJE", 0)))
    prev_prod = forcar_par(safe_to_numeric(pegar_val("PREV_PRODUCAO", 0)))
    estoque_total = forcar_par(safe_to_numeric(pegar_val("ESTOQUE_TOTAL", 0)))

horas_corridas = max(0.1, agora_br.hour + (agora_br.minute / 60.0))
if prev_prod == 0 and prod_hoje_calc > 0:
    prev_prod = forcar_par((prod_hoje_calc / horas_corridas) * 24.0)
if prev_carr == 0 and vol_hoje > 0:
    prev_carr = forcar_par((vol_hoje / horas_corridas) * 24.0)

try:
    dt_att = datetime.strptime(ultima_att[:19], "%d/%m/%Y %H:%M:%S")
except Exception:
    dt_att = agora_br
minutos_inativos = (agora_br - dt_att).total_seconds() / 60.0
conn_ok = minutos_inativos <= 15
conn_cor = "#00D672" if conn_ok else "#E74C3C"
conn_data_full = dt_att.strftime("%d/%m/%Y - %H:%M")
st_painel_txt = "PAINEL ONLINE" if conn_ok else "ATUALIZAÇÃO PENDENTE"

# ==============================================================================
# ⚙️ PÁTIO DA FÁBRICA (COM FALLBACK CASE-INSENSITIVE PARA DESTINOS E TR)
# ==============================================================================
mapa_status_colunas = [
    ("Prog/Chegando", "PR", "PR_VEIC", "PR_TON", "#38a9ff", "🚙"),
    ("Checklist", "00", "00_VEIC", "00_TON", "#FFD600", "📋"),
    ("Apoio", "01", "01_VEIC", "01_TON", "#E67E22", "🚛"),
    ("Fila de Carregamento", "FC", "FC_VEIC", "FC_TON", "#00D672", "✅"),
    ("Termo SAP", "TR", "TR_VEIC", "TR_TON", "#95A5A6", "📄"),
]
dados_patio, destinos_por_status = {}, {}


def _get_col_ci(row_obj, *nomes_alvo, default=0):
    alvos = [norm_txt(n) for n in nomes_alvo]
    for col_k in row_obj.index:
        ck = norm_txt(col_k)
        for alvo in alvos:
            if ck == alvo or ck.endswith(" " + alvo):
                val = row_obj.get(col_k)
                if pd.notna(val) and str(val).strip() != "":
                    return val
    return default


if not df_patio_dest.empty:
    df_patio_dest.columns = [norm_txt(c) for c in df_patio_dest.columns]
if not df_status_tr.empty:
    df_status_tr.columns = [norm_txt(c) for c in df_status_tr.columns]

tem_col_destino_patio = any(c == "DESTINO" or c.endswith(" DESTINO") for c in (df_patio_dest.columns if not df_patio_dest.empty else []))
tem_col_placa_tr = any(c == "PLACA" or c.endswith(" PLACA") for c in (df_status_tr.columns if not df_status_tr.empty else []))

for tit, chv, col_v, col_t, cor, ico in mapa_status_colunas:
    dest_list = []
    if chv != "TR" and not df_patio_dest.empty and tem_col_destino_patio:
        for _, row in df_patio_dest.iterrows():
            d_nome = str(_get_col_ci(row, "DESTINO", default="")).strip()
            if not d_nome or "TOTAL" in d_nome.upper() or d_nome.upper() in ["NAN", "NONE", "DESTINO"]:
                continue
            q = int(safe_to_numeric(_get_col_ci(row, col_v, default=0)))
            t = forcar_par(safe_to_numeric(_get_col_ci(row, col_t, default=0)))
            if q > 0 or t > 0:
                dest_list.append({"destino": d_nome, "veic": q, "ton": t})
    elif chv == "TR" and not df_status_tr.empty and tem_col_placa_tr:
        agr_tr = {}
        for _, r_tr in df_status_tr.iterrows():
            pl = str(_get_col_ci(r_tr, "PLACA", default="")).strip()
            if not pl or pl.upper() in ["NAN", "NONE", "PLACA"]:
                continue
            d_tr = str(_get_col_ci(r_tr, "DESTINO", default="NÃO IDENTIFICADO")).strip()
            if not d_tr or d_tr.upper() in ["N/I", "NAN", ""]:
                d_tr = "EM ANÁLISE / N/I"
            t_tr = safe_to_numeric(_get_col_ci(r_tr, "TONELADAS", "PESO", default=45.0))
            if t_tr <= 0:
                t_tr = 45.0
            agr_tr.setdefault(d_tr, {"veic": 0, "ton": 0.0})
            agr_tr[d_tr]["veic"] += 1
            agr_tr[d_tr]["ton"] += t_tr
        for d_k, i_k in agr_tr.items():
            dest_list.append({"destino": d_k, "veic": i_k["veic"], "ton": forcar_par(i_k["ton"])})

    dest_list.sort(key=lambda x: x["veic"], reverse=True)
    if dest_list:
        v_qtd = sum(x["veic"] for x in dest_list)
        v_ton = forcar_par(sum(x["ton"] for x in dest_list))
    else:
        v_qtd = int(safe_to_numeric(pegar_val(col_v, 0)))
        v_ton = forcar_par(safe_to_numeric(pegar_val(col_t, 0)))
    dados_patio[chv] = {"veiculos": v_qtd, "peso": v_ton}
    destinos_por_status[chv] = dest_list

total_veiculos_fisicos = sum(dados_patio[k]["veiculos"] for k in ["00", "01", "FC"])
vol_patio_disponivel = forcar_par(sum(dados_patio[k]["peso"] for k in ["00", "01", "FC"]))

# ==============================================================================
# ⚙️ PRODUÇÃO, VIRADA E STATUS DAS LINHAS (ABA Mobile_Linhas)
# ==============================================================================
viradas_info = {}
if not df_status_virada.empty:
    for _, r in df_status_virada.iterrows():
        linha = str(r.get("LINHA", "")).strip().upper()
        viradas_info[linha] = {
            "prox_mat": str(r.get("PROXIMO_MATERIAL", "--")),
            "prev_virada": str(r.get("PREVISAO_VIRADA", "--")),
        }

qualidade_json = parse_robusto(cache_dict.get("qualidade", "{}"))
dados_maquinas = {"MS1": {}, "MS2": {}}
for m_nome in ["MS1", "MS2"]:
    q_m = qualidade_json.get(m_nome, qualidade_json.get(m_nome.lower(), {}))
    if isinstance(q_m, dict) and q_m:
        q_tipo = str(q_m.get("qualidade_tipo", "EQ")).strip().upper() or "EQ"
        dados_maquinas[m_nome] = {
            "material": str(q_m.get("material", "--")).strip(),
            "qualidade_tipo": q_tipo,
            "alvura": safe_to_numeric(q_m.get("alvura", 0)),
            "sujidade": safe_to_numeric(q_m.get("sujidade", 0)),
            "viscosidade": safe_to_numeric(q_m.get("viscosidade", 0)),
            "ph": safe_to_numeric(q_m.get("ph", 0)),
            "producao": forcar_par(safe_to_numeric(q_m.get("producao", 0))),
            "l1": forcar_par(safe_to_numeric(q_m.get("l1", 0))),
            "l2": forcar_par(safe_to_numeric(q_m.get("l2", 0))),
            "desclassificando": q_tipo in ["SQ", "OS", "BQ"],
        }

soma_prod_json = dados_maquinas["MS1"].get("producao", 0) + dados_maquinas["MS2"].get("producao", 0)
if soma_prod_json > 0:
    prod_hoje_calc = forcar_par(soma_prod_json)


def _classificar_status_linha(st_raw: str, ton_fallback: float = 0.0):
    st_u = norm_txt(st_raw)
    if any(k in st_u for k in ["PARAD", "OFF", "INATIV", "DESLIG", "INTERROMP"]):
        return "PARADA", "#E74C3C", "rgba(231, 76, 60, 0.16)"
    if any(k in st_u for k in ["MANUT", "ATENCAO", "RESTR", "LENT"]):
        return "MANUTENÇÃO", "#FF9F1C", "rgba(255, 159, 28, 0.16)"
    if any(k in st_u for k in ["OPER", "PROD", "ATIV", "ON", "NORMAL"]):
        return "PRODUZINDO", "#00D672", "rgba(0, 214, 114, 0.16)"
    if ton_fallback > 0:
        return "PRODUZINDO", "#00D672", "rgba(0, 214, 114, 0.16)"
    return "SEM LEITURA", "#94a3b8", "rgba(148, 163, 184, 0.14)"


status_linhas = {}
for letra_l, maq_l, chave_q in [("A", "MS1", "l1"), ("B", "MS1", "l2"), ("C", "MS2", "l1"), ("D", "MS2", "l2")]:
    ton_q = dados_maquinas.get(maq_l, {}).get(chave_q, 0)
    lbl_st, cor_st, bg_st = _classificar_status_linha("", ton_q)
    status_linhas[letra_l] = {
        "letra": letra_l,
        "nome": f"Linha {letra_l}",
        "maquina": maq_l,
        "status": lbl_st,
        "cor": cor_st,
        "bg": bg_st,
        "ton": ton_q,
    }

if not df_linhas.empty:
    df_linhas.columns = [norm_txt(c) for c in df_linhas.columns]
    for _, rl in df_linhas.iterrows():
        lin_raw = norm_txt(_get_col_ci(rl, "LINHA", default=""))
        m_letra = re.search(r"(?:LINHA[\s_\-]*)?([ABCD])\b", lin_raw)
        if not m_letra and lin_raw in ["A", "B", "C", "D"]:
            letra_id = lin_raw
        elif m_letra:
            letra_id = m_letra.group(1)
        else:
            continue
        st_lin_raw = str(_get_col_ci(rl, "STATUS_LINHA", "STATUS", default="")).strip()
        prod_lin_t = forcar_par(safe_to_numeric(_get_col_ci(rl, "PRODUCAO_T", "PRODUCAO", default=0)))
        ton_efetivo = status_linhas[letra_id]["ton"] if status_linhas[letra_id]["ton"] > 0 else prod_lin_t
        lbl_st, cor_st, bg_st = _classificar_status_linha(st_lin_raw, ton_efetivo)
        status_linhas[letra_id].update({
            "status": lbl_st,
            "cor": cor_st,
            "bg": bg_st,
            "ton": ton_efetivo,
        })

# ==============================================================================
# ⚙️ EXPEDIÇÃO (BALANÇO + TURNOS + SÉRIE DO GRÁFICO)
# ==============================================================================
balanco_destinos = []
total_exp_meta = total_exp_real = 0.0
if not df_balanco_dest.empty:
    df_balanco_dest.columns = [norm_txt(c) for c in df_balanco_dest.columns]
    for _, r in df_balanco_dest.iterrows():
        dn = str(_get_col_ci(r, "DESTINO", default="")).strip()
        if not dn or dn.upper() in ["NAN", "NONE", "DESTINO"]:
            continue
        meta = forcar_par(safe_to_numeric(_get_col_ci(r, "META_DIA_T", default=0)))
        real = forcar_par(safe_to_numeric(_get_col_ci(r, "EXPEDIDO_ZLE_T", default=0)))
        saldo = forcar_par(safe_to_numeric(_get_col_ci(r, "SALDO_A_EXPEDIR_T", default=0)))
        try:
            ating = float(str(_get_col_ci(r, "ATINGIMENTO_%", default=0)).replace("%", "").replace(",", "."))
        except Exception:
            ating = 0.0
        if "TOTAL" in dn.upper():
            total_exp_meta, total_exp_real = meta, real
        else:
            balanco_destinos.append({"destino": dn, "meta": meta, "realizado": real, "saldo": saldo, "atingimento": ating})
if total_exp_meta == 0 and balanco_destinos:
    total_exp_meta = forcar_par(sum(x["meta"] for x in balanco_destinos))
    total_exp_real = forcar_par(sum(x["realizado"] for x in balanco_destinos))
total_exp_falta = forcar_par(max(0.0, total_exp_meta - total_exp_real))

lins_exp = carregar_csv_expedicao()


def func_exp_dados(dt_a):
    ls = descobrir_letras_turnos(dt_a)
    if not lins_exp:
        return []
    c00 = c08 = c16 = cfim = 0.0
    h00 = datetime.combine(dt_a, datetime.min.time())
    h08, h16, hfim = h00.replace(hour=8), h00.replace(hour=16), h00.replace(hour=23, minute=59, second=59)
    for row in lins_exp[1:]:
        if len(row) > 3:
            try:
                dtr = datetime.strptime(row[0].strip(), "%d/%m/%Y %H:%M:%S")
                v = safe_to_numeric(row[3])
                if dtr <= h00: c00 = v
                if dtr <= h08: c08 = v
                if dtr <= h16: c16 = v
                if dtr <= hfim: cfim = v
            except Exception:
                pass
    v1 = forcar_par(c08) if c08 < c00 else forcar_par(max(0.0, c08 - c00))
    v2 = forcar_par(c16) if c16 < c08 else forcar_par(max(0.0, c16 - c08))
    v3 = forcar_par(cfim) if cfim < c16 else forcar_par(max(0.0, cfim - c16))
    if dt_a == hoje_date:
        if agora_br.hour < 8: v2, v3 = 0, 0
        elif agora_br.hour < 16: v3 = 0
    tns = []
    if dt_a.weekday() in [6, 0]:
        tns.append({"letra": f"Turno {ls['madrugada']}", "v": 0, "s": "EM FOLGA", "h": "00h - 08h"})
    else:
        tns.append({"letra": f"Turno {ls['madrugada']}", "v": v1, "s": f"{fmt(v1)} t", "h": "00h - 08h"})
    tns.append({"letra": f"Turno {ls['08_16']}", "v": v2, "s": f"{fmt(v2)} t", "h": "08h - 16h"})
    tns.append({"letra": f"Turno {ls['16_00']}", "v": v3, "s": f"{fmt(v3)} t", "h": "16h - 00h"})
    return tns


def serie_expedicao(dt_a):
    h00 = datetime.combine(dt_a, datetime.min.time())
    c00, pts = 0.0, []
    for row in lins_exp[1:]:
        if len(row) > 3:
            try:
                dtr = datetime.strptime(row[0].strip(), "%d/%m/%Y %H:%M:%S")
                v = safe_to_numeric(row[3])
                if dtr <= h00: c00 = v
                elif dtr.date() == dt_a: pts.append((dtr, v))
            except Exception:
                pass
    out, cum, prev = [(0.0, 0.0)], 0.0, c00
    for dtr, v in pts:
        cum += (v - prev) if v >= prev else v
        prev = v
        out.append(((dtr - h00).total_seconds() / 3600.0, cum))
    return out


tns_hoje, tns_ontem = func_exp_dados(hoje_date), func_exp_dados(ontem_date)
pct_prog = min(100.0, max(0.0, (vol_hoje / prev_carr * 100.0))) if prev_carr > 0 else 0.0
pct_prod = min(100.0, max(0.0, (prod_hoje_calc / prev_prod * 100.0))) if prev_prod > 0 else 0.0

# ==============================================================================
# ⚙️ ESTOQUE FÍSICO NO ARMAZÉM
# ==============================================================================
CAPACIDADE_MAX_ARMAZEM = 25000.0
CORES_CLASSE = {"EQ": "#00FF7F", "SQ": "#FFD600", "BQ": "#FF8C00", "OS": "#FF2E2E"}
raw_seg = str(cache_dict.get("dados_segregados", "{}")).strip()
if '""' in raw_seg and not dados_segregados:
    dados_segregados = parse_robusto(raw_seg.replace('""', '"'))
itens_estoque, tot_on, tot_off = [], 0.0, 0.0
for m_raw, v_raw in (dados_segregados or {}).items():
    t_val = forcar_par(safe_to_numeric(v_raw))
    if t_val <= 0:
        continue
    m_str = str(m_raw).strip().upper()
    mc = re.search(r'\(([^)]+)\)', m_str)
    if mc: cls = mc.group(1).strip().upper()
    elif "OS" in m_str: cls = "OS"
    elif "BQ" in m_str: cls = "BQ"
    elif "SQ" in m_str: cls = "SQ"
    else: cls = "EQ"
    cod = re.sub(r'\([^)]*\)', '', m_str).strip() or m_str.split()[0]
    if cls == "EQ": tot_on += t_val
    else: tot_off += t_val
    itens_estoque.append({"material": cod, "classe": cls, "ton": t_val})
soma_seg = forcar_par(tot_on + tot_off)
if soma_seg > 0:
    estoque_total = soma_seg
else:
    e4 = forcar_par(safe_to_numeric(cache_dict.get("estoque_total", 0)))
    if e4 > 0: estoque_total = e4
pct_ocup = min(100.0, max(0.0, estoque_total / CAPACIDADE_MAX_ARMAZEM * 100.0))
tot_calc = soma_seg if soma_seg > 0 else (estoque_total if estoque_total > 0 else 1.0)
pct_on, pct_off = tot_on / tot_calc * 100.0, tot_off / tot_calc * 100.0
itens_estoque.sort(key=lambda x: (-x["ton"], x["material"]))

# Mapeamento de Posições EWM (Posicoes_Estoque_EWM)
ewm_posicoes = {}
if not df_posicoes_ewm.empty:
    for _, rewm in df_posicoes_ewm.iterrows():
        grp_e = norm_txt(rewm.get("GRUPO", ""))
        sap_e = str(rewm.get("POSICAO_SAP", "")).strip().upper()
        nome_e = str(rewm.get("NOME_EXIBICAO", "")).strip() or sap_e
        st_e = str(rewm.get("STATUS", "DISPONÍVEL")).strip().upper() or "DISPONÍVEL"
        mat_e = str(rewm.get("MATERIAL_CLASSE", "--")).strip()
        if mat_e.upper() in ["", "NAN", "NONE", "-"]:
            mat_e = "--"
        ton_e = forcar_par(parse_num_ptbr(rewm.get("TONELADAS", 0)))
        reg_ewm = {
            "grupo": grp_e,
            "sap": sap_e,
            "nome": nome_e,
            "status": st_e,
            "material": mat_e,
            "ton": ton_e,
        }
        ch_nome = norm_txt(nome_e)
        ch_curto = ch_nome.split("/")[0].strip()
        ch_sap = norm_txt(sap_e)
        ewm_posicoes[ch_nome] = reg_ewm
        ewm_posicoes[ch_curto] = reg_ewm
        if ch_sap:
            ewm_posicoes[ch_sap] = reg_ewm

gr_zone_reg = ewm_posicoes.get("GR-ZONE", {"nome": "GR-ZONE", "status": "RECEBIMENTO", "material": "--", "ton": forcar_par(meta_ewm_info.get("gr_zone_ton", 0))})
ajus1_reg = ewm_posicoes.get("AJUS-001", {"nome": "AJUS-001", "status": "DISPONÍVEL", "material": "--", "ton": 0})
ajus2_reg = ewm_posicoes.get("AJUS-002", {"nome": "AJUS-002", "status": "DISPONÍVEL", "material": "--", "ton": 0})
gr_zone_ton = gr_zone_reg["ton"] if gr_zone_reg["ton"] > 0 else forcar_par(meta_ewm_info.get("gr_zone_ton", 0))
ajus1_ton, ajus2_ton = ajus1_reg["ton"], ajus2_reg["ton"]
ajuste_total_ton = forcar_par(ajus1_ton + ajus2_ton)
att_ewm_str = str(meta_ewm_info.get("atualizado_em", "")).strip()
txt_est = f"Base {att_ewm_str.split(' ')[1][:5]}" if att_ewm_str and " " in att_ewm_str else ""


# ==============================================================================
# ⚙️ EQUIPAMENTOS: CLASSES, DISPONIBILIDADE & PREVENTIVA / INSPEÇÃO
# ==============================================================================
CLASSES_EQUIP_ORDEM = [
    ("emp", "🚜", "Empilhadeiras"),
    ("talha", "🏗️", "Talhas Elétricas"),
    ("transp", "📦", "Transpaleteiras"),
    ("varr", "🧹", "Varredeiras"),
    ("lav", "🧼", "Lavadoras"),
    ("bike", "🚲", "Bicicletas Elétricas"),
]


def classificar_classe_equip(tipo_str: str, tag_str: str = ""):
    t = norm_txt(tipo_str)
    tg = norm_txt(tag_str)
    if "EMPILHADEIRA" in t or "EMP-" in tg or tg.startswith("EMP"):
        return "emp", 0, "Empilhadeira"
    if "TALHA" in t or "PONTE" in t or "TALHA" in tg:
        return "talha", 1, "Talha Elétrica"
    if "TRANSPALETEIRA" in t or "TRANS-" in tg or "TRP-" in tg:
        return "transp", 2, "Transpaleteira"
    if "VARREDEIRA" in t or "VAR-" in tg:
        return "varr", 3, "Varredeira"
    if "LAVAD" in t or "LAV-" in tg:
        return "lav", 4, "Lavadora"
    if "BICICLETA" in t or "BIKE" in t or "BIKE" in tg:
        return "bike", 5, "Bicicleta Elétrica"
    return "outros", 6, (str(tipo_str).strip() or "Outros")


def fmt_horim(v):
    s = str(v or "").strip()
    if not s or s.upper() in ["NAN", "NONE", "--", "-", "SEM META"]:
        return "--"
    if "/" in s:
        return s[:10]
    n = parse_num_ptbr(s)
    return f"{fmt(n)} h" if n > 0 else s


def norm_tag_equip(tag_s: str) -> str:
    s = norm_txt(tag_s)
    s = re.sub(r'^90[\-\s_]*', '', s)
    s = re.sub(r'^TRP', 'TRANS', s)
    s = re.sub(r'[\-\s_]+', '', s)
    s = re.sub(r'0+(\d+)', r'\1', s)
    return s


def classificar_manut_item(alerta_raw: str, saldo_raw: str, is_por_dia: bool = False):
    """
    Classifica severidade de Preventiva / Inspeção:
      0 = VENCIDA (vermelho)
      1 = CRÍTICO (vermelho)
      2 = PRÓXIMA / ATENÇÃO (amarelo)
      3 = EM DIA / NORMAL (verde)
      4 = SEM META (cinza)
    """
    al_str = str(alerta_raw or "").strip()
    al_u = norm_txt(al_str)
    sd_str = str(saldo_raw or "").strip()
    sd_u = norm_txt(sd_str)

    if (not al_str or al_u in ["NAN", "NONE", "--", "-", "SEM META"]) and (not sd_str or sd_u in ["NAN", "NONE", "--", "-", "SEM META"]):
        return 4, "SEM META", "#64748b", "rgba(100, 116, 139, 0.14)", "--", 999999.0

    saldo_num = parse_num_ptbr(sd_str) if sd_u not in ["", "NAN", "NONE", "--", "-", "SEM META"] else 999999.0
    if saldo_num == 999999.0 and al_str:
        m_n = re.search(r'[\-\+]?\d[\d\.,]*', al_str)
        if m_n:
            saldo_num = parse_num_ptbr(m_n.group(0))

    if "VENCIDA" in al_u or (saldo_num <= 0 and sd_u not in ["", "NAN", "NONE", "--", "-", "SEM META"]):
        return 0, "VENCIDA", "#E74C3C", "rgba(231, 76, 60, 0.22)", al_str or f"VENCIDA ({fmt(saldo_num)}{'d' if is_por_dia else 'h'})", saldo_num
    if "CRITICO" in al_u:
        return 1, "CRÍTICO", "#E74C3C", "rgba(231, 76, 60, 0.18)", al_str, saldo_num
    if any(k in al_u for k in ["ATENCAO", "PROXIMA"]):
        return 2, "ATENÇÃO", "#FFD600", "rgba(255, 214, 0, 0.16)", al_str, saldo_num
    if any(k in al_u for k in ["NORMAL", "EM DIA"]):
        return 3, "EM DIA", "#00D672", "rgba(0, 214, 114, 0.14)", al_str, saldo_num

    # Fallback numérico caso o texto de alerta esteja vazio
    if is_por_dia:
        if saldo_num <= 2:
            return 1, "CRÍTICO", "#E74C3C", "rgba(231, 76, 60, 0.18)", f"CRÍTICO ({fmt(saldo_num)}d)", saldo_num
        if saldo_num <= 5:
            return 2, "ATENÇÃO", "#FFD600", "rgba(255, 214, 0, 0.16)", f"ATENÇÃO ({fmt(saldo_num)}d)", saldo_num
        return 3, "EM DIA", "#00D672", "rgba(0, 214, 114, 0.14)", f"EM DIA (+{fmt(saldo_num)}d)", saldo_num
    else:
        if saldo_num <= 50:
            return 1, "CRÍTICO", "#E74C3C", "rgba(231, 76, 60, 0.18)", f"CRÍTICO ({fmt(saldo_num)}h)", saldo_num
        if saldo_num <= 100:
            return 2, "ATENÇÃO", "#FFD600", "rgba(255, 214, 0, 0.16)", f"ATENÇÃO ({fmt(saldo_num)}h)", saldo_num
        return 3, "EM DIA", "#00D672", "rgba(0, 214, 114, 0.14)", f"NORMAL ({fmt(saldo_num)}h)", saldo_num


EQUIPAMENTOS_OCULTOS = {"EMP-012", "90-EMP-012"}

mapa_rodizio = {}
if not df_rodizio.empty:
    df_rodizio.columns = [norm_txt(c) for c in df_rodizio.columns]
    for _, rr in df_rodizio.iterrows():
        per_r = norm_txt(_get_col_ci(rr, "PERIODO", default=""))
        eq_r = str(_get_col_ci(rr, "EQUIPAMENTO", "TAG", default="")).strip().upper()
        if not eq_r or eq_r in ["NAN", "NONE", "EQUIPAMENTO"]:
            continue
        posto_r = str(_get_col_ci(rr, "POSTO_OFICIAL", default="")).strip().upper()
        esc_r = str(_get_col_ci(rr, "STATUS_ESCALA", default="")).strip().upper()
        ch_eq = norm_tag_equip(eq_r)
        if per_r.startswith(norm_txt(turno_op_periodo)[:5]) or ch_eq not in mapa_rodizio:
            mapa_rodizio[ch_eq] = {"tag_orig": eq_r, "posto": posto_r, "escala": esc_r}

lista_preventiva_inspecao = []
mapa_prev = {}
if not df_prev_insp.empty:
    df_prev_insp.columns = [norm_txt(c) for c in df_prev_insp.columns]
    for _, rp in df_prev_insp.iterrows():
        tag_p = str(_get_col_ci(rp, "TAG", "EQUIPAMENTO", default="")).strip().upper()
        if not tag_p or tag_p in ["NAN", "NONE", "TAG", "EQUIPAMENTO"] or tag_p in EQUIPAMENTOS_OCULTOS or "EMP-012" in tag_p:
            continue
        tipo_raw = str(_get_col_ci(rp, "TIPO_EQUIPAMENTO", "TIPO", default="Outros")).strip() or "Outros"
        cls_id, ord_cls, tipo_limpo = classificar_classe_equip(tipo_raw, tag_p)

        horim_raw = str(_get_col_ci(rp, "HORIMETRO_ATUAL", "HORIMETRO", default="--")).strip()
        horim_fmt = fmt_horim(horim_raw)
        is_dia = ("/" in horim_raw) or cls_id in ["talha", "bike"]

        meta_prev_fmt = fmt_horim(_get_col_ci(rp, "META_PREVENTIVA", default="--"))
        saldo_prev_raw = str(_get_col_ci(rp, "SALDO_PREVENTIVA", default="--")).strip()
        alerta_prev_raw = str(_get_col_ci(rp, "ALERTA_PREVENTIVA", default="--")).strip()
        sev_p, st_p, cor_p, bg_p, alerta_p_txt, saldo_p_num = classificar_manut_item(alerta_prev_raw, saldo_prev_raw, is_dia)

        meta_insp_fmt = fmt_horim(_get_col_ci(rp, "META_INSPECAO_125H", "META_INSPECAO", default="--"))
        saldo_insp_raw = str(_get_col_ci(rp, "SALDO_INSPECAO_125H", "SALDO_INSPECAO", default="--")).strip()
        alerta_insp_raw = str(_get_col_ci(rp, "ALERTA_INSPECAO_125H", "ALERTA_INSPECAO", default="SEM META")).strip()
        sev_i, st_i, cor_i, bg_i, alerta_i_txt, saldo_i_num = classificar_manut_item(alerta_insp_raw, saldo_insp_raw, False)

        disp_p = norm_txt(_get_col_ci(rp, "DISPONIBILIDADE", default="ONLINE"))
        st_op_p = norm_txt(_get_col_ci(rp, "STATUS_OPERACIONAL", "STATUS_OPERACAO", default=""))
        off_p = ("OFFLINE" in disp_p) or ("INDISP" in disp_p) or ("MANUT" in st_op_p)

        sev_geral = min(sev_p, sev_i)
        if sev_p <= sev_i:
            foco_tipo, foco_st, foco_cor, foco_bg, foco_alerta, foco_meta, foco_saldo = (
                "Prev.", st_p, cor_p, bg_p, alerta_p_txt, meta_prev_fmt, saldo_p_num
            )
        else:
            foco_tipo, foco_st, foco_cor, foco_bg, foco_alerta, foco_meta, foco_saldo = (
                "Insp.", st_i, cor_i, bg_i, alerta_i_txt, meta_insp_fmt, saldo_i_num
            )

        reg_prev = {
            "tag": tag_p,
            "cls_id": cls_id,
            "ordem_tipo": ord_cls,
            "tipo": tipo_limpo,
            "off": off_p,
            "st_op": st_op_p or ("MANUTENÇÃO" if off_p else "OPERAÇÃO"),
            "horim": horim_fmt,
            "meta_prev": meta_prev_fmt,
            "alerta_prev": alerta_p_txt,
            "st_prev": st_p,
            "cor_prev": cor_p,
            "bg_prev": bg_p,
            "sev_prev": sev_p,
            "saldo_prev_num": saldo_p_num,
            "meta_insp": meta_insp_fmt,
            "alerta_insp": alerta_i_txt,
            "st_insp": st_i,
            "cor_insp": cor_i,
            "bg_insp": bg_i,
            "sev_insp": sev_i,
            "saldo_insp_num": saldo_i_num,
            "sev": sev_geral,
            "foco_tipo": foco_tipo,
            "foco_st": foco_st,
            "foco_cor": foco_cor,
            "foco_bg": foco_bg,
            "foco_alerta": foco_alerta,
            "foco_meta": foco_meta,
            "foco_saldo": foco_saldo,
        }
        lista_preventiva_inspecao.append(reg_prev)
        mapa_prev[norm_tag_equip(tag_p)] = reg_prev

frota = []
hora_ref_equip = ""
if not df_disp_equip.empty:
    df_disp_equip.columns = [norm_txt(c) for c in df_disp_equip.columns]
    for _, rd in df_disp_equip.iterrows():
        tag_d = str(_get_col_ci(rd, "EQUIPAMENTO", "TAG", default="")).strip().upper()
        if not tag_d or tag_d in ["NAN", "NONE", "EQUIPAMENTO", "TAG"] or tag_d in EQUIPAMENTOS_OCULTOS or "EMP-012" in tag_d:
            continue
        tp_raw = str(_get_col_ci(rd, "TIPO", "TIPO_EQUIPAMENTO", default="Outros")).strip()
        cls_id, ord_cls, tp_nome = classificar_classe_equip(tp_raw, tag_d)
        st_disp = norm_txt(_get_col_ci(rd, "STATUS_DISPONIBILIDADE", "DISPONIBILIDADE", default="DISPONIVEL"))
        st_oper = str(_get_col_ci(rd, "STATUS_OPERACIONAL", "STATUS_OPERACAO", default="OPERAÇÃO")).strip().upper()
        att_d = str(_get_col_ci(rd, "ATUALIZADO_EM", default="")).strip()
        if att_d and not hora_ref_equip:
            hora_ref_equip = att_d

        is_off = (
            ("MANUT" in st_disp)
            or ("INDISP" in st_disp)
            or ("OFFLINE" in st_disp)
            or ("MANUT" in norm_txt(st_oper))
            or ("DISPON" not in st_disp and st_disp != "")
        )
        ch_n = norm_tag_equip(tag_d)
        info_p = mapa_prev.get(ch_n, {})
        info_r = mapa_rodizio.get(ch_n, {})
        detalhe_op = st_oper
        if info_r.get("posto") and not is_off:
            detalhe_op = f"{st_oper} • {info_r['posto']}"

        frota.append({
            "tag": tag_d,
            "cls_id": cls_id,
            "ordem_tipo": ord_cls,
            "tipo": tp_nome,
            "off": is_off,
            "st_label": st_oper if is_off else detalhe_op,
            "sev": info_p.get("sev", 4),
            "horim": info_p.get("horim", fmt_horim(_get_col_ci(rd, "HORIMETRO", default="--"))),
        })
elif lista_preventiva_inspecao:
    for info_p in lista_preventiva_inspecao:
        ch_n = norm_tag_equip(info_p["tag"])
        info_r = mapa_rodizio.get(ch_n, {})
        frota.append({
            "tag": info_p["tag"],
            "cls_id": info_p["cls_id"],
            "ordem_tipo": info_p["ordem_tipo"],
            "tipo": info_p["tipo"],
            "off": info_p["off"],
            "st_label": info_p["st_op"] + (f" • {info_r['posto']}" if info_r.get("posto") and not info_p["off"] else ""),
            "sev": info_p["sev"],
            "horim": info_p["horim"],
        })
elif mapa_rodizio:
    for info_r in mapa_rodizio.values():
        tag_r = info_r["tag_orig"]
        if tag_r in EQUIPAMENTOS_OCULTOS or "EMP-012" in tag_r:
            continue
        cls_id, ord_cls, tp_nome = classificar_classe_equip("", tag_r)
        is_off = "MANUT" in norm_txt(info_r["escala"]) or "INDISP" in norm_txt(info_r["escala"])
        frota.append({
            "tag": tag_r,
            "cls_id": cls_id,
            "ordem_tipo": ord_cls,
            "tipo": tp_nome,
            "off": is_off,
            "st_label": f"{info_r['escala']} • {info_r['posto']}".strip(" •"),
            "sev": 4,
            "horim": "--",
        })

frota.sort(key=lambda e: (e["ordem_tipo"], e["tag"]))
equip_disponiveis = [e for e in frota if not e["off"]]
equip_indisponiveis = [e for e in frota if e["off"]]
total_online = len(equip_disponiveis)
total_offline = len(equip_indisponiveis)
total_frota = total_online + total_offline
disp_frota = (total_online / total_frota * 100.0) if total_frota else 0.0
hora_base_equip = hora_ref_equip or hora_att_disp or hora_att_prev or ""

# Contadores globais de Preventiva & Inspeção
qtd_prev_crit = sum(1 for e in lista_preventiva_inspecao if e["sev"] <= 1)
qtd_prev_atenc = sum(1 for e in lista_preventiva_inspecao if e["sev"] == 2)
qtd_prev_emdia = sum(1 for e in lista_preventiva_inspecao if e["sev"] == 3)
qtd_criticos = qtd_prev_crit
txt_base_prev = f"Base {hora_att_prev.split(' ')[1][:5]}" if hora_att_prev and " " in hora_att_prev else ""

# ==============================================================================
# ⚙️ BAFÔMETRO
# ==============================================================================
df_baf = df_bafometro.copy()
lst_ok, lst_troca, lst_pend = [], [], []
hora_base_baf = ""
per_rot = "Madrugada" if agora_br.hour < 8 else ("Manhã" if agora_br.hour < 16 else "Tarde")
letra_v = turno_op_letra

if not df_baf.empty:
    df_baf.columns = [str(c).strip().upper() for c in df_baf.columns]
    col_dh = "DATA_HORA" if "DATA_HORA" in df_baf.columns else df_baf.columns[0]
    vdh = [str(x).strip() for x in df_baf[col_dh].dropna().tolist() if str(x).strip() not in ["", "nan", "None", "DATA_HORA"]]
    if vdh:
        hora_base_baf = vdh[-1].split(" ")[1][:5] if " " in vdh[-1] else vdh[-1][:5]
    c_turno = next((c for c in df_baf.columns if "TURNO" in c), None)
    if c_turno:
        vt = [str(x).strip() for x in df_baf[c_turno].dropna().tolist() if str(x).strip() not in ["", "nan", "None", "TURNO"]]
        if vt: per_rot = vt[-1].capitalize()
    for _, r in df_baf.iterrows():
        colab = str(r.get("COLABORADOR", "")).strip()
        if not colab or colab.upper() in ["NAN", "NONE", "", "COLABORADOR"]:
            continue
        funcao = str(r.get("FUNCAO", r.get("FUNÇÃO", "--"))).strip()
        status = str(r.get("STATUS", "")).strip().upper()
        res = str(r.get("RESULTADO", "")).strip().upper()
        d = {"nome": colab, "funcao": funcao, "status": status, "res": res}
        if any(x in status for x in ["TROCA", "NÃO CADAST", "NAO CADAST"]) or "TROCA" in res: lst_troca.append(d)
        elif any(x in status for x in ["PEND", "FALTA", "NÃO REALIZ", "NAO REALIZ"]) or any(x in res for x in ["PEND", "FALTA"]): lst_pend.append(d)
        elif any(x in status for x in ["REALIZ", "APROV", "OK"]) or any(x in res for x in ["APROV", "OK", "0.00", "0,00", "NEGATIVO"]): lst_ok.append(d)
        else: lst_pend.append(d)
total_baf = len(lst_ok) + len(lst_troca) + len(lst_pend)
aprov_baf_total = len(lst_ok) + len(lst_troca)
conf_baf = (aprov_baf_total / total_baf * 100.0) if total_baf else 0.0


# ==============================================================================
# ⚙️ PEDIDOS ZLE087
# ==============================================================================
@st.cache_data(ttl=45)
def carregar_pedidos_zle087():
    try:
        df, carimbo = carregar_tabela_cega("Status_Pedidos_ZLE087", coluna_chave="FLUXO")
        if df.empty:
            url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet=Status_Pedidos_ZLE087"
            df_raw = pd.read_csv(url, header=None, dtype=str)
            if df_raw.empty:
                return pd.DataFrame(), "--:--"
            idx = None
            for i in range(min(6, len(df_raw))):
                if any("FLUXO" in str(x).strip().upper() for x in df_raw.iloc[i].tolist()):
                    idx = i
                    break
            if idx is None:
                return pd.DataFrame(), "--:--"
            df = df_raw.iloc[idx + 1:].copy()
            df.columns = [str(c).strip().upper() for c in df_raw.iloc[idx].tolist()]
        df.columns = [str(c).strip().upper() for c in df.columns]
        return df, (carimbo if carimbo else "--:--")
    except Exception:
        return pd.DataFrame(), "--:--"


df_pedidos, hora_att_ped = carregar_pedidos_zle087()
pedidos_transf, pedidos_mi = [], []
tot_saldo_transf = tot_saldo_mi = 0.0


def obter_val(reg, obrig, proib=[]):
    for k in reg.index:
        ku = str(k).strip().upper()
        if all(t in ku for t in obrig) and not any(p in ku for p in proib):
            v = reg.get(k)
            if pd.notna(v) and str(v).strip() not in ["", "nan", "None"]:
                return v
    return None


if not df_pedidos.empty:
    for _, r in df_pedidos.iterrows():
        fluxo = str(obter_val(r, ["FLUXO"]) or "").strip().upper()
        destino = str(obter_val(r, ["DESTINO"]) or "").strip()
        if not destino or destino.lower() in ["nan", "none"]:
            continue
        saldo = safe_to_numeric(obter_val(r, ["SALDO"], ["PROX"]) or 0)
        item = {
            "destino": destino,
            "pedido": str(obter_val(r, ["PEDIDO"], ["PROX"]) or "").strip(),
            "material": str(obter_val(r, ["MAT"], ["PROX"]) or "").strip(),
            "qtd_ini": safe_to_numeric(obter_val(r, ["QTD"]) or 0),
            "saldo": saldo,
            "prox": f'{str(obter_val(r, ["PROX", "PED"]) or "--").strip()} • {str(obter_val(r, ["PROX", "MAT"]) or "--").strip()}',
            "is_fim": 0 < saldo <= 100.0,
        }
        if "TRANSF" in fluxo:
            pedidos_transf.append(item); tot_saldo_transf += saldo
        else:
            pedidos_mi.append(item); tot_saldo_mi += saldo
pedidos_transf.sort(key=lambda x: (not x["is_fim"], x["destino"]))
pedidos_mi.sort(key=lambda x: (not x["is_fim"], x["destino"]))
tot_saldo_geral = tot_saldo_transf + tot_saldo_mi


# ==============================================================================
# ⚙️ COMPARATIVO ANUAL (Parametros_Ano + Fechamento_Mes — REGRA EXATA DO MOBILE)
# ==============================================================================
params, data_ref_ano = carregar_parametros_ano()
meses_fechamento = carregar_fechamento_mes()

d_res = max(1, (date(hoje_date.year, 12, 31) - hoje_date).days)
carr_base = params.get("CARREGAMENTO_BASE", 0.0)
prod_base = params.get("PRODUCAO_BASE", 0.0)
meta_est_ano = forcar_par(params.get("META_ESTOQUE_ANO", 3468.0))
if meta_est_ano < 100:
    meta_est_ano = 3468
meta_est = meta_est_ano
carr_dia = params.get("CARREGAMENTO_DIA", 0.0)
prod_dia = params.get("PRODUCAO_DIA", 0.0)
tot_carr = params.get("TOTAL_CARREGAMENTO", 0.0)
tot_prod = params.get("TOTAL_PRODUCAO", 0.0)

if tot_carr > 0:
    ca_at = forcar_par(tot_carr)
elif carr_base > 0:
    ca_at = forcar_par(carr_base + max(vol_hoje, carr_dia))
else:
    ca_at = forcar_par(1604858.0 + vol_hoje)

if tot_prod > 0:
    pa_at = forcar_par(tot_prod)
elif prod_base > 0:
    pa_at = forcar_par(prod_base + max(prod_hoje_calc, prod_dia))
else:
    pa_at = forcar_par(1607494.0 + prod_hoje_calc)

if "DIFERENCA_ESTOQUE" in params:
    dif_est_raw = params["DIFERENCA_ESTOQUE"]
    exp_supera = dif_est_raw >= 0
    df_pc = forcar_par(abs(dif_est_raw))
else:
    exp_supera = ca_at >= pa_at
    df_pc = forcar_par(abs(pa_at - ca_at))

if exp_supera:
    tv, cv = f"+{fmt(df_pc)} t (Expedição Superando)", "#00D672"
else:
    tv, cv = f"+{fmt(df_pc)} t (Produção Superando)", "#FF9F1C"

mdc = forcar_par(5200.0 + (max(0.0, estoque_total - meta_est_ano) / d_res))
ppf = forcar_par(pa_at + (d_res * 5200.0))
pcf = forcar_par(ca_at + ((estoque_total + (d_res * 5200.0)) - meta_est_ano))


def ordena_dest(d):
    n = str(d["destino"]).upper()
    if "MI" in n or "LATAM" in n: return 999999
    try: return int(re.search(r'\d+', n).group())
    except Exception: return 0


# ==============================================================================
# 🎨 CAMADA VISUAL PREMIUM (DARK INDUSTRIAL EXECUTIVE — ZERO SCROLL 100VH)
# ==============================================================================
CSS_EXECUTIVE = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&family=JetBrains+Mono:wght@500;700;800&display=swap'); *, *::before, *::after { box-sizing: border-box; }html, body, [data-testid="stAppViewContainer"], .stApp, [data-testid="stMain"] { background: radial-gradient(circle at 14% 0%, rgba(0, 214, 114, 0.08) 0%, transparent 40%), radial-gradient(circle at 90% 100%, rgba(56, 189, 248, 0.05) 0%, transparent 40%), #060b14 !important; font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif !important; color: #f8fafc; margin: 0 !important; padding: 0 !important; -webkit-font-smoothing: antialiased; }

/* BLOQUEIA ESCURECIMENTO/OPACIDADE DO STREAMLIT NO RERUN */[data-testid="stAppViewBlockContainer"], [data-testid="stMainBlockContainer"], [data-testid="stAppViewContainer"], [data-testid="stVerticalBlock"], [data-testid="stElementContainer"], .element-container, .stMarkdown, .stApp > div { opacity: 1 !important; transition: none !important; filter: none !important; }

/* OCULTA BARRAS E BOTÃO FLUTUANTE "GERENCIAR APLICATIVO" DO STREAMLIT CLOUD */#MainMenu, footer, [data-testid="stHeader"], [data-testid="stFooter"], [data-testid="stToolbar"], [data-testid="stDecoration"], [data-testid="stStatusWidget"], [data-testid="stSidebar"], [data-testid="collapsedControl"], [data-testid="manage-app-button"], button[kind="manageApp"], .stAppDeployButton, div[class*="viewerBadge"], div[class*="StatusWidget"], div[class*="_profileContainer"], div[class*="_link_"], a[href*="share.streamlit.io"], a[href*="streamlit.io"], iframe[title*="streamlit"], [data-testid="stElementContainer"]:has(iframe[title*="streamlit"]) { display: none !important; visibility: hidden !important; opacity: 0 !important; pointer-events: none !important; width: 0 !important; height: 0 !important; margin: 0 !important; padding: 0 !important; position: fixed !important; bottom: -9999px !important; right: -9999px !important; }

/* CAMADA FÍSICA DE COBERTURA NO CANTO INFERIOR DIREITO (NEUTRALIZA BADGE DO HOST) */.st-badge-shield { position: fixed; bottom: 0; right: 0; width: 220px; height: 42px; background: #060b14; z-index: 999999; pointer-events: auto; }[data-testid="stVerticalBlock"], [data-testid="stMainBlockContainer"], .block-container { gap: 0 !important; padding: 0 !important; margin: 0 !important; max-width: 100% !important; }

/* TIPOGRAFIA TABULAR GLOBAL PARA NÚMEROS E TONELADAS */.tnum, .kpi .v, .big, .mini .b, table.tb td, .row b, .up-ts, .lab-val, .shift-val, .ind-pct, .ind-sub, .prev-cnt, .mono { font-variant-numeric: tabular-nums; font-feature-settings: "tnum" 1; }

/* ==========================================================================
   SPLASH DE ATUALIZAÇÃO / CARREGAMENTO EM CSS PURO (FADE-OUT AUTOMÁTICO)
   ========================================================================== */
@keyframes aloveType {0% { max-width: 0; opacity: 0.3; }55% { max-width: 320px; opacity: 1; }100% { max-width: 320px; opacity: 1; }
}
@keyframes aloveBar {0% { width: 8%; }65% { width: 92%; }100% { width: 100%; }
}
@keyframes aloveSplashOut {0%, 62% { opacity: 1; visibility: visible; }100% { opacity: 0; visibility: hidden; pointer-events: none; }
}.alove-splash { position: fixed; inset: 0; z-index: 3000; background: radial-gradient(circle at 50% 45%, #0b2219 0%, #050911 68%); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; pointer-events: none; animation: aloveSplashOut 1.15s cubic-bezier(0.22, 1, 0.36, 1) forwards; }.md:target ~ .alove-splash { display: none !important; }.splash-word { overflow: hidden; white-space: nowrap; font-family: 'JetBrains Mono', monospace; font-size: 2.1rem; font-weight: 800; letter-spacing: 6px; color: #00FF7F; text-shadow: 0 0 22px rgba(0, 214, 114, 0.55); border-right: 3px solid #00D672; padding-right: 6px; animation: aloveType 0.75s steps(10, end) forwards; }.splash-sub { color: #94a3b8; font-size: 0.72rem; font-weight: 700; letter-spacing: 2px; text-transform: uppercase; }.splash-track { width: 220px; height: 4px; border-radius: 999px; background: rgba(148, 163, 184, 0.16); overflow: hidden; }.splash-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, #00D672, #38bdf8); box-shadow: 0 0 12px #00D672; animation: aloveBar 0.85s ease-out forwards; }

/* ==========================================================================
   DESKTOP >= 1280px: TRAVA ZERO-SCROLL 100VW x 100VH REAL SEM CORTES
   ========================================================================== */
@media (min-width: 1280px) {html, body, [data-testid="stAppViewContainer"], .stApp, [data-testid="stMain"], .block-container { width: 100vw !important; height: 100vh !important; max-height: 100vh !important; overflow: hidden !important; }#app { position: fixed; inset: 0; width: 100vw; height: 100vh; overflow: hidden; display: grid; grid-template-columns: 214px minmax(0, 1fr); background: radial-gradient(circle at 12% 0%, rgba(0, 214, 114, 0.07) 0%, transparent 42%), #060b14; z-index: 10; }.dash { height: 100vh; min-height: 0; min-width: 0; padding: 9px 14px 44px 14px; display: grid; grid-template-rows: clamp(50px, 6.4vh, 56px) auto minmax(0, 1.28fr) minmax(0, 1fr); gap: 10px; overflow: hidden; }
}

/* SIDEBAR EXECUTIVA */.sb { background: linear-gradient(180deg, #08121f 0%, #050a12 100%); border-right: 1px solid rgba(0, 214, 114, 0.18); padding: clamp(8px, 1.25vh, 14px) 11px; display: flex; flex-direction: column; justify-content: space-between; height: 100%; min-height: 0; overflow: hidden; z-index: 50; }.sb-logo { display: flex; flex-direction: column; justify-content: center; gap: clamp(6px, 0.95vh, 9px); min-height: clamp(142px, 20.5vh, 164px); padding: 2px 2px clamp(8px, 1.15vh, 11px) 2px; border-bottom: 1px solid rgba(148, 163, 184, 0.12); margin-bottom: clamp(6px, 0.9vh, 10px); flex-shrink: 0; }.sb-eldorado { background: linear-gradient(180deg, rgba(12, 23, 39, 0.95) 0%, rgba(6, 11, 20, 0.98) 100%); border: 1px solid rgba(0, 214, 114, 0.24); border-radius: 10px; padding: clamp(9px, 1.35vh, 13px) 12px; height: clamp(66px, 9.6vh, 80px); display: flex; align-items: center; justify-content: center; box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04), 0 4px 12px rgba(0, 0, 0, 0.28); overflow: hidden; }.sb-eldorado img, .sb-eldorado svg { max-width: 100%; max-height: clamp(44px, 6.4vh, 54px); width: auto; height: auto; object-fit: contain; display: block; filter: drop-shadow(0 0 6px rgba(0, 214, 114, 0.12)); }.sb-brand-div { height: 1px; width: 100%; background: linear-gradient(90deg, transparent, rgba(0, 214, 114, 0.34), rgba(148, 163, 184, 0.20), transparent); flex-shrink: 0; }.sb-alove { display: flex; align-items: center; gap: 10px; padding: 2px 4px; }.sb-alove img { width: clamp(38px, 5.2vh, 46px); height: clamp(38px, 5.2vh, 46px); object-fit: contain; border-radius: 10px; flex-shrink: 0; filter: drop-shadow(0 0 8px rgba(0, 214, 114, 0.25)); }.sb-logo-txt b { display: block; color: #ffffff; font-size: clamp(0.95rem, 1.48vh, 1.06rem); font-weight: 800; letter-spacing: 2px; line-height: 1.15; }.sb-logo-txt small { display: block; color: #94a3b8; font-size: 0.64rem; font-weight: 500; margin-top: 2px; }.sb-nav { display: flex; flex-direction: column; gap: clamp(2px, 0.42vh, 5px); flex: 1; min-height: 0; justify-content: space-between; padding: 2px 0; }.sb-nav a { display: flex; align-items: center; gap: 10px; padding: clamp(5px, 0.78vh, 8px) 10px; border-radius: 9px; color: #cbd5e1 !important; text-decoration: none !important; font-size: clamp(0.75rem, 1.2vh, 0.84rem); font-weight: 600; border: 1px solid transparent; transition: all 0.16s ease; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }.sb-nav a .nav-ico { width: 20px; text-align: center; font-size: 0.88rem; flex-shrink: 0; }.sb-nav a:hover { background: rgba(0, 214, 114, 0.10); border-color: rgba(0, 214, 114, 0.24); color: #ffffff !important; }.sb-nav a.on { background: linear-gradient(90deg, rgba(0, 214, 114, 0.22) 0%, rgba(0, 214, 114, 0.06) 100%); border-color: rgba(0, 214, 114, 0.48); color: #ffffff !important; box-shadow: 0 0 14px rgba(0, 214, 114, 0.18); }.sb-st { flex-shrink: 0; margin-top: clamp(6px, 0.9vh, 10px); border: 1px solid rgba(0, 214, 114, 0.28); border-radius: 10px; padding: clamp(6px, 0.88vh, 9px) 10px; background: rgba(9, 16, 28, 0.85); }.sb-st b { display: flex; align-items: center; gap: 6px; font-size: 0.71rem; font-weight: 800; letter-spacing: 0.3px; }.sb-st small { display: block; color: #94a3b8; font-size: 0.62rem; margin-top: 2px; }

/* TOPBAR COM BADGE TECNOLÓGICO ANIMADO + TURNO EM OPERAÇÃO */
@keyframes pulseBeacon {0% { box-shadow: 0 0 0 0 rgba(0, 214, 114, 0.75); }70% { box-shadow: 0 0 0 8px rgba(0, 214, 114, 0); }100% { box-shadow: 0 0 0 0 rgba(0, 214, 114, 0); }
}
@keyframes scanBeam {0% { transform: translateX(-130%) skewX(-22deg); }55%, 100% { transform: translateX(260%) skewX(-22deg); }
}.hd { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 10px; background: linear-gradient(90deg, #091322 0%, #0b1c24 50%, #091322 100%); border: 1px solid rgba(0, 214, 114, 0.22); border-radius: 12px; padding: 0 14px; min-height: 0; height: 100%; box-shadow: 0 4px 18px rgba(0, 0, 0, 0.35); }.hd-left { justify-self: start; display: flex; align-items: center; min-width: 0; }.hd-tech-badge { position: relative; overflow: hidden; display: inline-flex; align-items: center; gap: 9px; padding: 6px 13px; border-radius: 9px; background: linear-gradient(90deg, rgba(0, 214, 114, 0.13) 0%, rgba(6, 15, 25, 0.92) 100%); border: 1px solid rgba(0, 214, 114, 0.42); box-shadow: 0 0 16px rgba(0, 214, 114, 0.14), inset 0 0 10px rgba(0, 214, 114, 0.06); }.hd-tech-badge::after { content: ""; position: absolute; top: 0; left: 0; width: 45%; height: 100%; background: linear-gradient(90deg, transparent, rgba(0, 255, 127, 0.20), transparent); animation: scanBeam 4.2s ease-in-out infinite; pointer-events: none; }.hd-beacon { width: 9px; height: 9px; border-radius: 50%; background: #00FF7F; flex-shrink: 0; animation: pulseBeacon 2s infinite; }.hd-tech-txt { font-family: 'JetBrains Mono', monospace; font-size: clamp(0.66rem, 0.86vw, 0.77rem); font-weight: 800; letter-spacing: 0.75px; color: #f8fafc; white-space: nowrap; }.hd-tech-txt span { color: #00FF7F; }.hd-center { justify-self: center; display: flex; align-items: center; gap: 10px; color: #f1f5f9; font-size: clamp(0.8rem, 1.18vw, 0.94rem); font-weight: 700; letter-spacing: 0.35px; text-align: center; white-space: nowrap; }.hd-center::before, .hd-center::after { content: ""; width: 18px; height: 1px; background: linear-gradient(90deg, transparent, rgba(0, 214, 114, 0.55)); }.hd-center::after { background: linear-gradient(90deg, rgba(0, 214, 114, 0.55), transparent); }.hd-right-wrap { justify-self: end; display: flex; align-items: center; gap: 8px; }.hd-shift-pill { display: flex; align-items: center; gap: 7px; background: linear-gradient(180deg, rgba(0, 214, 114, 0.14) 0%, rgba(6, 14, 24, 0.9) 100%); border: 1px solid rgba(0, 214, 114, 0.42); border-radius: 9px; padding: 4px 10px; white-space: nowrap; }.hd-shift-lbl { display: block; color: #94a3b8; font-size: 0.55rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.4px; line-height: 1.1; }.hd-shift-val { display: block; color: #00FF7F; font-size: 0.73rem; font-weight: 800; letter-spacing: 0.3px; line-height: 1.15; }.hd-right { display: flex; align-items: center; gap: 9px; background: rgba(6, 11, 20, 0.72); border: 1px solid rgba(148, 163, 184, 0.16); border-radius: 10px; padding: 4px 6px 4px 10px; }.up-meta { text-align: right; line-height: 1.15; }.up-lbl { display: block; color: #94a3b8; font-size: 0.58rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.4px; }.up-ts { color: #f8fafc; font-size: 0.72rem; font-weight: 700; white-space: nowrap; }.btn-ref { width: 28px; height: 28px; border-radius: 7px; border: 1px solid rgba(56, 189, 248, 0.45); background: rgba(56, 189, 248, 0.10); display: flex; align-items: center; justify-content: center; color: #e0f2fe !important; text-decoration: none !important; font-size: 0.84rem; transition: all 0.16s ease; flex-shrink: 0; }.btn-ref:hover { background: rgba(56, 189, 248, 0.25); border-color: #38bdf8; transform: rotate(35deg); }.dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }

/* GRIDS DO DASHBOARD */.r2 { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; min-height: 0; }.r3 { display: grid; grid-template-columns: 5.5fr 3.2fr 3.3fr; gap: 10px; min-height: 0; }.r4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; min-height: 0; }

/* CARDS / PAINÉIS DARK INDUSTRIAL EXECUTIVE */.pn { background: linear-gradient(180deg, #0c1524 0%, #09101c 100%); border: 1px solid rgba(0, 214, 114, 0.18); border-radius: 12px; padding: clamp(7px, 1.05vh, 11px) 12px; box-shadow: 0 6px 20px rgba(0, 0, 0, 0.32), inset 0 1px 0 rgba(255, 255, 255, 0.03); min-width: 0; min-height: 0; overflow: hidden; display: flex; flex-direction: column; }.pn-t { color: #f1f5f9; font-weight: 800; font-size: clamp(0.66rem, 0.85vw, 0.77rem); text-transform: uppercase; letter-spacing: 0.3px; margin-bottom: clamp(4px, 0.65vh, 7px); display: flex; align-items: center; gap: 6px; flex-shrink: 0; padding-right: 18px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }.pn-t small { margin-left: auto; color: #94a3b8; font-weight: 600; font-size: 0.68rem; text-transform: none; letter-spacing: 0; }

/* TILES INTERATIVOS */a.tile { position: relative; text-decoration: none !important; color: inherit !important; cursor: pointer; transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease; }a.tile:hover { transform: translateY(-1px); border-color: rgba(0, 214, 114, 0.58) !important; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.48), 0 0 16px rgba(0, 214, 114, 0.16); }a.tile .exp { position: absolute; top: 8px; right: 10px; color: #64748b; font-size: 0.8rem; line-height: 1; transition: color 0.16s ease, transform 0.16s ease; }a.tile:hover .exp { color: #00D672; transform: scale(1.12); }.flexfill { flex: 1; min-height: 0; min-width: 0; display: flex; flex-direction: column; }.spread-rows { flex: 1; min-height: 0; display: flex; flex-direction: column; justify-content: space-evenly; }

/* KPI CARDS (LINHA 1) */.kpi { border-left: 3px solid var(--c) !important; justify-content: space-between; padding: clamp(6px, 0.9vh, 10px) 12px !important; }.kpi .l { color: #cbd5e1; font-size: clamp(0.61rem, 0.74vw, 0.7rem); text-transform: uppercase; font-weight: 700; letter-spacing: 0.25px; display: flex; align-items: center; gap: 5px; white-space: nowrap; padding-right: 14px; overflow: hidden; text-overflow: ellipsis; }.kpi .v { color: #ffffff; font-size: clamp(1.3rem, 2.15vh, 1.75rem); font-weight: 800; line-height: 1.08; margin: 2px 0; letter-spacing: -0.3px; }.kpi .v span { font-size: 0.78rem; color: #94a3b8; font-weight: 600; }.kpi .s { font-size: 0.68rem; color: var(--c); font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }.bar { width: 100%; height: 5px; background: #132036; border-radius: 999px; overflow: hidden; margin-top: 4px; flex-shrink: 0; }.bar > div { height: 100%; border-radius: 999px; background: var(--c); box-shadow: 0 0 8px var(--c); }

/* COMPONENTES INTERNOS DOS CARDS */.big { color: #ffffff; font-size: clamp(1.2rem, 1.95vh, 1.55rem); font-weight: 800; line-height: 1.08; margin-bottom: 3px; letter-spacing: -0.3px; }.big span { font-size: 0.72rem; color: #94a3b8; font-weight: 600; letter-spacing: 0; }.row { display: flex; justify-content: space-between; align-items: center; gap: 6px; padding: clamp(2px, 0.4vh, 5px) 0; border-bottom: 1px solid rgba(148, 163, 184, 0.08); font-size: clamp(0.7rem, 1.12vh, 0.79rem); color: #e2e8f0; min-width: 0; }.row:last-child { border-bottom: none; }.row > span:first-child { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.row b { color: #ffffff; font-weight: 700; flex-shrink: 0; }.pill { display: inline-flex; align-items: center; justify-content: center; padding: 2px 9px; border-radius: 999px; font-size: 0.64rem; font-weight: 800; letter-spacing: 0.2px; flex-shrink: 0; }

/* PILLS DE LINHAS NO CARD STATUS DA OPERAÇÃO */.lin-mini-wrap { display: inline-flex; align-items: center; gap: 4px; flex-shrink: 0; }.lin-chip { display: inline-flex; align-items: center; gap: 3px; padding: 1px 6px; border-radius: 5px; font-size: 0.61rem; font-weight: 800; border: 1px solid currentColor; }

/* CARD INDICADORES PRINCIPAIS ENRIQUECIDO (GRID 2x2 MINI-CARDS) */.ind-grid { flex: 1; min-height: 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: repeat(2, minmax(0, 1fr)); gap: 8px; }.ind-card { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.14); border-top: 2px solid var(--c); border-radius: 10px; padding: clamp(6px, 0.9vh, 10px) 10px; display: flex; flex-direction: column; justify-content: space-between; min-height: 0; min-width: 0; }.ind-nm { color: #cbd5e1; font-size: clamp(0.6rem, 0.9vh, 0.69rem); font-weight: 700; text-transform: uppercase; letter-spacing: 0.25px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }.ind-pct { color: #ffffff; font-size: clamp(1.14rem, 2vh, 1.48rem); font-weight: 800; line-height: 1.05; margin: 2px 0; }.ind-sub { color: #94a3b8; font-size: clamp(0.6rem, 0.92vh, 0.69rem); font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 2px; }

/* CARD PREVENTIVA & INSPEÇÃO NO DASHBOARD (4º CARD DA FILEIRA INFERIOR) */.prev-kpi-strip { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 5px; margin-bottom: 5px; flex-shrink: 0; }.prev-kpi-box { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.14); border-top: 2px solid var(--c); border-radius: 7px; padding: 3px 6px; display: flex; align-items: center; justify-content: space-between; gap: 4px; }.prev-kpi-box span { font-size: 0.58rem; font-weight: 700; color: #94a3b8; text-transform: uppercase; white-space: nowrap; }.prev-cnt { font-size: 0.86rem; font-weight: 800; color: var(--c); }.prev-row { display: flex; align-items: center; justify-content: space-between; gap: 6px; padding: clamp(2px, 0.35vh, 4px) 0; border-bottom: 1px solid rgba(148, 163, 184, 0.08); font-size: clamp(0.67rem, 1.02vh, 0.75rem); min-width: 0; }.prev-row:last-child { border-bottom: none; }.prev-tag { font-family: 'JetBrains Mono', monospace; font-weight: 800; color: #ffffff; flex-shrink: 0; }.prev-hm { color: #94a3b8; font-size: 0.64rem; font-family: 'JetBrains Mono', monospace; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }.prev-badge { font-size: 0.6rem; font-weight: 800; padding: 1px 6px; border-radius: 5px; border: 1px solid currentColor; white-space: nowrap; flex-shrink: 0; }

/* GRÁFICO SVG CONTAINER */.chart-wrap { flex: 1; min-height: 0; width: 100%; position: relative; display: flex; align-items: stretch; }.chart-leg { display: inline-flex; align-items: center; gap: 12px; margin-left: auto; font-size: 0.7rem; font-weight: 600; color: #cbd5e1; text-transform: none; letter-spacing: 0; }.chart-leg span { display: inline-flex; align-items: center; gap: 5px; }

/* ==========================================================================
   MODAIS COMPACTOS, DENSOS E COM ABAS EM CSS PURO (min(780px, 92vw))
   ========================================================================== */.md { display: none; position: fixed; inset: 0; z-index: 1000; align-items: center; justify-content: center; padding: 16px; background: rgba(3, 7, 14, 0.78); backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px); }.md:target { display: flex; }.md-bg { position: absolute; inset: 0; cursor: default; }.md-box { position: relative; width: min(780px, 92vw); height: auto; max-height: 85vh; display: flex; flex-direction: column; background: linear-gradient(180deg, #0c1524 0%, #09101c 100%); border: 1px solid rgba(0, 214, 114, 0.28); border-radius: 14px; box-shadow: 0 24px 64px rgba(0, 0, 0, 0.82), 0 0 0 1px rgba(255, 255, 255, 0.04) inset; overflow: hidden; z-index: 2; }.md-hd { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 11px 16px; background: rgba(6, 11, 20, 0.75); border-bottom: 1px solid rgba(148, 163, 184, 0.14); flex-shrink: 0; }.md-title { display: flex; align-items: center; gap: 8px; color: #ffffff; font-size: 0.92rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.5px; }.md-extra { margin-left: 8px; padding: 2px 8px; border-radius: 6px; background: rgba(148, 163, 184, 0.12); color: #cbd5e1; font-size: 0.68rem; font-weight: 600; text-transform: none; }.md-x { width: 28px; height: 28px; border-radius: 8px; border: 1px solid rgba(231, 76, 60, 0.55); background: rgba(231, 76, 60, 0.10); color: #f8fafc !important; text-decoration: none !important; display: flex; align-items: center; justify-content: center; font-size: 0.85rem; font-weight: 800; transition: all 0.15s ease; flex-shrink: 0; }.md-x:hover { background: #E74C3C; border-color: #E74C3C; color: #ffffff !important; }.md-body { padding: 13px 16px 15px 16px; overflow-y: auto; overflow-x: hidden; flex: 1; min-height: 0; }

/* SISTEMA DE ABAS EM CSS PURO (EXPEDIÇÃO, PEDIDOS, EQUIPAMENTOS E PREVENTIVA) */.css-tabs { display: flex; flex-direction: column; }.css-tabs > input[type="radio"] { display: none !important; }.tab-bar { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; background: #060b14; padding: 5px; border-radius: 10px; border: 1px solid rgba(148, 163, 184, 0.16); margin-bottom: 10px; }.tab-bar-multi { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; background: #060b14; padding: 5px; border-radius: 10px; border: 1px solid rgba(148, 163, 184, 0.16); margin-bottom: 10px; }.tab-bar-multi .tab-btn { padding: 6px 8px; font-size: 0.72rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }.tab-btn { text-align: center; padding: 7px 12px; border-radius: 7px; font-size: 0.76rem; font-weight: 800; color: #94a3b8; cursor: pointer; transition: all 0.16s ease; border: 1px solid transparent; user-select: none; }.tab-btn:hover { color: #f8fafc; background: rgba(148, 163, 184, 0.08); }.tab-panes > .tab-pane { display: none; }#tab_exp_1:checked ~ .tab-bar label[for="tab_exp_1"], #tab_exp_2:checked ~ .tab-bar label[for="tab_exp_2"], #tab_eq_0:checked ~ .tab-bar-multi label[for="tab_eq_0"], #tab_eq_1:checked ~ .tab-bar-multi label[for="tab_eq_1"], #tab_eq_2:checked ~ .tab-bar-multi label[for="tab_eq_2"], #tab_eq_3:checked ~ .tab-bar-multi label[for="tab_eq_3"], #tab_eq_4:checked ~ .tab-bar-multi label[for="tab_eq_4"], #tab_eq_5:checked ~ .tab-bar-multi label[for="tab_eq_5"], #tab_eq_6:checked ~ .tab-bar-multi label[for="tab_eq_6"] { background: linear-gradient(90deg, rgba(0, 214, 114, 0.22), rgba(0, 214, 114, 0.08)); border-color: rgba(0, 214, 114, 0.52); color: #00FF7F; box-shadow: 0 0 12px rgba(0, 214, 114, 0.15); }#tab_exp_1:checked ~ .tab-panes > .pane-1, #tab_exp_2:checked ~ .tab-panes > .pane-2, #tab_eq_0:checked ~ .tab-panes > .eq-pane-0, #tab_eq_1:checked ~ .tab-panes > .eq-pane-1, #tab_eq_2:checked ~ .tab-panes > .eq-pane-2, #tab_eq_3:checked ~ .tab-panes > .eq-pane-3, #tab_eq_4:checked ~ .tab-panes > .eq-pane-4, #tab_eq_5:checked ~ .tab-panes > .eq-pane-5, #tab_eq_6:checked ~ .tab-panes > .eq-pane-6 { display: block; }#tab_ped_1:checked ~ .tab-bar label[for="tab_ped_1"], #tab_prev_1:checked ~ .tab-bar label[for="tab_prev_1"] { background: linear-gradient(90deg, rgba(255, 159, 28, 0.22), rgba(255, 159, 28, 0.08)); border-color: rgba(255, 159, 28, 0.55); color: #FFD600; }#tab_ped_1:checked ~ .tab-bar label[for="tab_ped_1"] { background: linear-gradient(90deg, rgba(0, 132, 255, 0.24), rgba(0, 132, 255, 0.08)); border-color: rgba(56, 189, 248, 0.55); color: #38bdf8; }#tab_ped_2:checked ~ .tab-bar label[for="tab_ped_2"], #tab_prev_2:checked ~ .tab-bar label[for="tab_prev_2"] { background: linear-gradient(90deg, rgba(0, 214, 114, 0.22), rgba(0, 214, 114, 0.08)); border-color: rgba(0, 214, 114, 0.52); color: #00FF7F; }#tab_ped_1:checked ~ .tab-panes > .pane-1, #tab_ped_2:checked ~ .tab-panes > .pane-2, #tab_prev_1:checked ~ .tab-panes > .pane-1, #tab_prev_2:checked ~ .tab-panes > .pane-2 { display: block; }

/* ELEMENTOS DENSOS DE MODAL */.cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(0, 1fr)); gap: 8px; }.mini { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.16); border-radius: 10px; padding: 8px 11px; text-align: center; }.mini .a { color: #94a3b8; font-size: 0.66rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.4px; }.mini .b { color: #ffffff; font-size: 1.22rem; font-weight: 800; margin-top: 2px; line-height: 1.15; }.sec-lbl { color: #cbd5e1; font-size: 0.7rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.5px; margin: 10px 0 6px 0; padding-left: 7px; border-left: 3px solid #38bdf8; display: flex; align-items: center; justify-content: space-between; }.scroll { max-height: 300px; overflow-y: auto; }table.tb { width: 100%; border-collapse: collapse; font-size: 0.77rem; color: #f8fafc; }table.tb th { color: #94a3b8; font-size: 0.64rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.4px; text-align: center; padding: 6px 6px; border-bottom: 1px solid rgba(148, 163, 184, 0.18); background: rgba(6, 11, 20, 0.55); }table.tb td { padding: 6px 6px; text-align: center; border-bottom: 1px dashed rgba(148, 163, 184, 0.12); }table.tb th:first-child, table.tb td:first-child { text-align: left; }table.tb tr:last-child td { border-bottom: none; }

/* MODAL EXPEDIÇÃO REALIZADA — TURNOS ENRIQUECIDOS */.exp-strip { background: #060b14; border: 1px solid rgba(0, 214, 114, 0.22); border-radius: 10px; padding: 9px 12px; margin-bottom: 10px; }.exp-strip-top { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; font-size: 0.78rem; color: #cbd5e1; margin-bottom: 6px; }.shift-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }.shift-card { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.16); border-radius: 10px; padding: 9px 11px; display: flex; flex-direction: column; gap: 4px; position: relative; }.shift-card.is-live { background: linear-gradient(180deg, rgba(0, 214, 114, 0.11) 0%, #07121e 100%); border: 1.5px solid #00D672; box-shadow: 0 0 16px rgba(0, 214, 114, 0.25), inset 0 0 12px rgba(0, 214, 114, 0.06); }.shift-top { display: flex; align-items: center; justify-content: space-between; gap: 4px; }.shift-nm { color: #e2e8f0; font-size: 0.74rem; font-weight: 800; text-transform: uppercase; }.shift-hr { color: #94a3b8; font-size: 0.65rem; font-weight: 600; font-family: 'JetBrains Mono', monospace; }.badge-live { display: inline-flex; align-items: center; gap: 4px; padding: 2px 6px; border-radius: 999px; background: rgba(0, 214, 114, 0.18); border: 1px solid rgba(0, 214, 114, 0.55); color: #00FF7F; font-size: 0.58rem; font-weight: 800; letter-spacing: 0.3px; white-space: nowrap; }.shift-val { font-size: 1.24rem; font-weight: 800; line-height: 1.15; margin: 1px 0; }.shift-foot { display: flex; justify-content: space-between; align-items: center; font-size: 0.63rem; color: #94a3b8; font-weight: 600; }.dest-empty-bar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; background: #060b14; border: 1px dashed rgba(148, 163, 184, 0.22); border-radius: 10px; padding: 9px 12px; font-size: 0.76rem; color: #94a3b8; }

/* MODAL PRODUÇÃO DE CELULOSE — CABEÇALHO COMPACTO & LAB CARDS */.prod-top-bar { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 10px; }.prod-stat { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.18); border-radius: 10px; padding: 8px 12px; display: flex; align-items: center; justify-content: space-between; gap: 8px; }.prod-stat .ps-l { color: #94a3b8; font-size: 0.68rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.4px; }.prod-stat .ps-v { font-size: 1.32rem; font-weight: 800; color: #ffffff; font-variant-numeric: tabular-nums; }.maq-card { background: linear-gradient(180deg, #0e192b 0%, #09111e 100%); border: 1px solid rgba(148, 163, 184, 0.18); border-radius: 12px; padding: 11px 13px; margin-bottom: 9px; }.maq-card:last-child { margin-bottom: 0; }.maq-hd { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-bottom: 9px; }.maq-lines { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; font-size: 0.75rem; color: #cbd5e1; }.maq-line-pill { display: inline-flex; align-items: center; gap: 5px; background: #060b14; border: 1px solid rgba(56, 189, 248, 0.25); border-radius: 6px; padding: 3px 8px; font-size: 0.72rem; }.lab-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }.lab-box { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.14); border-radius: 9px; padding: 8px 9px; display: flex; flex-direction: column; gap: 3px; }.lab-top { display: flex; align-items: center; justify-content: space-between; gap: 4px; }.lab-nm { font-size: 0.65rem; font-weight: 800; color: #94a3b8; letter-spacing: 0.4px; }.lab-st { font-size: 0.56rem; font-weight: 800; padding: 1px 5px; border-radius: 4px; text-transform: uppercase; }.lab-val { font-size: 1.38rem; font-weight: 800; line-height: 1.1; margin: 2px 0; }.lab-ref { font-size: 0.62rem; color: #64748b; font-weight: 600; }.maq-ft { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-top: 8px; padding-top: 7px; border-top: 1px dashed rgba(148, 163, 184, 0.14); font-size: 0.72rem; color: #94a3b8; }

/* BADGES DE DISPONIBILIDADE DE EQUIPAMENTOS POR CLASSE */.eq-badge-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(172px, 1fr)); gap: 8px; margin-bottom: 10px; }.eq-badge { display: flex; flex-direction: column; gap: 3px; padding: 8px 10px; border-radius: 9px; background: #060b14; border: 1px solid rgba(0, 214, 114, 0.34); border-left: 3px solid #00D672; }.eq-badge.is-off { background: rgba(231, 76, 60, 0.08); border-color: rgba(231, 76, 60, 0.48); border-left: 3px solid #E74C3C; }.eq-tag { display: flex; align-items: center; justify-content: space-between; font-family: 'JetBrains Mono', monospace; font-size: 0.76rem; font-weight: 800; color: #ffffff; }.eq-meta { font-size: 0.65rem; color: #cbd5e1; font-weight: 700; display: flex; justify-content: space-between; align-items: center; gap: 4px; }

/* MODAIS PANORÂMICOS EXECUTIVOS (ESTOQUE EWM 1080px + PRODUÇÃO VS EXPEDIÇÃO 1040px) */.md-wide-est { width: min(1080px, 95vw) !important; max-height: 91vh !important; }.md-wide-ano { width: min(1040px, 95vw) !important; max-height: 91vh !important; }

/* MODAL ESTOQUE FÍSICO + PLANTA BAIXA EWM (2 COLUNAS LADO A LADO) */.est-split { display: grid; grid-template-columns: 42fr 58fr; gap: 12px; align-items: start; }.est-panel { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.14); border-radius: 11px; padding: 9px 10px; min-width: 0; }.ewm-leg { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 8px; font-size: 0.62rem; font-weight: 700; color: #cbd5e1; text-transform: none; letter-spacing: 0; }.ewm-leg span { display: inline-flex; align-items: center; gap: 4px; }.ewm-blueprint { background: radial-gradient(circle at 50% 50%, rgba(56, 189, 248, 0.05) 0%, transparent 70%), repeating-linear-gradient(0deg, rgba(148, 163, 184, 0.035) 0px, rgba(148, 163, 184, 0.035) 1px, transparent 1px, transparent 16px), repeating-linear-gradient(90deg, rgba(148, 163, 184, 0.035) 0px, rgba(148, 163, 184, 0.035) 1px, transparent 1px, transparent 16px), #050911; border: 1px solid rgba(56, 189, 248, 0.24); border-radius: 10px; padding: 8px; }.ewm-grid { display: grid; grid-template-columns: 24px minmax(0, 1fr) 30px minmax(0, 1fr); grid-template-rows: repeat(9, minmax(38px, auto)); gap: 5px; align-items: stretch; }.ewm-side-tag { display: flex; align-items: center; justify-content: center; border-radius: 6px; writing-mode: vertical-rl; transform: rotate(180deg); font-size: 0.56rem; font-weight: 800; letter-spacing: 0.9px; text-transform: uppercase; text-align: center; padding: 4px 2px; }.ewm-portao { grid-column: 1; grid-row: 1 / span 2; background: rgba(56, 189, 248, 0.10); border: 1px solid rgba(56, 189, 248, 0.40); color: #7dd3fc; }.ewm-linprod { grid-column: 1; grid-row: 4 / span 4; background: rgba(0, 214, 114, 0.10); border: 1px solid rgba(0, 214, 114, 0.38); color: #6ee7b7; }.ewm-corridor { grid-column: 3; grid-row: 1 / span 9; position: relative; border-radius: 7px; background: linear-gradient(180deg, rgba(15, 23, 42, 0.95) 0%, rgba(10, 16, 28, 0.98) 100%); border: 1px dashed rgba(148, 163, 184, 0.28); display: flex; flex-direction: column; align-items: center; justify-content: space-between; padding: 6px 2px; overflow: hidden; }.ewm-corridor::before { content: ""; position: absolute; top: 24px; bottom: 24px; left: 50%; border-left: 1.5px dashed rgba(255, 214, 0, 0.32); transform: translateX(-50%); pointer-events: none; }.ewm-corridor-txt { position: relative; z-index: 1; writing-mode: vertical-rl; transform: rotate(180deg); font-size: 0.56rem; font-weight: 800; letter-spacing: 1.2px; color: #94a3b8; text-transform: uppercase; background: #0c1424; padding: 6px 2px; border-radius: 4px; }.ewm-adm { grid-column: 4; grid-row: 1; background: linear-gradient(180deg, #161f2e 0%, #101723 100%); border: 1px solid #334155; border-radius: 7px; display: flex; align-items: center; justify-content: center; text-align: center; padding: 4px 6px; color: #94a3b8; font-size: 0.6rem; font-weight: 800; letter-spacing: 0.4px; text-transform: uppercase; }.ewm-c34-wrap { grid-column: 4; grid-row: 4 / span 2; display: grid; grid-template-columns: 1fr 1fr; gap: 5px; padding: 3px; border-radius: 8px; background: rgba(56, 189, 248, 0.05); border: 1px dashed rgba(56, 189, 248, 0.26); }.ewm-bay { border-radius: 7px; padding: 4px 7px; border: 1px solid var(--bc); border-left: 3px solid var(--bc); background: var(--bg); display: flex; flex-direction: column; justify-content: center; gap: 2px; min-width: 0; transition: transform 0.14s ease, box-shadow 0.14s ease; }.ewm-bay:hover { transform: translateY(-1px); box-shadow: 0 0 10px rgba(0, 0, 0, 0.5); }.ewm-bay-top { display: flex; align-items: center; justify-content: space-between; gap: 4px; min-width: 0; }.ewm-bay-code { font-family: 'JetBrains Mono', monospace; font-size: 0.72rem; font-weight: 800; color: #ffffff; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }.ewm-bay-st { font-size: 0.54rem; font-weight: 800; padding: 1px 5px; border-radius: 4px; border: 1px solid var(--bc); color: var(--bc); background: rgba(6, 11, 20, 0.72); white-space: nowrap; flex-shrink: 0; letter-spacing: 0.2px; }.ewm-bay-load { display: flex; align-items: center; justify-content: space-between; gap: 4px; font-size: 0.66rem; font-family: 'JetBrains Mono', monospace; }.ewm-bay-mat { color: #e2e8f0; font-weight: 800; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }.ewm-bay-ton { color: var(--bc); font-weight: 800; white-space: nowrap; flex-shrink: 0; }.ewm-c34-wrap .ewm-bay { padding: 5px 6px; }.ewm-c34-wrap .ewm-bay-st { font-size: 0.5rem; padding: 1px 4px; }.ewm-c34-wrap .ewm-bay-load { font-size: 0.62rem; }.ewm-footer { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; margin-top: 7px; padding-top: 7px; border-top: 1px dashed rgba(148, 163, 184, 0.22); }

/* MODAL PRODUÇÃO VS EXPEDIÇÃO UNIFICADO (SEM ABAS — 4 KPIs + GRÁFICO + TABELA MENSAL) */.ano-kpi-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-bottom: 11px; }.ano-kpi { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.16); border-left: 3px solid var(--c); border-radius: 10px; padding: 9px 11px; display: flex; flex-direction: column; justify-content: space-between; gap: 3px; min-width: 0; }.ano-kpi .ak-l { color: #94a3b8; font-size: 0.63rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.35px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }.ano-kpi .ak-v { color: #ffffff; font-size: 1.28rem; font-weight: 800; line-height: 1.12; }.ano-kpi .ak-s { color: #94a3b8; font-size: 0.67rem; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }.ano-split { display: grid; grid-template-columns: 52fr 48fr; gap: 12px; align-items: start; }.ano-card { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.14); border-radius: 11px; padding: 10px 11px; min-width: 0; }.ano-bar-list { display: flex; flex-direction: column; gap: 2.5px; }.ano-m-row { display: grid; grid-template-columns: 82px minmax(0, 1fr); align-items: center; gap: 6px; padding: 2px 5px; border-radius: 6px; border: 1px solid transparent; }.ano-m-row.is-now { background: rgba(0, 214, 114, 0.09); border-color: rgba(0, 214, 114, 0.38); }.ano-m-lbl { display: inline-flex; align-items: center; gap: 4px; font-family: 'JetBrains Mono', monospace; font-size: 0.68rem; font-weight: 800; color: #e2e8f0; white-space: nowrap; }.ano-now-tag { font-size: 0.5rem; font-weight: 800; padding: 1px 4px; border-radius: 4px; background: rgba(0, 214, 114, 0.22); border: 1px solid rgba(0, 214, 114, 0.55); color: #00FF7F; letter-spacing: 0.2px; }.ano-m-bars { display: flex; flex-direction: column; gap: 2px; min-width: 0; }.ano-m-track { display: grid; grid-template-columns: minmax(0, 1fr) 64px; align-items: center; gap: 6px; }.ano-m-rail { height: 6px; border-radius: 999px; background: #101b2e; overflow: hidden; }.ano-m-fill { height: 100%; border-radius: 999px; }.ano-m-num { font-family: 'JetBrains Mono', monospace; font-size: 0.62rem; font-weight: 700; text-align: right; white-space: nowrap; line-height: 1.1; }table.tb tr.row-atual td { background: rgba(0, 214, 114, 0.09); }table.tb tr.row-total td { background: rgba(56, 189, 248, 0.10); border-top: 1.5px solid rgba(56, 189, 248, 0.38); font-weight: 800; color: #ffffff; }

/* SCROLLBAR FINA EXECUTIVA (APENAS INTERNA AOS MODAIS) */::-webkit-scrollbar { width: 6px; height: 6px; }::-webkit-scrollbar-track { background: #060b14; }::-webkit-scrollbar-thumb { background: #1e293b; border-radius: 999px; }::-webkit-scrollbar-thumb:hover { background: #334155; }

/* ==========================================================================
   RESPONSIVIDADE < 1280px (TABLET / JANELA REDUZIDA SEM QUEBRA DE ABAS)
   ========================================================================== */
@media (max-width: 1279px) {#app { display: flex; flex-direction: column; min-height: 100vh; width: 100%; }.sb { position: sticky; top: 0; width: 100%; height: auto; border-right: none; border-bottom: 1px solid rgba(0, 214, 114, 0.22); padding: 8px 12px; gap: 8px; }.sb-logo { flex-direction: row; align-items: center; justify-content: space-between; min-height: auto; margin-bottom: 0; padding-bottom: 6px; gap: 10px; }.sb-eldorado { height: 42px; padding: 5px 10px; }.sb-eldorado img, .sb-eldorado svg { max-height: 30px; }.sb-brand-div { display: none; }.sb-nav { flex-direction: row; justify-content: flex-start; overflow-x: auto; gap: 6px; padding-bottom: 2px; }.sb-st { display: none; }.dash { padding: 10px 12px 54px 12px; display: flex; flex-direction: column; gap: 10px; }.hd { grid-template-columns: 1fr; justify-items: center; padding: 10px 12px; gap: 8px; }.hd-left, .hd-right-wrap { justify-self: center; flex-wrap: wrap; justify-content: center; }.r2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }.r3 { grid-template-columns: 1fr; }.r4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }.chart-wrap { min-height: 220px; }.lab-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }.shift-grid { grid-template-columns: 1fr; }.est-split, .ano-split { grid-template-columns: 1fr; }.ano-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
"""


# ==============================================================================
# 🖨️ COMPONENTES VISUAIS & HELPERS DE RENDERIZAÇÃO
# ==============================================================================
def pill(txt, cor, fg="#060b14"):
    return f'<span class="pill" style="background:{cor};color:{fg};">{esc(txt)}</span>'


def ind_card(ico, nome, pct, cor, sub_abs):
    p = max(0.0, min(100.0, float(pct)))
    return (
        f'<div class="ind-card" style="--c:{cor};">'
        f'<div class="ind-nm">{ico} {esc(nome)}</div>'
        f'<div class="ind-pct" style="color:{cor};">{p:.0f}%</div>'
        f'<div class="bar" style="--c:{cor};height:5px;margin:2px 0;"><div style="width:{p:.1f}%"></div></div>'
        f'<div class="ind-sub">{esc(sub_abs)}</div>'
        f'</div>'
    )


def ktile(href, titulo, ico, valor, unid, sub, cor, pct=None):
    barra = f'<div class="bar"><div style="width:{pct:.0f}%"></div></div>' if pct is not None else '<div style="height:5px;margin-top:4px;"></div>'
    return (
        f'<a class="pn kpi tile" href="#{href}" style="--c:{cor};"><span class="exp">⤢</span>'
        f'<div class="l"><span>{ico}</span>{titulo}</div>'
        f'<div class="v">{valor} <span>{unid}</span></div>'
        f'<div class="s">{sub}</div>{barra}</a>'
    )


def tile(href, titulo, ico, corpo, cor="rgba(0, 214, 114, 0.18)", extra_hd=""):
    return (
        f'<a class="pn tile" href="#{href}" style="border-color:{cor};"><span class="exp">⤢</span>'
        f'<div class="pn-t"><span>{ico}</span>{titulo}{extra_hd}</div>'
        f'<div class="flexfill">{corpo}</div></a>'
    )


def box(titulo, ico, corpo, cor="rgba(0, 214, 114, 0.18)"):
    return (
        f'<div class="pn" style="border-color:{cor};">'
        f'<div class="pn-t" style="padding-right:0;"><span>{ico}</span>{titulo}</div>'
        f'<div class="flexfill">{corpo}</div></div>'
    )


def modal(id_, titulo, ico, corpo, cor="rgba(0, 214, 114, 0.32)", extra="", sec_id="", box_cls=""):
    ex_html = f'<span class="md-extra">{esc(extra)}</span>' if extra else ""
    anchor_sec = f'<div id="{sec_id}"></div>' if sec_id else ""
    cls_full = f"md-box {box_cls}".strip()
    return (
        f'<div class="md" id="{id_}"><a class="md-bg" href="#sec-topo" aria-label="Fechar"></a>'
        f'<div class="{cls_full}" style="border-color:{cor};">'
        f'<div class="md-hd"><div class="md-title"><span>{ico}</span>{titulo}{ex_html}</div>'
        f'<a class="md-x" href="#sec-topo" title="Fechar">✕</a></div>'
        f'<div class="md-body">{anchor_sec}{corpo}</div></div></div>'
    )


# ---------- GRÁFICO EVOLUÇÃO OPERACIONAL (SVG PROPORCIONAL) ----------
def svg_evolucao():
    sh, so = serie_expedicao(hoje_date), serie_expedicao(ontem_date)
    W, H, L, B, T = 720, 248, 42, 22, 10
    ymax = max([p[1] for p in sh + so] + [prev_carr * 0.0, 1000.0])
    step = 1000 if ymax <= 6000 else 2000
    ymax = (int(ymax // step) + 1) * step

    def xy_num(p):
        return (L + p[0] / 24.0 * (W - L - 12), T + (H - T - B) * (1 - p[1] / ymax))

    def xy(p):
        px, py = xy_num(p)
        return f"{px:.1f},{py:.1f}"

    g = (
        '<defs>'
        '<linearGradient id="aloveAreaGrad" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#00D672" stop-opacity="0.30"/>'
        '<stop offset="100%" stop-color="#00D672" stop-opacity="0.01"/>'
        '</linearGradient>'
        '</defs>'
    )
    for v in range(0, int(ymax) + 1, int(step)):
        y = T + (H - T - B) * (1 - v / ymax)
        lbl = f"{v // 1000}k" if v > 0 else "0"
        g += (
            f'<line x1="{L}" x2="{W - 12}" y1="{y:.1f}" y2="{y:.1f}" stroke="#16243a" stroke-dasharray="3 3"/>'
            f'<text x="{L - 7}" y="{y + 3.5:.1f}" fill="#94a3b8" font-size="10.5" font-weight="600" text-anchor="end">{lbl}</text>'
        )
    for h in range(0, 25, 4):
        x = L + h / 24.0 * (W - L - 12)
        g += f'<text x="{x:.1f}" y="{H - 5}" fill="#94a3b8" font-size="10.5" font-weight="600" text-anchor="middle">{h:02d}h</text>'

    ph = " ".join(xy(p) for p in sh)
    po = " ".join(xy(p) for p in so)
    area = f'{ph} {xy((sh[-1][0], 0))} {xy((0, 0))}'
    lx, ly = xy_num(sh[-1])
    ponto_atual = f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="4" fill="#00D672" stroke="#060b14" stroke-width="1.5"/>' if len(sh) > 1 else ""
    return (
        f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMid meet" style="width:100%;height:100%;display:block;">{g}'
        f'<polygon points="{area}" fill="url(#aloveAreaGrad)"/>'
        f'<polyline points="{po}" fill="none" stroke="#38bdf8" stroke-width="2" stroke-dasharray="5 4"/>'
        f'<polyline points="{ph}" fill="none" stroke="#00D672" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>'
        f'{ponto_atual}</svg>'
    )


grafico = (svg_evolucao() if lins_exp else '<div style="color:#64748b;margin:auto;font-size:.82rem;">Sem dados de expedição.</div>')
leg_inline = (
    '<span class="chart-leg">'
    '<span><i class="dot" style="background:#00D672;width:8px;height:8px;"></i>Hoje</span>'
    '<span><i class="dot" style="background:#38bdf8;width:8px;height:8px;"></i>Ontem</span>'
    '</span>'
)

# ---------- STATUS DA OPERAÇÃO (SEM TRANSBORDO — 7 LINHAS UNIFORMES) ----------
cor_baf = "#00D672" if not lst_pend else "#E74C3C"
n_prod_ok = "Operacional" if prod_hoje_calc > 0 and not any(m.get("desclassificando") for m in dados_maquinas.values() if m) else ("Atenção" if prod_hoje_calc > 0 else "Parado")

chips_linhas_dash = '<span class="lin-mini-wrap">' + "".join(
    f'<span class="lin-chip" style="color:{status_linhas[l]["cor"]};background:{status_linhas[l]["bg"]};" '
    f'title="Linha {l}: {status_linhas[l]["status"]} ({fmt(status_linhas[l]["ton"])} t)">L{l} ●</span>'
    for l in ["A", "B", "C", "D"]
) + '</span>'

cor_turno_card = "#FF9F1C" if turno_op_folga else "#00FF7F"
txt_turno_card = f"TURNO {turno_op_letra} (FOLGA)" if turno_op_folga else f"TURNO {turno_op_letra} • {turno_op_janela}"

st_rows = [
    ("Produção", n_prod_ok, "#00D672" if n_prod_ok == "Operacional" else ("#FFD600" if n_prod_ok == "Atenção" else "#E74C3C")),
    ("Expedição", "Operacional" if vol_hoje > 0 else "Sem carga", "#00D672" if vol_hoje > 0 else "#FFD600"),
    ("Pátio", "Normal" if total_veiculos_fisicos > 0 else "Vazio", "#38bdf8" if total_veiculos_fisicos > 0 else "#FFD600"),
    ("Equipamentos", f"{total_online}/{total_frota} disp." if total_offline == 0 else f"{total_offline} indisp.", "#00D672" if total_offline == 0 else "#FF9F1C"),
    ("Bafômetro", f"{conf_baf:.0f}%" if not lst_pend else f"{len(lst_pend)} pend.", "#00D672" if not lst_pend else "#E74C3C"),
]

st_html = (
    '<div class="spread-rows">'
    f'<div class="row"><span>⏱️ Turno em Operação</span>{pill(txt_turno_card, cor_turno_card)}</div>'
    f'<div class="row"><span>⚙️ Linhas Celulose</span>{chips_linhas_dash}</div>'
    + "".join(
        f'<div class="row"><span><span class="dot" style="background:{c};width:7px;height:7px;margin-right:6px;"></span>{n}</span>{pill(t, c)}</div>'
        for n, t, c in st_rows
    )
    + '</div>'
)

# ---------- INDICADORES PRINCIPAIS (4 MINI-CARDS ESTRUTURADOS 2x2) ----------
ind_html = (
    '<div class="ind-grid">'
    + ind_card("🏭", "Meta Produção", pct_prod, "#38bdf8", f"{fmt(prod_hoje_calc)} / {fmt(prev_prod)} t")
    + ind_card("🚚", "Meta Expedição", pct_prog, "#00D672", f"{fmt(vol_hoje)} / {fmt(prev_carr)} t")
    + ind_card("🚜", "Disponib. Equip.", disp_frota, "#a78bfa", f"{total_online} / {total_frota} equip.")
    + ind_card("🩺", "Conform. Bafômetro", conf_baf, cor_baf, f"{aprov_baf_total} / {total_baf} aprov.")
    + '</div>'
)

# ---------- CARD E MODAL PREVENTIVA & INSPEÇÃO (4º CARD DA .r4 + MODAL #md-prev) ----------
top_crit_prev = sorted(
    [e for e in lista_preventiva_inspecao if e["sev"] <= 3],
    key=lambda e: (e["sev"], 0 if e["ordem_tipo"] == 0 else 1, e["ordem_tipo"], e["foco_saldo"], e["tag"])
)[:4]

if top_crit_prev:
    linhas_card_prev = '<div class="spread-rows">' + "".join(
        f'<div class="prev-row">'
        f'<span class="prev-tag">{esc(e["tag"])}</span>'
        f'<span class="prev-hm">{esc(e["horim"])} / {esc(e["foco_meta"])}</span>'
        f'<span class="prev-badge" style="color:{e["foco_cor"]};background:{e["foco_bg"]};">{esc(e["foco_tipo"])} {esc(e["foco_st"])}</span>'
        f'</div>'
        for e in top_crit_prev
    ) + '</div>'
else:
    linhas_card_prev = '<div style="color:#64748b;font-size:.74rem;margin:auto 0;">Sem leituras de preventiva/inspeção.</div>'

prev_card_corpo = (
    f'<div class="prev-kpi-strip">'
    f'<div class="prev-kpi-box" style="--c:#E74C3C;"><span>Crít.</span><b class="prev-cnt">{qtd_prev_crit}</b></div>'
    f'<div class="prev-kpi-box" style="--c:#FFD600;"><span>Atenç.</span><b class="prev-cnt">{qtd_prev_atenc}</b></div>'
    f'<div class="prev-kpi-box" style="--c:#00D672;"><span>Em Dia</span><b class="prev-cnt">{qtd_prev_emdia}</b></div>'
    f'</div>'
    f'{linhas_card_prev}'
)


def _tabela_manut_modal(itens, modo="prev"):
    if not itens:
        return '<div class="dest-empty-bar"><span>Nenhum equipamento monitorado nesta categoria.</span></div>'
    h_meta = "Meta Prev." if modo == "prev" else "Meta 125h"
    linhas = ""
    for e in itens:
        meta_v = e["meta_prev"] if modo == "prev" else e["meta_insp"]
        alerta_v = e["alerta_prev"] if modo == "prev" else e["alerta_insp"]
        st_v = e["st_prev"] if modo == "prev" else e["st_insp"]
        cor_v = e["cor_prev"] if modo == "prev" else e["cor_insp"]
        bg_v = e["bg_prev"] if modo == "prev" else e["bg_insp"]
        sev_v = e["sev_prev"] if modo == "prev" else e["sev_insp"]
        row_bg = "background:rgba(231,76,60,0.06);" if sev_v <= 1 else ("background:rgba(255,214,0,0.04);" if sev_v == 2 else "")
        linhas += (
            f'<tr style="{row_bg}">'
            f'<td><b class="mono">{esc(e["tag"])}</b></td>'
            f'<td style="color:#94a3b8;font-size:.72rem;">{esc(e["tipo"])}</td>'
            f'<td class="mono" style="color:#38bdf8;">{esc(e["horim"])}</td>'
            f'<td class="mono" style="color:#cbd5e1;">{esc(meta_v)}</td>'
            f'<td style="color:{cor_v};font-weight:700;">{esc(alerta_v)}</td>'
            f'<td><span class="prev-badge" style="color:{cor_v};background:{bg_v};">{esc(st_v)}</span></td>'
            f'</tr>'
        )
    return (
        f'<div class="scroll" style="max-height:50vh;">'
        f'<table class="tb"><tr><th>TAG</th><th>Tipo</th><th>Horím. Atual</th><th>{h_meta}</th><th>Alerta</th><th>Status</th></tr>'
        f'{linhas}</table></div>'
    )


ord_prev_tab = sorted(
    lista_preventiva_inspecao,
    key=lambda e: (e["sev_prev"], 0 if e["ordem_tipo"] == 0 else 1, e["ordem_tipo"], e["saldo_prev_num"], e["tag"])
)
ord_insp_tab = sorted(
    lista_preventiva_inspecao,
    key=lambda e: (e["sev_insp"], 0 if e["ordem_tipo"] == 0 else 1, e["ordem_tipo"], e["saldo_insp_num"], e["tag"])
)
qtd_alertas_prev_tab = sum(1 for e in lista_preventiva_inspecao if e["sev_prev"] <= 2)
qtd_alertas_insp_tab = sum(1 for e in lista_preventiva_inspecao if e["sev_insp"] <= 2)

prev_modal_html = (
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini" style="border-color:rgba(231,76,60,0.45);"><div class="a" style="color:#E74C3C;">Vencidos / Críticos</div><div class="b" style="color:#E74C3C;">{qtd_prev_crit}</div></div>'
    f'<div class="mini" style="border-color:rgba(255,214,0,0.45);"><div class="a" style="color:#FFD600;">Próximos / Atenção</div><div class="b" style="color:#FFD600;">{qtd_prev_atenc}</div></div>'
    f'<div class="mini" style="border-color:rgba(0,214,114,0.45);"><div class="a" style="color:#00D672;">Em Dia</div><div class="b" style="color:#00D672;">{qtd_prev_emdia}</div></div>'
    f'<div class="mini"><div class="a">Monitorados</div><div class="b">{len(lista_preventiva_inspecao)}</div></div>'
    f'</div>'
    f'<div class="css-tabs">'
    f'<input type="radio" name="tab_prev_grp" id="tab_prev_1" checked>'
    f'<input type="radio" name="tab_prev_grp" id="tab_prev_2">'
    f'<div class="tab-bar">'
    f'<label class="tab-btn" for="tab_prev_1">🛠️ Preventiva ({qtd_alertas_prev_tab} alertas)</label>'
    f'<label class="tab-btn" for="tab_prev_2">📋 Inspeção ({qtd_alertas_insp_tab} alertas)</label>'
    f'</div>'
    f'<div class="tab-panes">'
    f'<div class="tab-pane pane-1">{_tabela_manut_modal(ord_prev_tab, "prev")}</div>'
    f'<div class="tab-pane pane-2">{_tabela_manut_modal(ord_insp_tab, "insp")}</div>'
    f'</div></div>'
)

# ---------- MODAL PÁTIO DA FÁBRICA (DESTINOS DIRETAMENTE VISÍVEIS) ----------
patio_html = ""
for tit, chv, _, _, cor, ico in mapa_status_colunas:
    lst = destinos_por_status.get(chv, [])
    d = dados_patio[chv]
    if lst:
        linhas = "".join(
            f'<tr><td><b>{esc(i["destino"])}</b></td>'
            f'<td style="color:{cor};font-weight:800;">{i["veic"]}</td>'
            f'<td style="text-align:right;font-weight:700;">{fmt(i["ton"])} t</td></tr>'
            for i in lst
        )
        corpo_dest_etapa = (
            f'<details open style="margin-top:5px;">'
            f'<summary style="color:{cor};font-size:.67rem;font-weight:700;cursor:pointer;">Destinos ativos ({len(lst)})</summary>'
            f'<table class="tb" style="margin-top:4px;"><tr><th>Destino</th><th>Veíc.</th><th style="text-align:right;">Volume</th></tr>{linhas}</table>'
            f'</details>'
        )
    else:
        corpo_dest_etapa = '<div style="color:#64748b;font-size:.7rem;margin-top:3px;">Nenhum veículo nesta etapa no momento.</div>'

    patio_html += (
        f'<div style="border:1px solid rgba(148,163,184,0.16);border-left:4px solid {cor};border-radius:10px;padding:8px 12px;margin-bottom:8px;background:#060b14;">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;">'
        f'<b style="color:#f1f5f9;text-transform:uppercase;font-size:.78rem;">{ico} {tit}</b>'
        f'<span class="tnum" style="color:#fff;font-weight:800;font-size:1.02rem;">{d["veiculos"]} <small style="color:#94a3b8;font-weight:600;font-size:.72rem;">veíc. • {fmt(d["peso"])} t</small></span></div>'
        f'{corpo_dest_etapa}</div>'
    )

txt_pat = f"Base {hora_att_patio.split(' ')[1][:5]}" if hora_att_patio and " " in hora_att_patio else ""
patio_resumo = (
    f'<div class="prod-top-bar">'
    f'<div class="prod-stat"><span class="ps-l">🚛 Veículos Físicos</span><span class="ps-v">{total_veiculos_fisicos}</span></div>'
    f'<div class="prod-stat"><span class="ps-l">⚖️ Carga Disponível</span><span class="ps-v" style="color:#38a9ff;">{fmt(vol_patio_disponivel)} t</span></div>'
    f'</div>'
)


# ---------- MODAL PRODUÇÃO DE CELULOSE (MS1 / MS2 + STATUS Mobile_Linhas INTEGRADO) ----------
def info_conformidade_lab(cor_hex):
    if cor_hex == "#00D672":
        return "CONFORME", "rgba(0, 214, 114, 0.16)", "#00FF7F", 100
    if cor_hex == "#FFD600":
        return "ATENÇÃO", "rgba(255, 214, 0, 0.16)", "#FFD600", 65
    if cor_hex == "#E74C3C":
        return "DESVIO", "rgba(231, 76, 60, 0.18)", "#ff8080", 35
    return "S/ LEITURA", "rgba(148, 163, 184, 0.14)", "#94a3b8", 0


def lab_card_html(rotulo, valor_fmt, cor_k, faixa_txt):
    st_lbl, st_bg, st_fg, pct_b = info_conformidade_lab(cor_k)
    return (
        f'<div class="lab-box" style="border-top:2px solid {cor_k};">'
        f'<div class="lab-top"><span class="lab-nm">{rotulo}</span>'
        f'<span class="lab-st" style="background:{st_bg};color:{st_fg};">{st_lbl}</span></div>'
        f'<div class="lab-val" style="color:{cor_k};">{valor_fmt}</div>'
        f'<div class="bar" style="--c:{cor_k};height:3px;margin-top:2px;"><div style="width:{pct_b}%"></div></div>'
        f'<div class="lab-ref">{faixa_txt}</div>'
        f'</div>'
    )


def pill_linha_modal(letra_id: str, ton_val: float):
    info_l = status_linhas[letra_id]
    ton_show = ton_val if ton_val > 0 else info_l["ton"]
    return (
        f'<span class="maq-line-pill" style="border-color:{info_l["cor"]};">'
        f'<span class="dot" style="background:{info_l["cor"]};width:7px;height:7px;"></span>'
        f'<b>Linha {letra_id}</b>'
        f'<span style="color:{info_l["cor"]};font-weight:800;font-size:.63rem;">{info_l["status"]}</span>'
        f'<b class="tnum" style="color:#38bdf8;">{fmt(ton_show)} t</b>'
        f'</span>'
    )


prod_resumo = (
    f'<div class="prod-top-bar">'
    f'<div class="prod-stat"><span class="ps-l">🏭 Produção Total</span>'
    f'<span class="ps-v">{fmt(prod_hoje_calc)} t <small style="font-size:.72rem;color:#38bdf8;font-weight:700;">({pct_prod:.0f}%)</small></span></div>'
    f'<div class="prod-stat"><span class="ps-l">🎯 Prev. Fechamento</span>'
    f'<span class="ps-v" style="color:#FFD600;">{fmt(prev_prod)} t</span></div>'
    f'</div>'
)

prod_html = ""
for maq in ["MS1", "MS2"]:
    q = dados_maquinas.get(maq, {})
    l1_id, l2_id = ("A", "B") if maq == "MS1" else ("C", "D")
    if not q:
        prod_html += (
            f'<div class="maq-card">'
            f'<div class="maq-hd"><b style="color:#fff;">⚙️ {maq}</b>'
            f'<div class="maq-lines">{pill_linha_modal(l1_id, 0)}{pill_linha_modal(l2_id, 0)}</div></div>'
            f'<div style="color:#94a3b8;font-size:.76rem;">Aguardando leituras laboratoriais da {maq}...</div></div>'
        )
        continue
    t = q["qualidade_tipo"]
    cor_m = "#E74C3C" if t in ["OS", "BQ"] else ("#FFD600" if t == "SQ" else "#00D672")
    iv = viradas_info.get(maq, {})
    c_alv = classificar_kpi(q["alvura"], "alvura")
    c_suj = classificar_kpi(q["sujidade"], "sujidade")
    c_vis = classificar_kpi(q["viscosidade"], "viscosidade")
    c_ph = classificar_kpi(q["ph"], "ph")

    prod_html += (
        f'<div class="maq-card" style="border-left:4px solid {cor_m};">'
        f'<div class="maq-hd">'
        f'<div style="display:flex;align-items:center;gap:8px;">'
        f'<b style="color:#fff;font-size:.96rem;">⚙️ {maq}</b>'
        f'<span style="background:rgba(255,159,28,0.14);border:1px solid rgba(255,159,28,0.4);color:#FF9F1C;font-weight:800;font-size:.72rem;padding:2px 8px;border-radius:6px;">📦 MAT: {esc(q["material"])}</span>'
        f'{pill(t, cor_m)}'
        f'<span class="maq-line-pill" style="border-color:rgba(0,214,114,0.35);">Total: <b class="tnum" style="color:#00D672;">{fmt(q["producao"])} t</b></span>'
        f'</div>'
        f'<div class="maq-lines">'
        f'{pill_linha_modal(l1_id, q["l1"])}'
        f'{pill_linha_modal(l2_id, q["l2"])}'
        f'</div></div>'
        f'<div class="lab-grid">'
        + lab_card_html("ALVURA", f'{fmt(q["alvura"], 2)}%', c_alv, "Faixa ideal: ≥ 88,70%")
        + lab_card_html("SUJIDADE", fmt(q["sujidade"], 2), c_suj, "Faixa ideal: ≤ 2,00")
        + lab_card_html("VISCOSIDADE", fmt(q["viscosidade"]), c_vis, "Faixa ideal: ≥ 680")
        + lab_card_html("pH", fmt(q["ph"], 1), c_ph, "Faixa ideal: 6,0 – 8,0")
        + f'</div>'
        f'<div class="maq-ft">'
        f'<span>🔄 Próx. Mat: <b style="color:#f1f5f9;">{esc(iv.get("prox_mat", "--"))}</b></span>'
        f'<span>⏱️ Prev. Virada: <b style="color:#cbd5e1;">{esc(iv.get("prev_virada", "--"))}</b></span>'
        f'</div></div>'
    )


# ---------- MODAL EXPEDIÇÃO REALIZADA (COM ABAS CSS: VISÃO GERAL vs PLANO ZLE) ----------
def cards_turno(tns, ativo=False):
    if not tns:
        return '<div class="dest-empty-bar"><span>Sem leituras de turno disponíveis.</span></div>'
    n_op = max(1, sum(1 for x in tns if x["s"] != "EM FOLGA"))
    soma_tns = sum(x["v"] for x in tns)
    if ativo:
        base_turno = (total_exp_meta / n_op) if total_exp_meta > 0 else ((prev_carr / n_op) if prev_carr > 0 else max(soma_tns, 1.0))
    else:
        base_turno = max(soma_tns, vol_ontem, 1.0)

    h = ""
    for i, t in enumerate(tns):
        atv = ativo and ((agora_br.hour < 8 and i == 0) or (8 <= agora_br.hour < 16 and i == 1) or (agora_br.hour >= 16 and i == 2))
        folga = (t["s"] == "EM FOLGA")
        if folga:
            pct_t, cor_bar, cor_val, rot_pct = 0.0, "#334155", "#E74C3C", "Escala em folga"
        else:
            pct_t = min(100.0, max(0.0, (t["v"] / base_turno) * 100.0)) if base_turno > 0 else 0.0
            cor_bar = "#00D672" if atv else ("#38bdf8" if t["v"] > 0 else "#334155")
            cor_val = "#00FF7F" if atv else ("#ffffff" if t["v"] > 0 else "#64748b")
            rot_pct = f"{pct_t:.0f}% da ref. turno" if ativo else f"{pct_t:.0f}% do total D-1"

        cls_live = " is-live" if atv else ""
        badge = '<span class="badge-live">● EM ANDAMENTO</span>' if atv else f'<span class="shift-hr">{t["h"]}</span>'
        sub_hr = f'<span class="shift-hr">{t["h"]}</span>' if atv else '<span></span>'

        h += (
            f'<div class="shift-card{cls_live}">'
            f'<div class="shift-top"><span class="shift-nm">{t["letra"]}</span>{badge}</div>'
            f'<div class="shift-val" style="color:{cor_val};">{t["s"]}</div>'
            f'<div class="bar" style="--c:{cor_bar};height:4px;margin-top:2px;"><div style="width:{pct_t:.0f}%"></div></div>'
            f'<div class="shift-foot"><span>{rot_pct}</span>{sub_hr}</div>'
            f'</div>'
        )
    return f'<div class="shift-grid">{h}</div>'


if balanco_destinos:
    rows_dest = ""
    for d in sorted(balanco_destinos, key=ordena_dest, reverse=True):
        n = str(d["destino"]).upper()
        nome = "MI / LATAM" if ("MI" in n or "LATAM" in n) else (f"{n.split('-')[0].strip()} - {n.split('-')[1].strip()}" if len(n.split('-')) >= 2 else n)
        sd = ("0", "#00D672") if d["saldo"] <= 0 and d["realizado"] > 0 else (fmt(d["saldo"]), "#FFD600")
        ca = "#00D672" if d["atingimento"] >= 100 else ("#38bdf8" if d["atingimento"] > 0 else "#64748b")
        p_at = min(100.0, max(0.0, d["atingimento"]))
        rows_dest += (
            f'<tr><td><b>{esc(nome)}</b></td>'
            f'<td style="color:#38bdf8;">{fmt(d["meta"])} t</td>'
            f'<td style="color:#00D672;font-weight:700;">{fmt(d["realizado"])} t</td>'
            f'<td style="color:{sd[1]};">{sd[0]} t</td>'
            f'<td style="min-width:100px;"><div style="display:flex;align-items:center;gap:6px;justify-content:flex-end;">'
            f'<div class="bar" style="--c:{ca};width:48px;height:4px;margin:0;"><div style="width:{p_at:.0f}%"></div></div>'
            f'<span style="color:{ca};font-weight:700;">{d["atingimento"]:.0f}%</span></div></td></tr>'
        )
    tab_plano_zle_html = f'<div class="scroll" style="max-height:46vh;"><table class="tb"><tr><th>Destino</th><th>Plano</th><th>Carregado</th><th>Saldo</th><th style="text-align:right;">Ating.</th></tr>{rows_dest}</table></div>'
else:
    tab_plano_zle_html = '<div class="dest-empty-bar"><span>📋 Nenhum destino ativo no balanço ZLE no momento.</span></div>'

aba_exp_turnos = (
    f'<div class="exp-strip">'
    f'<div class="exp-strip-top">'
    f'<span>Progresso Diário: <b class="tnum" style="color:#fff;">{fmt(vol_hoje)} t</b> de <b class="tnum" style="color:#fff;">{fmt(prev_carr)} t</b> '
    f'<b style="color:#00D672;">({pct_prog:.0f}%)</b></span>'
    f'<span>Ontem (D-1): <b class="tnum" style="color:#38bdf8;">{fmt(vol_ontem)} t</b></span>'
    f'</div>'
    f'<div class="bar" style="--c:#00D672;height:6px;margin:0;"><div style="width:{pct_prog:.0f}%"></div></div>'
    f'</div>'
    f'<div class="sec-lbl" style="border-color:#00D672;margin-top:4px;"><span>Turnos Hoje</span><span style="color:#00FF7F;font-size:.64rem;">Turno em Operação: {turno_op_letra}</span></div>'
    f'{cards_turno(tns_hoje, True)}'
    f'<div class="sec-lbl" style="border-color:#38bdf8;"><span>Turnos Ontem (D-1)</span><span class="tnum" style="color:#94a3b8;font-size:.65rem;">Total: {fmt(vol_ontem)} t</span></div>'
    f'{cards_turno(tns_ontem, False)}'
)

aba_exp_plano = (
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini"><div class="a">Plano Total</div><div class="b">{fmt(total_exp_meta)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(56,189,248,0.4);"><div class="a" style="color:#38bdf8;">Carregado ZLE</div><div class="b" style="color:#38bdf8;">{fmt(total_exp_real)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(255,159,28,0.4);"><div class="a" style="color:#FF9F1C;">Saldo Pendente</div><div class="b" style="color:#FF9F1C;">{fmt(total_exp_falta)} t</div></div>'
    f'</div>'
    f'{tab_plano_zle_html}'
)

exp_html = (
    f'<div class="css-tabs">'
    f'<input type="radio" name="tab_exp_grp" id="tab_exp_1" checked>'
    f'<input type="radio" name="tab_exp_grp" id="tab_exp_2">'
    f'<div class="tab-bar">'
    f'<label class="tab-btn" for="tab_exp_1">📊 Visão Geral &amp; Turnos</label>'
    f'<label class="tab-btn" for="tab_exp_2">📋 Plano vs Expedido (ZLE) ({len(balanco_destinos)})</label>'
    f'</div>'
    f'<div class="tab-panes">'
    f'<div class="tab-pane pane-1">{aba_exp_turnos}</div>'
    f'<div class="tab-pane pane-2">{aba_exp_plano}</div>'
    f'</div></div>'
)


# ---------- MODAL ANÁLISE DE PEDIDOS ZLE087 (ABAS TRANSFERÊNCIA E MI/LATAM) ----------
def tab_pedidos(lst):
    if not lst:
        return '<div style="color:#64748b;text-align:center;padding:14px;font-size:.78rem;">Nenhum pedido ativo neste fluxo.</div>'
    h = '<table class="tb"><tr><th>Destino / Ordem</th><th>Material</th><th>Saldo</th><th>Meta</th><th>Atend.</th><th>Próximo</th></tr>'
    for i in lst:
        m = i["material"].upper()
        cm = "#FF2E2E" if "OS" in m else ("#FF8C00" if "BQ" in m else ("#FFD600" if "SQ" in m else "#00FF7F"))
        pct = min(100.0, max(0.0, (i["qtd_ini"] - i["saldo"]) / i["qtd_ini"] * 100.0)) if i["qtd_ini"] > 0 else 0
        fim = ' <span class="pill" style="background:rgba(255,46,46,.22);color:#ff8080;font-size:.58rem;padding:1px 6px;">FIM</span>' if i["is_fim"] else ""
        h += (
            f'<tr style="{"background:rgba(255,46,46,.07);" if i["is_fim"] else ""}">'
            f'<td><b>{esc(i["destino"])}</b>{fim}<br><small style="color:#64748b;font-size:.66rem;">{esc(i["pedido"])}</small></td>'
            f'<td style="color:{cm};font-weight:800;">{esc(i["material"])}</td>'
            f'<td style="color:{"#FF2E2E" if i["is_fim"] else "#38bdf8"};font-weight:800;">{fmt(i["saldo"])}</td>'
            f'<td>{fmt(i["qtd_ini"])}</td>'
            f'<td style="color:#00FF7F;font-weight:700;">{pct:.0f}%</td>'
            f'<td style="font-size:.68rem;color:#94a3b8;">{esc(i["prox"])}</td></tr>'
        )
    return h + '</table>'


txt_ped = f"Base {hora_att_ped.split(' ')[1][:5]}" if hora_att_ped and " " in hora_att_ped else (f"Base {hora_att_ped[:5]}" if hora_att_ped and hora_att_ped != "--:--" else "")
ped_html = (
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini"><div class="a">Total Pendente</div><div class="b">{fmt(tot_saldo_geral)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(0,132,255,0.45);"><div class="a" style="color:#38bdf8;">🚛 Transf. ({len(pedidos_transf)})</div><div class="b">{fmt(tot_saldo_transf)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(0,214,114,0.45);"><div class="a" style="color:#00D672;">🏢 MI/LATAM ({len(pedidos_mi)})</div><div class="b">{fmt(tot_saldo_mi)} t</div></div>'
    f'</div>'
    f'<div class="css-tabs">'
    f'<input type="radio" name="tab_ped_grp" id="tab_ped_1" checked>'
    f'<input type="radio" name="tab_ped_grp" id="tab_ped_2">'
    f'<div class="tab-bar">'
    f'<label class="tab-btn" for="tab_ped_1">🚛 Transferência ({len(pedidos_transf)})</label>'
    f'<label class="tab-btn" for="tab_ped_2">🏢 MI / LATAM ({len(pedidos_mi)})</label>'
    f'</div>'
    f'<div class="tab-panes">'
    f'<div class="tab-pane pane-1"><div class="scroll" style="max-height:46vh;">{tab_pedidos(pedidos_transf)}</div></div>'
    f'<div class="tab-pane pane-2"><div class="scroll" style="max-height:46vh;">{tab_pedidos(pedidos_mi)}</div></div>'
    f'</div></div>'
)

# ---------- MODAL ESTOQUE FÍSICO + PLANTA BAIXA DO ARMAZÉM (EWM) ----------
def _estilo_status_ewm(status_raw: str):
    st_u = norm_txt(status_raw)
    if "OCUP" in st_u:
        return "OCUPADA", "#FF2E2E", "rgba(255, 46, 46, 0.16)"
    if "CARREG" in st_u:
        return "CARREGANDO", "#FFD600", "rgba(255, 214, 0, 0.16)"
    if "ARMAZ" in st_u:
        return "ARMAZENANDO", "#38bdf8", "rgba(56, 189, 248, 0.16)"
    if "RECEB" in st_u:
        return "RECEBIMENTO", "#38bdf8", "rgba(56, 189, 248, 0.14)"
    return "DISPONÍVEL", "#00FF7F", "rgba(0, 255, 127, 0.07)"


def _render_baia_ewm(chave: str, rotulo_padrao: str, grid_style: str = "", extra_sub: str = ""):
    reg = ewm_posicoes.get(norm_txt(chave)) or ewm_posicoes.get(norm_txt(rotulo_padrao.split("/")[0].strip())) or {}
    nome_show = reg.get("nome") or rotulo_padrao
    st_lbl, cor_b, bg_b = _estilo_status_ewm(reg.get("status", "DISPONÍVEL"))
    mat_show = reg.get("material", "--")
    ton_show = int(reg.get("ton", 0) or 0)

    if ton_show > 0:
        mat_txt = esc(mat_show) if mat_show not in ["", "--"] else (esc(extra_sub) if extra_sub else "CARGA")
        load_html = (
            f'<div class="ewm-bay-load">'
            f'<span class="ewm-bay-mat">{mat_txt}</span>'
            f'<span class="ewm-bay-ton tnum">{fmt(ton_show)} t</span>'
            f'</div>'
        )
    elif extra_sub:
        load_html = f'<div class="ewm-bay-load"><span style="color:#64748b;font-size:.58rem;">{esc(extra_sub)}</span><span></span></div>'
    else:
        load_html = ""

    st_attr = f'{grid_style};--bc:{cor_b};--bg:{bg_b};' if grid_style else f'--bc:{cor_b};--bg:{bg_b};'
    return (
        f'<div class="ewm-bay" style="{st_attr}">'
        f'<div class="ewm-bay-top">'
        f'<span class="ewm-bay-code">{esc(nome_show)}</span>'
        f'<span class="ewm-bay-st">{esc(st_lbl)}</span>'
        f'</div>'
        f'{load_html}'
        f'</div>'
    )


planta_armazem_html = (
    f'<div class="ewm-blueprint">'
    f'<div class="ewm-grid">'
    f'<div class="ewm-side-tag ewm-portao">🚪 PORTÃO</div>'
    f'<div class="ewm-side-tag ewm-linprod">⚙️ LINHA DE PRODUÇÃO</div>'
    + _render_baia_ewm("A01", "A01", "grid-column:2;grid-row:1")
    + _render_baia_ewm("A02", "A02", "grid-column:2;grid-row:2")
    + _render_baia_ewm("A03", "A03", "grid-column:2;grid-row:3")
    + _render_baia_ewm("A04", "A04", "grid-column:2;grid-row:4")
    + _render_baia_ewm("B01", "B01", "grid-column:2;grid-row:5 / span 2", "7 colunas")
    + _render_baia_ewm("B02", "B02", "grid-column:2;grid-row:7")
    + _render_baia_ewm("B03", "B03", "grid-column:2;grid-row:8")
    + _render_baia_ewm("B04", "B04 / ARAME", "grid-column:2;grid-row:9")
    + '<div class="ewm-corridor"><span style="font-size:.66rem;z-index:1;">🚛</span><span class="ewm-corridor-txt">DOCAS • CORREDOR CENTRAL</span><span style="font-size:.66rem;z-index:1;">🚛</span></div>'
    + '<div class="ewm-adm">🏢 SALA DE DESCANÇO / ESCRITÓRIO ADM</div>'
    + _render_baia_ewm("C01", "C01 / ESTAC", "grid-column:4;grid-row:2")
    + _render_baia_ewm("C02", "C02", "grid-column:4;grid-row:3")
    + '<div class="ewm-c34-wrap">'
    + _render_baia_ewm("C03", "C03")
    + _render_baia_ewm("C04", "C04")
    + '</div>'
    + _render_baia_ewm("D01", "D01", "grid-column:4;grid-row:6")
    + _render_baia_ewm("D02", "D02", "grid-column:4;grid-row:7")
    + _render_baia_ewm("D03", "D03", "grid-column:4;grid-row:8")
    + _render_baia_ewm("D04", "D04 / AVA", "grid-column:4;grid-row:9")
    + '</div>'
    + '<div class="ewm-footer">'
    + _render_baia_ewm("AJUS-001", "AJUS-001")
    + _render_baia_ewm("AJUS-002", "AJUS-002")
    + _render_baia_ewm("GR-ZONE", "GR-ZONE", extra_sub="Recebimento")
    + '</div></div>'
)

linhas_est = "".join(
    f'<tr><td>📦 <b>{esc(i["material"])}</b></td>'
    f'<td><span class="pill" style="background:transparent;border:1px solid {CORES_CLASSE.get(i["classe"], "#38bdf8")};color:{CORES_CLASSE.get(i["classe"], "#38bdf8")};">{esc(i["classe"])}</span></td>'
    f'<td style="text-align:right;color:{CORES_CLASSE.get(i["classe"], "#38bdf8")};font-weight:800;">{fmt(i["ton"])} t</td></tr>'
    for i in itens_estoque
) or '<tr><td colspan="3" style="color:#64748b;text-align:center;">Aguardando dados segregados...</td></tr>'

leg_ewm_html = (
    '<span class="ewm-leg">'
    '<span><i class="dot" style="background:#FF2E2E;width:7px;height:7px;"></i>Ocupada</span>'
    '<span><i class="dot" style="background:#FFD600;width:7px;height:7px;"></i>Carregando</span>'
    '<span><i class="dot" style="background:#38bdf8;width:7px;height:7px;"></i>Armazenando</span>'
    '<span><i class="dot" style="background:#00FF7F;width:7px;height:7px;"></i>Disponível</span>'
    '</span>'
)

est_html = (
    f'<div class="exp-strip" style="border-color:rgba(0,255,127,0.25);margin-bottom:8px;">'
    f'<div class="exp-strip-top"><span>Ocupação do Armazém: <b class="tnum" style="color:#fff;">{fmt(estoque_total)} t</b> de <b class="tnum" style="color:#fff;">{fmt(CAPACIDADE_MAX_ARMAZEM)} t</b></span>'
    f'<b class="tnum" style="color:#00FF7F;">{pct_ocup:.1f}%</b></div>'
    f'<div class="bar" style="--c:#00FF7F;height:6px;margin:0;"><div style="width:{pct_ocup:.1f}%"></div></div>'
    f'</div>'
    f'<div class="cols" style="margin-bottom:8px;">'
    f'<div class="mini" style="border-color:rgba(0,255,127,0.4);"><div class="a" style="color:#00FF7F;">On-Grade (EQ)</div><div class="b">{fmt(tot_on)} t <small style="font-size:.66rem;color:#94a3b8;">({pct_on:.0f}%)</small></div></div>'
    f'<div class="mini" style="border-color:rgba(255,140,0,0.4);"><div class="a" style="color:#FF8C00;">Off-Grade</div><div class="b">{fmt(tot_off)} t <small style="font-size:.66rem;color:#94a3b8;">({pct_off:.0f}%)</small></div></div>'
    f'<div class="mini" style="border-color:rgba(56,189,248,0.4);"><div class="a" style="color:#38bdf8;">GR-ZONE (Receb.)</div><div class="b" style="color:#38bdf8;">{fmt(gr_zone_ton)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(255,214,0,0.4);"><div class="a" style="color:#FFD600;">Áreas de Ajuste</div><div class="b" style="color:#FFD600;">{fmt(ajuste_total_ton)} t</div><div style="font-size:.58rem;color:#94a3b8;margin-top:1px;" class="tnum">AJ1: {fmt(ajus1_ton)}t • AJ2: {fmt(ajus2_ton)}t</div></div>'
    f'</div>'
    f'<div style="display:flex;height:5px;border-radius:999px;overflow:hidden;background:#132036;margin-bottom:10px;">'
    f'<div style="width:{pct_on:.1f}%;background:#00FF7F;"></div>'
    f'<div style="width:{pct_off:.1f}%;background:linear-gradient(90deg,#FFD600,#FF8C00,#FF2E2E);"></div></div>'
    f'<div class="est-split">'
    f'<div class="est-panel">'
    f'<div class="sec-lbl" style="border-color:#00FF7F;margin-top:0;"><span>📦 Materiais Segregados ({len(itens_estoque)})</span><span class="tnum" style="color:#94a3b8;font-size:.64rem;">{fmt(estoque_total)} t</span></div>'
    f'<div class="scroll" style="max-height:54vh;"><table class="tb"><tr><th>Material</th><th>Classe</th><th style="text-align:right;">Volume</th></tr>{linhas_est}</table></div>'
    f'</div>'
    f'<div class="est-panel">'
    f'<div class="sec-lbl" style="border-color:#38bdf8;margin-top:0;flex-wrap:wrap;gap:6px;"><span>🗺️ Mapa Esquemático (EWM)</span>{leg_ewm_html}</div>'
    f'{planta_armazem_html}'
    f'</div>'
    f'</div>'
)

# ---------- MODAL DISPONIBILIDADE DE EQUIPAMENTOS (SEGREGADO POR TIPO COM ABAS CSS) ----------
grupos_equip = {}
for eq in frota:
    grupos_equip.setdefault(eq["cls_id"], []).append(eq)

abas_equip_ativas = []
for cls_id, ico_c, nome_c in CLASSES_EQUIP_ORDEM:
    if grupos_equip.get(cls_id):
        abas_equip_ativas.append((cls_id, ico_c, nome_c, grupos_equip[cls_id]))
if grupos_equip.get("outros"):
    abas_equip_ativas.append(("outros", "⚙️", "Outros", grupos_equip["outros"]))

if abas_equip_ativas:
    radios_eq = ""
    labels_eq = ""
    panes_eq = ""
    for idx_e, (cls_id, ico_c, nome_c, lista_c) in enumerate(abas_equip_ativas):
        chk = " checked" if idx_e == 0 else ""
        radios_eq += f'<input type="radio" name="tab_eq_grp" id="tab_eq_{idx_e}"{chk}>'
        labels_eq += f'<label class="tab-btn" for="tab_eq_{idx_e}">{ico_c} {esc(nome_c)} ({len(lista_c)})</label>'

        indisp_c = [x for x in lista_c if x["off"]]
        disp_c = [x for x in lista_c if not x["off"]]

        bloco_c = ""
        if indisp_c:
            cards_ind = '<div class="eq-badge-grid">' + "".join(
                f'<div class="eq-badge is-off">'
                f'<div class="eq-tag"><span>🔴 {esc(e["tag"])}</span><span style="color:#ff8080;font-size:.6rem;">INDISP.</span></div>'
                f'<div class="eq-meta"><span style="color:#FCA5A5;">{esc(e["st_label"])}</span></div>'
                f'</div>'
                for e in indisp_c
            ) + '</div>'
            bloco_c += f'<div class="sec-lbl" style="border-color:#E74C3C;margin-top:2px;"><span>🔴 Indisponíveis / Manutenção ({len(indisp_c)})</span></div>{cards_ind}'

        if disp_c:
            cards_ok = '<div class="eq-badge-grid">' + "".join(
                f'<div class="eq-badge">'
                f'<div class="eq-tag"><span>🟢 {esc(e["tag"])}</span><span style="color:#00FF7F;font-size:.6rem;">ONLINE</span></div>'
                f'<div class="eq-meta"><span>{esc(e["st_label"])}</span></div>'
                f'</div>'
                for e in disp_c
            ) + '</div>'
            bloco_c += f'<div class="sec-lbl" style="border-color:#00D672;margin-top:{"2px" if not indisp_c else "8px"};"><span>🟢 Disponíveis / Em Operação ({len(disp_c)})</span></div>{cards_ok}'
        else:
            bloco_c += '<div class="dest-empty-bar"><span>Nenhum equipamento disponível nesta classe no momento.</span></div>'

        panes_eq += f'<div class="tab-pane eq-pane-{idx_e}">{bloco_c}</div>'

    abas_equip_html = (
        f'<div class="css-tabs">'
        f'{radios_eq}'
        f'<div class="tab-bar-multi">{labels_eq}</div>'
        f'<div class="tab-panes">{panes_eq}</div>'
        f'</div>'
    )
else:
    abas_equip_html = '<div class="dest-empty-bar"><span>Aguardando leitura da aba Disponibilidade_Equipamentos...</span></div>'

txt_prev = f"Base {hora_base_equip.split(' ')[1][:5]}" if hora_base_equip and " " in hora_base_equip else ""
fr_html = (
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini" style="border-color:rgba(167,139,250,0.4);"><div class="a" style="color:#a78bfa;">Disponibilidade</div><div class="b" style="color:#a78bfa;">{disp_frota:.0f}%</div></div>'
    f'<div class="mini" style="border-color:rgba(0,214,114,0.4);"><div class="a" style="color:#00D672;">Disponíveis</div><div class="b" style="color:#00D672;">{total_online}</div></div>'
    f'<div class="mini" style="border-color:rgba(231,76,60,0.4);"><div class="a" style="color:#E74C3C;">Indisponíveis</div><div class="b" style="color:#E74C3C;">{total_offline}</div></div>'
    f'<div class="mini" style="border-color:rgba(255,214,0,0.4);"><div class="a" style="color:#FFD600;">Prev. Críticas</div><div class="b" style="color:#FFD600;">{qtd_criticos}</div></div>'
    f'</div>'
    f'{abas_equip_html}'
)


# ---------- MODAL BAFÔMETRO ----------
def lista_baf(lst, cor):
    if not lst:
        return '<div style="color:#64748b;font-size:.72rem;padding:6px 2px;">Nenhum colaborador.</div>'
    return "".join(
        f'<div class="row" style="font-size:.74rem;padding:5px 0;">'
        f'<span><b style="color:#f8fafc;">{esc(i["nome"])}</b><br><small style="color:#64748b;font-size:.64rem;">{esc(i["funcao"])}</small></span>'
        f'<span style="color:{cor};font-weight:800;font-size:.7rem;">{esc(i["res"] if i["res"] not in ["", "--", "NAN", "NONE"] else (i["status"] or "--"))}</span></div>'
        for i in sorted(lst, key=lambda x: x["nome"])
    )


txt_baf = f"Atualizado {hora_base_baf}" if hora_base_baf else ""
baf_html = (
    f'<div class="exp-strip" style="border-color:{cor_baf};display:flex;justify-content:space-between;align-items:center;">'
    f'<span style="color:#e2e8f0;font-weight:700;font-size:.8rem;">Turno <b>{letra_v}</b> ({esc(per_rot)}) • <b class="tnum">{total_baf}</b> auditados</span>'
    f'<span class="tnum" style="color:{cor_baf};font-weight:800;font-size:.85rem;">Conformidade: {conf_baf:.0f}%</span></div>'
    f'<div class="cols">'
    f'<div style="background:#060b14;border:1px solid rgba(148,163,184,0.14);border-top:3px solid #E74C3C;border-radius:10px;padding:9px 10px;">'
    f'<div style="color:#E74C3C;font-weight:800;font-size:.72rem;margin-bottom:4px;">🚨 PENDENTES ({len(lst_pend)})</div>'
    f'<div class="scroll" style="max-height:46vh;">{lista_baf(lst_pend, "#E74C3C")}</div></div>'
    f'<div style="background:#060b14;border:1px solid rgba(148,163,184,0.14);border-top:3px solid #38bdf8;border-radius:10px;padding:9px 10px;">'
    f'<div style="color:#38bdf8;font-weight:800;font-size:.72rem;margin-bottom:4px;">🔄 TROCAS ({len(lst_troca)})</div>'
    f'<div class="scroll" style="max-height:46vh;">{lista_baf(lst_troca, "#38bdf8")}</div></div>'
    f'<div style="background:#060b14;border:1px solid rgba(148,163,184,0.14);border-top:3px solid #00D672;border-radius:10px;padding:9px 10px;">'
    f'<div style="color:#00D672;font-weight:800;font-size:.72rem;margin-bottom:4px;">✅ APROVADOS ({len(lst_ok)})</div>'
    f'<div class="scroll" style="max-height:46vh;">{lista_baf(lst_ok, "#00D672")}</div></div>'
    f'</div>'
)

# ---------- MODAL COMPARATIVO ANUAL UNIFICADO (SEM ABAS — KPIs + GRÁFICO + TABELA MENSAL) ----------
MESES_PT = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
txt_ano = f"Base {data_ref_ano}" if data_ref_ano else ""

if meses_fechamento:
    max_mes_vol = max([max(m["prod"], m["exp"]) for m in meses_fechamento] + [1.0])
    barras_mes_html = ""
    linhas_mes_html = ""
    tot_m_prod = tot_m_exp = 0
    for m in meses_fechamento:
        lbl_m = f'{MESES_PT[m["mm"] - 1]}/{str(m["yy"])[-2:]}'
        is_now = (m["mm"] == hoje_date.month and m["yy"] == hoje_date.year)
        tot_m_prod += m["prod"]
        tot_m_exp += m["exp"]
        dif_m = m["dif"]
        cor_d = "#00D672" if dif_m >= 0 else "#FF9F1C"
        sinal_d = "+" if dif_m > 0 else ("-" if dif_m < 0 else "")
        pct_p = min(100.0, max(2.0, (m["prod"] / max_mes_vol) * 100.0)) if m["prod"] > 0 else 0.0
        pct_e = min(100.0, max(2.0, (m["exp"] / max_mes_vol) * 100.0)) if m["exp"] > 0 else 0.0
        tag_now = '<span class="ano-now-tag">ATUAL</span>' if is_now else ""

        barras_mes_html += (
            f'<div class="ano-m-row{" is-now" if is_now else ""}">'
            f'<div class="ano-m-lbl"><span>{lbl_m}</span>{tag_now}</div>'
            f'<div class="ano-m-bars">'
            f'<div class="ano-m-track"><div class="ano-m-rail"><div class="ano-m-fill" style="width:{pct_p:.1f}%;background:#00D672;"></div></div><span class="ano-m-num" style="color:#00D672;">{fmt(m["prod"])} t</span></div>'
            f'<div class="ano-m-track"><div class="ano-m-rail"><div class="ano-m-fill" style="width:{pct_e:.1f}%;background:#38bdf8;"></div></div><span class="ano-m-num" style="color:#38bdf8;">{fmt(m["exp"])} t</span></div>'
            f'</div></div>'
        )
        linhas_mes_html += (
            f'<tr class="{"row-atual" if is_now else ""}">'
            f'<td><b>{lbl_m}</b>{" " + tag_now if is_now else ""}</td>'
            f'<td style="color:#00D672;font-weight:700;">{fmt(m["prod"])}</td>'
            f'<td style="color:#38bdf8;font-weight:700;">{fmt(m["exp"])}</td>'
            f'<td style="color:{cor_d};font-weight:800;text-align:right;">{sinal_d}{fmt(abs(dif_m))}</td>'
            f'</tr>'
        )

    tot_m_dif = tot_m_exp - tot_m_prod
    cor_td = "#00D672" if tot_m_dif >= 0 else "#FF9F1C"
    sinal_td = "+" if tot_m_dif > 0 else ("-" if tot_m_dif < 0 else "")
    linhas_mes_html += (
        f'<tr class="row-total">'
        f'<td>TOTAL ({len(meses_fechamento)}m)</td>'
        f'<td style="color:#00D672;">{fmt(tot_m_prod)}</td>'
        f'<td style="color:#38bdf8;">{fmt(tot_m_exp)}</td>'
        f'<td style="color:{cor_td};text-align:right;">{sinal_td}{fmt(abs(tot_m_dif))}</td>'
        f'</tr>'
    )
    grafico_mes_html = f'<div class="scroll" style="max-height:60vh;"><div class="ano-bar-list">{barras_mes_html}</div></div>'
    tabela_mes_html = (
        f'<div class="scroll" style="max-height:60vh;">'
        f'<table class="tb"><tr><th>Mês</th><th>Produção (t)</th><th>Expedição (t)</th><th style="text-align:right;">Saldo/Dif. (t)</th></tr>'
        f'{linhas_mes_html}</table></div>'
    )
else:
    grafico_mes_html = '<div class="dest-empty-bar"><span>Aguardando leitura da aba Fechamento_Mes...</span></div>'
    tabela_mes_html = '<div class="dest-empty-bar"><span>Sem fechamentos mensais carregados.</span></div>'

leg_ano_html = (
    '<span class="ewm-leg">'
    '<span><i class="dot" style="background:#00D672;width:7px;height:7px;"></i>Produção</span>'
    '<span><i class="dot" style="background:#38bdf8;width:7px;height:7px;"></i>Expedição</span>'
    '</span>'
)

sinal_saldo_ano = "+" if exp_supera else "-"
sub_saldo_ano = "Expedição Superando" if exp_supera else "Produção Superando"

ano_html = (
    f'<div class="ano-kpi-grid">'
    f'<div class="ano-kpi" style="--c:#38bdf8;">'
    f'<div class="ak-l" style="color:#38bdf8;">🚚 Expedição Anual Acumulada</div>'
    f'<div class="ak-v tnum">{fmt(ca_at)} t</div>'
    f'<div class="ak-s">Projeção 31/12: <b class="tnum" style="color:#38bdf8;">{fmt(pcf)} t</b></div></div>'
    f'<div class="ano-kpi" style="--c:#00D672;">'
    f'<div class="ak-l" style="color:#00D672;">🏭 Produção Anual Acumulada</div>'
    f'<div class="ak-v tnum">{fmt(pa_at)} t</div>'
    f'<div class="ak-s">Projeção 31/12: <b class="tnum" style="color:#00D672;">{fmt(ppf)} t</b></div></div>'
    f'<div class="ano-kpi" style="--c:{cv};">'
    f'<div class="ak-l" style="color:{cv};">⚖️ Saldo / Variação Acumulada</div>'
    f'<div class="ak-v tnum" style="color:{cv};">{sinal_saldo_ano}{fmt(df_pc)} t</div>'
    f'<div class="ak-s" style="color:{cv};">{sub_saldo_ano}</div></div>'
    f'<div class="ano-kpi" style="--c:#FFD600;">'
    f'<div class="ak-l" style="color:#FFD600;">🎯 Meta Diária Necessária</div>'
    f'<div class="ak-v tnum" style="color:#FFD600;">{fmt(mdc)} t/dia</div>'
    f'<div class="ak-s">Meta Est. 31/12: <b class="tnum" style="color:#38bdf8;">{fmt(meta_est_ano)} t</b> • {d_res}d</div></div>'
    f'</div>'
    f'<div class="ano-split">'
    f'<div class="ano-card">'
    f'<div class="sec-lbl" style="border-color:#00D672;margin-top:0;"><span>📊 Comparativo Mês a Mês</span>{leg_ano_html}</div>'
    f'{grafico_mes_html}'
    f'</div>'
    f'<div class="ano-card">'
    f'<div class="sec-lbl" style="border-color:#38bdf8;margin-top:0;"><span>📋 Fechamento Mensal ({hoje_date.year})</span><span style="color:#94a3b8;font-size:.63rem;">Exp. − Prod.</span></div>'
    f'{tabela_mes_html}'
    f'</div>'
    f'</div>'
)

# ==============================================================================
# 🖥️ MONTAGEM DO LAYOUT PRINCIPAL (SIDEBAR + TOPBAR + 3 FILEIRAS + MODAIS)
# ==============================================================================
menu_c = [
    ("sec-topo", "🏠", "Início", True),
    ("md-prod", "🏭", "Produção", False),
    ("md-exp", "🚚", "Expedição", False),
    ("md-patio", "🏢", "Pátio", False),
    ("md-frota", "🚜", "Disponib. Equip.", False),
    ("md-prev", "🔧", "Preventiva", False),
    ("md-baf", "🩺", "Bafômetro", False),
    ("md-ped", "📑", "Pedidos", False),
    ("md-est", "📦", "Estoque", False),
    ("md-ano", "📈", "Relatórios", False),
]
links_c = "".join(
    f'<a href="#{i}" class="{"on" if on else ""}"><span class="nav-ico">{ic}</span><span>{nm}</span></a>'
    for i, ic, nm, on in menu_c
)

logo_eldorado_html = carregar_logo_eldorado_html()

sidebar_c = f"""
<aside class="sb">
  <div class="sb-logo">
    <div class="sb-eldorado">{logo_eldorado_html}</div>
    <div class="sb-brand-div"></div>
    <div class="sb-alove">
      <img src="{LOGO_ALOVE_URL}" alt="A.L.O.V.E.">
      <div class="sb-logo-txt"><b>A.L.O.V.E.</b><small>Logística em Tempo Real</small></div>
    </div>
  </div>
  <nav class="sb-nav">{links_c}</nav>
  <div class="sb-st" style="border-color:{conn_cor};">
    <b style="color:{conn_cor};">● {st_painel_txt}</b>
    <small>Sincronização automática (5 min)</small>
  </div>
</aside>
"""

header_c = f"""
<div class="hd">
  <div class="hd-left">
    <div class="hd-tech-badge">
      <span class="hd-beacon"></span>
      <span class="hd-tech-txt"><span>A.L.O.V.E.</span> &bull; CENTRO DE CONTROLE</span>
    </div>
  </div>
  <div class="hd-center">Assistente Logístico Virtual da Expedição</div>
  <div class="hd-right-wrap">
    <div class="hd-shift-pill">
      <div>
        <span class="hd-shift-lbl">Turno em Operação</span>
        <span class="hd-shift-val">TURNO {turno_op_letra} &bull; {turno_op_janela}</span>
      </div>
    </div>
    <div class="hd-right">
      <span class="dot" style="background:{conn_cor};box-shadow:0 0 8px {conn_cor};"></span>
      <div class="up-meta">
        <span class="up-lbl">Última atualização</span>
        <span class="up-ts">{conn_data_full}</span>
      </div>
      <a class="btn-ref" href="?refresh=1" target="_self" title="Atualizar dados agora">🔄</a>
    </div>
  </div>
</div>
"""

# FILEIRA 1: 5 KPIs SUPERIORES (AGRUPAMENTO ESTRATÉGICO POR DOMÍNIO)
kpis_c = (
    ktile("md-prod", "Produção Hoje", "🏭", fmt(prod_hoje_calc), "t", f"Prev. 24h: {fmt(prev_prod)} t", "#38bdf8", pct_prod) +
    ktile("md-exp", "Expedição Hoje", "🚚", fmt(vol_hoje), "t", f"Prev. 24h: {fmt(prev_carr)} t", "#00D672", pct_prog) +
    ktile("md-patio", "Pátio Atual", "🏗️", fmt(vol_patio_disponivel), "t", f"{total_veiculos_fisicos} veículos físicos", "#FF9F1C") +
    ktile("md-baf", "Bafômetro", "🩺", f"{conf_baf:.0f}", "%", f"{len(lst_pend)} pendências", cor_baf, conf_baf) +
    ktile("md-frota", "Disponib. Equipamentos", "🚜", f"{disp_frota:.0f}", "%", f"{total_online}/{total_frota} disp. • {total_offline} manut.", "#a78bfa", disp_frota)
)

# FILEIRA 2: EVOLUÇÃO OPERACIONAL | STATUS DA OPERAÇÃO | INDICADORES PRINCIPAIS
grafico_tile = tile("md-exp", "Evolução Operacional", "📊", f'<div class="chart-wrap">{grafico}</div>', extra_hd=leg_inline)
status_tile = box("Status da Operação", "🚚", st_html)
ind_tile = box("Indicadores Principais", "🎯", ind_html)

# FILEIRA 3: OS 4 CARDS INFERIORES (PROD vs EXP, PEDIDOS, ESTOQUE, PREVENTIVA & INSPEÇÃO)
n_fim = sum(1 for i in pedidos_transf + pedidos_mi if i["is_fim"])
ped_tile = tile(
    "md-ped", "Pedidos ZLE087", "📑",
    f'<div class="big">{fmt(tot_saldo_geral)} <span>t pendentes</span></div>'
    f'<div class="spread-rows">'
    f'<div class="row"><span>🚛 Transf. ({len(pedidos_transf)})</span><b>{fmt(tot_saldo_transf)} t</b></div>'
    f'<div class="row"><span>🏢 MI/LATAM ({len(pedidos_mi)})</span><b>{fmt(tot_saldo_mi)} t</b></div>'
    f'<div class="row"><span>⚠️ Fim de pedido</span><b style="color:{"#FF2E2E" if n_fim else "#00D672"};">{n_fim}</b></div>'
    f'</div>',
    "rgba(0, 132, 255, 0.28)"
)

est_tile = tile(
    "md-est", "Estoque Físico", "📦",
    f'<div class="big">{fmt(estoque_total)} <span>t • {pct_ocup:.0f}% de {fmt(CAPACIDADE_MAX_ARMAZEM)} t</span></div>'
    f'<div class="bar" style="--c:#00FF7F;height:5px;margin:0 0 4px 0;"><div style="width:{pct_ocup:.1f}%"></div></div>'
    f'<div class="spread-rows">'
    f'<div class="row"><span style="color:#00FF7F;">● On-grade</span><b>{fmt(tot_on)} t ({pct_on:.0f}%)</b></div>'
    f'<div class="row"><span style="color:#FF8C00;">● Off-grade</span><b>{fmt(tot_off)} t ({pct_off:.0f}%)</b></div>'
    f'<div class="row"><span>📐 Capacidade livre</span><b style="color:#94a3b8;">{fmt(forcar_par(max(0.0, CAPACIDADE_MAX_ARMAZEM - estoque_total)))} t</b></div>'
    f'</div>',
    "rgba(0, 255, 127, 0.26)"
)

tv_curto = f"+{fmt(df_pc)} t ({'Exp.' if exp_supera else 'Prod.'})"
ano_tile = tile(
    "md-ano", "Produção vs Expedição", "📊",
    f'<div class="spread-rows">'
    f'<div class="row"><span style="color:#38bdf8;">Expedição anual</span><b>{fmt(ca_at)} t</b></div>'
    f'<div class="row"><span style="color:#00D672;">Produção anual</span><b>{fmt(pa_at)} t</b></div>'
    f'<div class="row"><span>Variação</span><b style="color:{cv};">{tv_curto}</b></div>'
    f'<div class="row"><span>Meta diária</span><b style="color:#FFD600;">{fmt(mdc)} t/d</b></div>'
    f'</div>',
    "rgba(56, 189, 248, 0.28)"
)

cor_borda_prev = "rgba(231, 76, 60, 0.42)" if qtd_prev_crit > 0 else ("rgba(255, 214, 0, 0.38)" if qtd_prev_atenc > 0 else "rgba(0, 214, 114, 0.28)")
prev_tile = tile("md-prev", "Preventiva & Inspeção", "🔧", prev_card_corpo, cor_borda_prev)

# MODAIS EXECUTIVOS COMPACTOS E PANORÂMICOS
modais = (
    modal("md-prod", "Produção de Celulose", "🏭", prod_resumo + prod_html, "rgba(255, 214, 0, 0.38)", sec_id="sec-prod") +
    modal("md-exp", "Expedição Realizada", "🚚", exp_html, "rgba(0, 214, 114, 0.42)", sec_id="sec-exp") +
    modal("md-patio", "Pátio da Fábrica", "🏭", patio_resumo + patio_html, "rgba(56, 169, 255, 0.40)", txt_pat, sec_id="sec-patio") +
    modal("md-frota", "Disponibilidade de Equipamentos", "🚜", fr_html, "rgba(167, 139, 250, 0.45)", txt_prev, sec_id="sec-frota") +
    modal("md-prev", "Gestão de Preventiva & Inspeção", "🔧", prev_modal_html, "rgba(255, 159, 28, 0.45)", txt_base_prev, sec_id="sec-prev") +
    modal("md-baf", "Auditoria Bafômetro (H&S)", "🩺", baf_html, cor_baf, txt_baf, sec_id="sec-baf") +
    modal("md-ped", "Análise de Pedidos (ZLE087)", "📑", ped_html, "rgba(0, 132, 255, 0.42)", txt_ped) +
    modal("md-est", "Estoque Físico no Armazém", "📦", est_html, "rgba(0, 255, 127, 0.38)", txt_est, sec_id="sec-est", box_cls="md-wide-est") +
    modal("md-ano", "Comparativo Produção vs Expedição", "📊", ano_html, "rgba(56, 189, 248, 0.40)", txt_ano, sec_id="sec-ano", box_cls="md-wide-ano")
)

splash_c = """
<div class="alove-splash">
  <div class="splash-word">A.L.O.V.E.</div>
  <div class="splash-track"><div class="splash-fill"></div></div>
  <div class="splash-sub">Sincronizando Centro de Controle...</div>
</div>
"""

render_html(f"""
<link rel="icon" type="image/png" href="{LOGO_ALOVE_URL}">
<meta name="theme-color" content="#060b14">
{CSS_EXECUTIVE}
<div id="sec-topo"></div>
<div id="app">
  {sidebar_c}
  <main class="dash">
    {header_c}
    <section class="r2">{kpis_c}</section>
    <section class="r3">{grafico_tile}{status_tile}{ind_tile}</section>
    <section class="r4">{ano_tile}{ped_tile}{est_tile}{prev_tile}</section>
  </main>
</div>
{modais}
{splash_c}
<div class="st-badge-shield" aria-hidden="true"></div>
""")
