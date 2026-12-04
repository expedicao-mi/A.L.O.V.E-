import streamlit as st
import streamlit.components.v1 as components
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
SHEET_ID = "10FluiIwlynIlPDA74QI8mpHSIrAc-62H1hZNRBsvfCA"


def _img_local_b64(caminho_arq: str, mime: str, url_fallback: str) -> str:
    base_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
    candidatos = [
        os.path.join(base_dir, caminho_arq),
        caminho_arq,
        os.path.join(base_dir, "Sistema A.L.O.V.E", "Core", caminho_arq),
    ]
    for cam in candidatos:
        try:
            if os.path.isfile(cam):
                with open(cam, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("ascii")
                return f"data:{mime};base64,{b64}"
        except Exception:
            pass
    return url_fallback


LOGO_ELDORADO_URL = _img_local_b64(
    "logo_eldorado.png", "image/png",
    "https://raw.githubusercontent.com/expedicao-mi/A.L.O.V.E-/main/logo_eldorado.png",
)
LOGO_ALOVE_URL = _img_local_b64(
    "app_icon.png", "image/png",
    "https://raw.githubusercontent.com/expedicao-mi/A.L.O.V.E-/main/app_icon.png",
)

st.set_page_config(page_title="A.L.O.V.E. Desktop", page_icon="🚛", layout="wide", initial_sidebar_state="collapsed")
st_autorefresh(interval=300000, limit=None, key="refresh_desktop")


def render_html(html_str: str):
    linhas = [l.strip() for l in html_str.splitlines() if l.strip()]
    st.markdown(" ".join(linhas), unsafe_allow_html=True)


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


def _obter_cliente_gspread():
    try:
        if hasattr(st, "secrets") and "gcp_service_account" in st.secrets:
            return gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
        if os.path.exists("credentials.json"):
            return gspread.service_account(filename="credentials.json")
    except Exception:
        pass
    return None


def _ler_aba_bruta(worksheet_name: str):
    cliente = _obter_cliente_gspread()
    if cliente is not None:
        try:
            planilha = cliente.open_by_key(SHEET_ID)
            alvo = norm_txt(worksheet_name)
            for ws in planilha.worksheets():
                if norm_txt(ws.title) == alvo:
                    vals = ws.get_all_values()
                    if vals:
                        return vals
                    break
        except Exception:
            pass
    try:
        url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={urllib.parse.quote(worksheet_name)}"
        df_raw = pd.read_csv(url, header=None, dtype=str, on_bad_lines="skip").dropna(how="all")
        if not df_raw.empty:
            primeira = " ".join(norm_txt(x) for x in df_raw.iloc[0].dropna().tolist())
            if not ("PREV_CARR" in primeira and "VOL_HOJE" in primeira):
                return df_raw.fillna("").values.tolist()
    except Exception:
        pass
    return []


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
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={urllib.parse.quote(worksheet_name)}"
    try:
        df_raw = pd.read_csv(url, header=None, dtype=str, on_bad_lines="skip").dropna(how="all")
        if df_raw.empty:
            return pd.DataFrame(), None
        primeira_linha = " ".join(norm_txt(x) for x in df_raw.iloc[0].dropna().tolist())
        if "PREV_CARR" in primeira_linha and "VOL_HOJE" in primeira_linha and chave_norm not in ["PREV_CARR", "DATA_REF"]:
            return pd.DataFrame(), None

        carimbo_att, header_idx = None, -1
        for i in range(min(10, len(df_raw))):
            row_raw = df_raw.iloc[i].fillna("").astype(str).tolist()
            row_vals = [norm_txt(x) for x in row_raw]
            if "ATUALIZADO" in " ".join(row_vals) and not carimbo_att:
                m_dt = re.search(r"\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}(?::\d{2})?", " ".join(row_raw))
                if m_dt:
                    carimbo_att = m_dt.group(0).strip()
            if any(c == chave_norm or c.endswith(" " + chave_norm) for c in row_vals):
                header_idx = i
                break
        if header_idx == -1:
            return pd.DataFrame(), carimbo_att

        cols = [_limpar_coluna_gviz(norm_txt(x), conhecidos) for x in df_raw.iloc[header_idx].fillna("").tolist()]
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
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={urllib.parse.quote(worksheet_name)}&headers=1"
    try:
        df = pd.read_csv(url, header=cabecalho, on_bad_lines="skip").dropna(how="all", axis=1).dropna(how="all", axis=0)
        if not df.empty:
            cols_up = " ".join(norm_txt(c) for c in df.columns)
            if "PREV_CARR" in cols_up and "VOL_HOJE" in cols_up and norm_txt(worksheet_name) not in ["EXPEDICAO_PRODUCAO"]:
                return pd.DataFrame()
        return df
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=45)
def carregar_tabela_cega(worksheet_name: str, coluna_chave: str = "DESTINO"):
    cliente = _obter_cliente_gspread()
    if cliente is not None:
        try:
            planilha = cliente.open_by_key(SHEET_ID)
            alvo_norm = norm_txt(worksheet_name)
            todas_abas = planilha.worksheets()
            aba = next((ws for ws in todas_abas if norm_txt(ws.title) == alvo_norm), None)
            if aba is None:
                termo = alvo_norm.split("_")[0]
                aba = next((ws for ws in todas_abas if termo and termo in norm_txt(ws.title)), None)
            if aba is not None:
                linhas = aba.get_all_values()
                if linhas:
                    carimbo_att = str(linhas[0][1]).strip() if len(linhas[0]) >= 2 and "ATUALIZADO" in norm_txt(linhas[0][0]) else None
                    chave_norm = norm_txt(coluna_chave)
                    header_idx = next((i for i, row in enumerate(linhas[:10]) if chave_norm in [norm_txt(x) for x in row]), -1)
                    if header_idx != -1:
                        cabecalho = [norm_txt(c) for c in linhas[header_idx]]
                        dados = []
                        for row in linhas[header_idx + 1:]:
                            if not any(str(c).strip() for c in row):
                                continue
                            row = (row + [""] * len(cabecalho))[:len(cabecalho)]
                            dados.append(row)
                        df = pd.DataFrame(dados, columns=cabecalho)
                        df = df.loc[:, df.columns != ""].reset_index(drop=True)
                        if not carimbo_att and not df.empty:
                            for col_dt in ["ULTIMA_ATUALIZACAO", "ATUALIZADO_EM", "DATA_HORA"]:
                                if col_dt in df.columns and str(df.iloc[0][col_dt]).strip():
                                    carimbo_att = str(df.iloc[0][col_dt]).strip()
                                    break
                        if not df.empty:
                            return df, carimbo_att
        except Exception:
            pass
    return _carregar_csv_publico_flexivel(worksheet_name, coluna_chave)


@st.cache_data(ttl=45)
def carregar_posicoes_ewm():
    meta_ewm = {"atualizado_em": "", "estoque_total_oficial": 0.0, "mb5b_ton": 0.0, "gr_zone_ton": 0.0}
    colunas = ["GRUPO", "POSICAO_SAP", "NOME_EXIBICAO", "STATUS", "MATERIAL_CLASSE", "TONELADAS"]
    linhas_raw = _ler_aba_bruta("Posicoes_Estoque_EWM")
    if not linhas_raw:
        return pd.DataFrame(), meta_ewm
    header_idx = -1
    for i, row in enumerate(linhas_raw[:10]):
        vals = [str(c).strip() for c in row]
        norms = [norm_txt(c) for c in vals]
        if "ATUALIZADO_EM" in norms or "GR_ZONE_TON" in norms or "ESTOQUE_TOTAL_OFICIAL" in norms:
            for j in range(0, len(norms) - 1, 2):
                k_m, v_m = norms[j], vals[j + 1]
                if k_m == "ATUALIZADO_EM" and v_m: meta_ewm["atualizado_em"] = v_m
                elif k_m == "ESTOQUE_TOTAL_OFICIAL": meta_ewm["estoque_total_oficial"] = parse_num_ptbr(v_m)
                elif k_m == "MB5B_TON": meta_ewm["mb5b_ton"] = parse_num_ptbr(v_m)
                elif k_m == "GR_ZONE_TON": meta_ewm["gr_zone_ton"] = parse_num_ptbr(v_m)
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
        if vals[1] or vals[2]:
            regs.append(vals)
    return pd.DataFrame(regs, columns=colunas), meta_ewm


@st.cache_data(ttl=60)
def carregar_parametros_ano():
    params_out, data_ref_out = {}, ""
    for row in _ler_aba_bruta("Parametros_Ano"):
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
    return params_out, data_ref_out


@st.cache_data(ttl=60)
def carregar_fechamento_mes():
    itens = []
    for row in _ler_aba_bruta("Fechamento_Mes"):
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
        mm, yy = int(m_dt.group(1)), int(m_dt.group(2))
        if yy < 100: yy += 2000
        if not (1 <= mm <= 12):
            continue
        prod_m = forcar_par(parse_num_ptbr(vals[1]))
        exp_m = forcar_par(parse_num_ptbr(vals[2]))
        itens.append({"mes_raw": f"{mm:02d}/{yy}", "mm": mm, "yy": yy, "prod": prod_m, "exp": exp_m, "dif": exp_m - prod_m})
    return itens


@st.cache_data(ttl=60)
def carregar_consolidado_turnos():
    linhas_raw = _ler_aba_bruta("Consolidado_Turnos")
    if len(linhas_raw) < 2:
        return []
    header = [norm_txt(c) for c in linhas_raw[0]]
    idx_map = {c: i for i, c in enumerate(header)}

    def _c(vals, *nomes, default=""):
        for n in nomes:
            i = idx_map.get(norm_txt(n), -1)
            if 0 <= i < len(vals) and vals[i] != "":
                return vals[i]
        return default

    out = []
    for row in linhas_raw[1:]:
        vals = [str(c).strip() if pd.notna(c) else "" for c in row]
        if len(vals) < 6:
            continue
        dt_s = _c(vals, "DATA", default=vals[0])
        mes_ref = _c(vals, "MES_REF", default=vals[1])
        letra = norm_txt(_c(vals, "TURNO_LETRA", "TURNO", default=vals[2]))
        if not dt_s or norm_txt(dt_s) in ["DATA", "TOTAL", "NAN"] or not letra:
            continue
        janela = _c(vals, "JANELA", default=vals[3])
        meta_t = forcar_par(parse_num_ptbr(_c(vals, "META_TURNO_T", default=vals[4])))
        real_t = forcar_par(parse_num_ptbr(_c(vals, "REALIZADO_TURNO_T", default=vals[5])))
        ader_raw = parse_num_ptbr(_c(vals, "ADERENCIA_PCT", default="0"))
        ader_pct = ader_raw if ader_raw > 0 else ((real_t / meta_t * 100.0) if meta_t > 0 else 0.0)
        superavit = forcar_par(parse_num_ptbr(_c(vals, "SUPERAVIT_T", default=vals[7] if len(vals) > 7 else "0")))
        carretas = int(round(parse_num_ptbr(_c(vals, "TOTAL_CARRETAS", default=vals[8] if len(vals) > 8 else "0"))))
        sider = int(round(parse_num_ptbr(_c(vals, "QTD_SIDER", default=vals[9] if len(vals) > 9 else "0"))))
        graneleiro = int(round(parse_num_ptbr(_c(vals, "QTD_GRANELEIRO", default=vals[10] if len(vals) > 10 else "0"))))
        ni_qtd = int(round(parse_num_ptbr(_c(vals, "QTD_NI", default=vals[11] if len(vals) > 11 else "0"))))
        causa = _c(vals, "CAUSA_RAIZ_PRINCIPAL", "STATUS_TORRE", default="--")
        out.append({
            "data": dt_s, "mes_ref": mes_ref, "letra": letra, "janela": janela,
            "meta": meta_t, "real": real_t, "aderencia": ader_pct, "superavit": superavit,
            "carretas": carretas, "sider": sider, "graneleiro": graneleiro, "ni": ni_qtd,
            "causa": causa,
        })
    return out


@st.cache_data(ttl=60)
def carregar_plano_expedicao_vigente():
    linhas_raw = _ler_aba_bruta("Plano_Expedicao_Vigente")
    datas, itens, meta_info = [], [], {}
    if len(linhas_raw) < 2:
        return datas, itens, meta_info
    hdr = [str(c).strip() if pd.notna(c) else "" for c in linhas_raw[0]]
    date_cols = []
    for idx in range(1, min(len(hdr), 9)):
        val_h = hdr[idx]
        if re.match(r"^\d{2}/\d{2}/\d{4}$", val_h):
            datas.append(val_h)
            date_cols.append(idx)
    for row in linhas_raw:
        vals = [str(c).strip() if pd.notna(c) else "" for c in row]
        if len(vals) >= 11:
            k_meta = norm_txt(vals[9])
            v_meta = vals[10].strip()
            if k_meta and v_meta:
                meta_info[k_meta] = v_meta
    for row in linhas_raw[1:]:
        vals = [str(c).strip() if pd.notna(c) else "" for c in row]
        if not vals or not vals[0]:
            continue
        dest = vals[0].strip()
        if norm_txt(dest) in ["DESTINO", "NAN", "NONE"]:
            continue
        nums = [forcar_par(parse_num_ptbr(vals[idx])) if idx < len(vals) else 0 for idx in date_cols]
        itens.append({
            "destino": dest,
            "valores": nums,
            "is_total": "TOTAL" in norm_txt(dest),
        })
    return datas, itens, meta_info


@st.cache_data(ttl=60)
def carregar_programacao_producao():
    linhas_raw = _ler_aba_bruta("Programacao_Producao_OCR")
    orientacao, atualizado_em, email_data = "", "", ""
    prog_ms1, prog_ms2 = [], []
    if not linhas_raw:
        return orientacao, atualizado_em, email_data, prog_ms1, prog_ms2
    for row in linhas_raw[:4]:
        vals = [str(c).strip() if pd.notna(c) else "" for c in row]
        for idx, c in enumerate(vals):
            cn = norm_txt(c)
            if "ORIENTACAO" in cn and idx + 1 < len(vals) and vals[idx + 1]:
                raw_o = vals[idx + 1].strip()
                raw_o = re.sub(r"\s+HORA_INICIO\s*$", "", raw_o, flags=re.IGNORECASE).strip()
                if raw_o and not orientacao:
                    orientacao = raw_o
            if "ATUALIZADO_EM" in cn and idx + 1 < len(vals) and vals[idx + 1]:
                raw_a = re.sub(r"\s+C[ÓO]DIGO_MATERIAL\s*$", "", vals[idx + 1].strip(), flags=re.IGNORECASE).strip()
                if raw_a and not atualizado_em:
                    atualizado_em = raw_a
            if "EMAIL_PRODUCAO_DATA" in cn and idx + 1 < len(vals) and vals[idx + 1]:
                raw_e = re.sub(r"\s+SALDO_PROGRAMADO\s*$", "", vals[idx + 1].strip(), flags=re.IGNORECASE).strip()
                if raw_e and not email_data:
                    email_data = raw_e
    for row in linhas_raw:
        vals = [str(c).strip() if pd.notna(c) else "" for c in row]
        if len(vals) < 6:
            continue
        maq = norm_txt(vals[0])
        if maq not in ["MS1", "MS2"]:
            continue
        vals = (vals + [""] * 8)[:8]
        item = {
            "maquina": maq,
            "material": vals[1].strip(),
            "meta": forcar_par(parse_num_ptbr(vals[2])),
            "saldo": forcar_par(parse_num_ptbr(vals[3])),
            "dt_ini": vals[4].strip(),
            "hr_ini": vals[5].strip(),
            "dt_fim": vals[6].strip(),
            "hr_fim": vals[7].strip(),
        }
        if maq == "MS1":
            prog_ms1.append(item)
        else:
            prog_ms2.append(item)
    return orientacao, atualizado_em, email_data, prog_ms1, prog_ms2


@st.cache_data(ttl=60)
def carregar_consolidado_glp():
    linhas_raw = _ler_aba_bruta("Consolidado_GLP")
    meses_glp, maqs_glp = [], []
    if len(linhas_raw) < 2:
        return meses_glp, maqs_glp
    for row in linhas_raw[1:]:
        vals = [str(c).strip() if pd.notna(c) else "" for c in row]
        vals = (vals + [""] * 13)[:13]
        m_ref = vals[0].strip()
        if m_ref and re.match(r"^\d{1,2}/\d{2,4}$", m_ref):
            st_m = vals[6].strip()
            meses_glp.append({
                "mes": m_ref,
                "litros": parse_num_ptbr(vals[1]),
                "kg": parse_num_ptbr(vals[2]),
                "t00": parse_num_ptbr(vals[3]),
                "t08": parse_num_ptbr(vals[4]),
                "t16": parse_num_ptbr(vals[5]),
                "status": st_m,
                "is_atual": "ATUAL" in norm_txt(st_m),
            })
        eq_tag = vals[8].strip().upper()
        if eq_tag and eq_tag not in ["EQUIPAMENTO", "NAN", "NONE", "TOTAL"] and "EMP-012" not in eq_tag:
            maqs_glp.append({
                "tag": eq_tag,
                "abast": int(round(parse_num_ptbr(vals[9]))),
                "litros": parse_num_ptbr(vals[10]),
                "kg": parse_num_ptbr(vals[11]),
                "media": parse_num_ptbr(vals[12]),
            })
    maqs_glp.sort(key=lambda x: (-x["kg"], x["tag"]))
    return meses_glp, maqs_glp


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
        if dia in [0, 1]: turnos["08_16"] = letra
        elif dia in [2, 3]: turnos["16_00"] = letra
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
    turno_op_letra, turno_op_janela, turno_op_periodo = mapa_turnos_hoje["madrugada"], "00h - 08h", "00:00 ÀS 08:00"
    turno_op_folga = hoje_date.weekday() in [6, 0]
elif agora_br.hour < 16:
    turno_op_letra, turno_op_janela, turno_op_periodo, turno_op_folga = mapa_turnos_hoje["08_16"], "08h - 16h", "08:00 ÀS 16:00", False
else:
    turno_op_letra, turno_op_janela, turno_op_periodo, turno_op_folga = mapa_turnos_hoje["16_00"], "16h - 00h", "16:00 ÀS 00:00", False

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


# ==============================================================================
# ⚙️ PÁTIO DA FÁBRICA + COBERTURA DE CARRETAS POR DESTINO
# ==============================================================================
mapa_status_colunas = [
    ("Prog/Chegando", "PR", "PR_VEIC", "PR_TON", "#38a9ff", "🚙"),
    ("Checklist", "00", "00_VEIC", "00_TON", "#FFD600", "📋"),
    ("Apoio", "01", "01_VEIC", "01_TON", "#E67E22", "🚛"),
    ("Fila de Carregamento", "FC", "FC_VEIC", "FC_TON", "#00D672", "✅"),
    ("Termo SAP", "TR", "TR_VEIC", "TR_TON", "#95A5A6", "📄"),
]
dados_patio, destinos_por_status, patio_por_dest = {}, {}, {}

if not df_patio_dest.empty:
    df_patio_dest.columns = [norm_txt(c) for c in df_patio_dest.columns]
if not df_status_tr.empty:
    df_status_tr.columns = [norm_txt(c) for c in df_status_tr.columns]

tem_col_destino_patio = any(c == "DESTINO" or c.endswith(" DESTINO") for c in (df_patio_dest.columns if not df_patio_dest.empty else []))
tem_col_placa_tr = any(c == "PLACA" or c.endswith(" PLACA") for c in (df_status_tr.columns if not df_status_tr.empty else []))


def _chave_destino_norm(d_nome: str) -> str:
    dn = norm_txt(d_nome)
    if "MI" in dn or "LATAM" in dn:
        return "MI_LATAM"
    m_cod = re.match(r"^(\d{3,5})", dn)
    return m_cod.group(1) if m_cod else dn


if not df_patio_dest.empty and tem_col_destino_patio:
    for _, row in df_patio_dest.iterrows():
        d_nome = str(_get_col_ci(row, "DESTINO", default="")).strip()
        if not d_nome or "TOTAL" in d_nome.upper() or d_nome.upper() in ["NAN", "NONE", "DESTINO"]:
            continue
        t_pr = forcar_par(safe_to_numeric(_get_col_ci(row, "PR_TON", default=0)))
        t_00 = forcar_par(safe_to_numeric(_get_col_ci(row, "00_TON", default=0)))
        t_01 = forcar_par(safe_to_numeric(_get_col_ci(row, "01_TON", default=0)))
        t_fc = forcar_par(safe_to_numeric(_get_col_ci(row, "FC_TON", default=0)))
        v_pr = int(safe_to_numeric(_get_col_ci(row, "PR_VEIC", default=0)))
        v_disp = int(safe_to_numeric(_get_col_ci(row, "00_VEIC", default=0)) + safe_to_numeric(_get_col_ci(row, "01_VEIC", default=0)) + safe_to_numeric(_get_col_ci(row, "FC_VEIC", default=0)))
        patio_por_dest[_chave_destino_norm(d_nome)] = {
            "nome": d_nome, "disp_ton": forcar_par(t_00 + t_01 + t_fc), "pr_ton": t_pr, "disp_veic": v_disp, "pr_veic": v_pr
        }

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
            if t_tr <= 0: t_tr = 45.0
            agr_tr.setdefault(d_tr, {"veic": 0, "ton": 0.0})
            agr_tr[d_tr]["veic"] += 1
            agr_tr[d_tr]["ton"] += t_tr
        for d_k, i_k in agr_tr.items():
            dest_list.append({"destino": d_k, "veic": i_k["veic"], "ton": forcar_par(i_k["ton"])})

    dest_list.sort(key=lambda x: x["veic"], reverse=True)
    if dest_list:
        v_qtd, v_ton = sum(x["veic"] for x in dest_list), forcar_par(sum(x["ton"] for x in dest_list))
    else:
        v_qtd, v_ton = int(safe_to_numeric(pegar_val(col_v, 0))), forcar_par(safe_to_numeric(pegar_val(col_t, 0)))
    dados_patio[chv] = {"veiculos": v_qtd, "peso": v_ton}
    destinos_por_status[chv] = dest_list

total_veiculos_fisicos = sum(dados_patio[k]["veiculos"] for k in ["00", "01", "FC"])
vol_patio_disponivel = forcar_par(sum(dados_patio[k]["peso"] for k in ["00", "01", "FC"]))

# ==============================================================================
# ⚙️ PRODUÇÃO, VIRADA E STATUS DAS LINHAS (ABA Mobile_Linhas + Status_Virada_Turnos)
# ==============================================================================
viradas_info = {}
if not df_status_virada.empty:
    df_status_virada.columns = [norm_txt(c) for c in df_status_virada.columns]
    for _, r in df_status_virada.iterrows():
        linha = str(_get_col_ci(r, "LINHA", default="")).strip().upper()
        if not linha:
            continue
        viradas_info[linha] = {
            "mat_ativo": str(_get_col_ci(r, "MATERIAL_ATIVO", default="--")).strip(),
            "meta_lote": forcar_par(safe_to_numeric(_get_col_ci(r, "META_LOTE_T", default=0))),
            "prod_real": forcar_par(safe_to_numeric(_get_col_ci(r, "PRODUZIDO_REAL_T", default=0))),
            "saldo_rest": forcar_par(safe_to_numeric(_get_col_ci(r, "SALDO_RESTANTE_T", default=0))),
            "prox_mat": str(_get_col_ci(r, "PROXIMO_MATERIAL", default="--")).strip(),
            "prev_virada": str(_get_col_ci(r, "PREVISAO_VIRADA", default="--")).strip(),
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
        return "ATENÇÃO", "#FFD600", "rgba(255, 214, 0, 0.16)"
    if any(k in st_u for k in ["OPER", "PROD", "ATIV", "ON", "NORMAL"]):
        return "PRODUZINDO", "#00D672", "rgba(0, 214, 114, 0.16)"
    if ton_fallback > 0:
        return "PRODUZINDO", "#00D672", "rgba(0, 214, 114, 0.16)"
    return "SEM LEITURA", "#94a3b8", "rgba(148, 163, 184, 0.14)"


status_linhas = {}
for letra_l, maq_l, chave_q in [("A", "MS1", "l1"), ("B", "MS1", "l2"), ("C", "MS2", "l1"), ("D", "MS2", "l2")]:
    ton_q = dados_maquinas.get(maq_l, {}).get(chave_q, 0)
    lbl_st, cor_st, bg_st = _classificar_status_linha("", ton_q)
    status_linhas[letra_l] = {"letra": letra_l, "nome": f"Linha {letra_l}", "maquina": maq_l, "status": lbl_st, "cor": cor_st, "bg": bg_st, "ton": ton_q}

if not df_linhas.empty:
    df_linhas.columns = [norm_txt(c) for c in df_linhas.columns]
    for _, rl in df_linhas.iterrows():
        lin_raw = norm_txt(_get_col_ci(rl, "LINHA", default=""))
        m_letra = re.search(r"(?:LINHA[\s_\-]*)?([ABCD])\b", lin_raw)
        letra_id = lin_raw if (not m_letra and lin_raw in ["A", "B", "C", "D"]) else (m_letra.group(1) if m_letra else None)
        if not letra_id:
            continue
        st_lin_raw = str(_get_col_ci(rl, "STATUS_LINHA", "STATUS", default="")).strip()
        prod_lin_t = forcar_par(safe_to_numeric(_get_col_ci(rl, "PRODUCAO_T", "PRODUCAO", default=0)))
        ton_efetivo = status_linhas[letra_id]["ton"] if status_linhas[letra_id]["ton"] > 0 else prod_lin_t
        lbl_st, cor_st, bg_st = _classificar_status_linha(st_lin_raw, ton_efetivo)
        status_linhas[letra_id].update({"status": lbl_st, "cor": cor_st, "bg": bg_st, "ton": ton_efetivo})

# ==============================================================================
# ⚙️ EXPEDIÇÃO (BALANÇO + TURNOS + SÉRIE DO GRÁFICO + COBERTURA DE CARRETAS)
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
            total_exp_saldo_raw = saldo
            total_exp_ating_raw = ating
        else:
            st_bal = str(_get_col_ci(r, "STATUS", default="")).strip()
            balanco_destinos.append({"destino": dn, "meta": meta, "realizado": real, "saldo": saldo, "atingimento": ating, "status": st_bal})
if total_exp_meta == 0 and balanco_destinos:
    total_exp_meta = forcar_par(sum(x["meta"] for x in balanco_destinos))
    total_exp_real = forcar_par(sum(x["realizado"] for x in balanco_destinos))
total_exp_falta = forcar_par(max(0.0, total_exp_meta - total_exp_real))
pct_plano_hoje = min(100.0, max(0.0, (total_exp_real / total_exp_meta * 100.0))) if total_exp_meta > 0 else 0.0
pct_plano_hoje_real = (total_exp_real / total_exp_meta * 100.0) if total_exp_meta > 0 else 0.0


def ordena_dest(d):
    n = str(d["destino"]).upper()
    if "MI" in n or "LATAM" in n: return 999999
    try: return int(re.search(r'\d+', n).group())
    except Exception: return 0


# Cruzamento Cobertura de Carretas vs Plano (Balanco_Expedicao_Destino × Patio_Destino_Status)
cobertura_destinos = []
for b in sorted(balanco_destinos, key=lambda x: (-x["meta"], ordena_dest(x))):
    ch_d = _chave_destino_norm(b["destino"])
    p_info = patio_por_dest.get(ch_d, {"disp_ton": 0, "pr_ton": 0, "disp_veic": 0, "pr_veic": 0})
    if b["meta"] <= 0 and p_info["disp_ton"] <= 0 and p_info["pr_ton"] <= 0:
        continue
    n_up = b["destino"].upper()
    nome_curto = "MI / LATAM" if ("MI" in n_up or "LATAM" in n_up) else (
        f"{n_up.split('-')[0].strip()} - {n_up.split('-')[1].strip()}" if len(n_up.split("-")) >= 2 else n_up
    )
    total_cob = p_info["disp_ton"] + p_info["pr_ton"]
    deficit = max(0, int(b["meta"] - total_cob))
    cobertura_destinos.append({
        "nome": nome_curto,
        "plano": int(b["meta"]),
        "realizado": int(b["realizado"]),
        "disp": int(p_info["disp_ton"]),
        "prog": int(p_info["pr_ton"]),
        "disp_veic": int(p_info["disp_veic"]),
        "prog_veic": int(p_info["pr_veic"]),
        "deficit": deficit,
        "coberto": total_cob >= b["meta"],
    })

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
        out.append((round((dtr - h00).total_seconds() / 3600.0, 4), int(forcar_par(cum))))
    return out


tns_hoje, tns_ontem = func_exp_dados(hoje_date), func_exp_dados(ontem_date)
pct_prog = min(100.0, max(0.0, (vol_hoje / prev_carr * 100.0))) if prev_carr > 0 else 0.0
pct_prod = min(100.0, max(0.0, (prod_hoje_calc / prev_prod * 100.0))) if prev_prod > 0 else 0.0

# ==============================================================================
# ⚙️ ESTOQUE FÍSICO NO ARMAZÉM + POSIÇÕES EWM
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
        reg_ewm = {"grupo": grp_e, "sap": sap_e, "nome": nome_e, "status": st_e, "material": mat_e, "ton": ton_e}
        ch_nome = norm_txt(nome_e)
        ewm_posicoes[ch_nome] = reg_ewm
        ewm_posicoes[ch_nome.split("/")[0].strip()] = reg_ewm
        if sap_e:
            ewm_posicoes[norm_txt(sap_e)] = reg_ewm

gr_zone_reg = ewm_posicoes.get("GR-ZONE", {"nome": "GR-ZONE", "status": "RECEBIMENTO", "material": "--", "ton": forcar_par(meta_ewm_info.get("gr_zone_ton", 0))})
ajus1_reg = ewm_posicoes.get("AJUS-001", {"nome": "AJUS-001", "status": "DISPONÍVEL", "material": "--", "ton": 0})
ajus2_reg = ewm_posicoes.get("AJUS-002", {"nome": "AJUS-002", "status": "DISPONÍVEL", "material": "--", "ton": 0})
gr_zone_ton = gr_zone_reg["ton"] if gr_zone_reg["ton"] > 0 else forcar_par(meta_ewm_info.get("gr_zone_ton", 0))
ajus1_ton, ajus2_ton = ajus1_reg["ton"], ajus2_reg["ton"]
ajuste_total_ton = forcar_par(ajus1_ton + ajus2_ton)
att_ewm_str = str(meta_ewm_info.get("atualizado_em", "")).strip()
txt_est = f"Base {att_ewm_str.split(' ')[1][:5]}" if att_ewm_str and " " in att_ewm_str else ""

# ==============================================================================
# ⚙️ EQUIPAMENTOS (MANUTENÇÃO): CLASSES, EMPILHADEIRAS & PREVENTIVA / INSPEÇÃO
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
    t, tg = norm_txt(tipo_str), norm_txt(tag_str)
    if "EMPILHADEIRA" in t or "EMP-" in tg or tg.startswith("EMP") or "EMP" in tg:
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
    return re.sub(r'0+(\d+)', r'\1', s)


def classificar_manut_item(alerta_raw: str, saldo_raw: str, is_por_dia: bool = False):
    al_str, sd_str = str(alerta_raw or "").strip(), str(saldo_raw or "").strip()
    al_u, sd_u = norm_txt(al_str), norm_txt(sd_str)
    if (not al_str or al_u in ["NAN", "NONE", "--", "-", "SEM META"]) and (not sd_str or sd_u in ["NAN", "NONE", "--", "-", "SEM META"]):
        return 4, "SEM META", "#64748b", "rgba(100, 116, 139, 0.14)", "--", 999999.0

    saldo_num = parse_num_ptbr(sd_str) if sd_u not in ["", "NAN", "NONE", "--", "-", "SEM META"] else 999999.0
    if saldo_num == 999999.0 and al_str:
        m_n = re.search(r'[\-\+]?\d[\d\.,]*', al_str)
        if m_n: saldo_num = parse_num_ptbr(m_n.group(0))

    if "VENCIDA" in al_u or (saldo_num <= 0 and sd_u not in ["", "NAN", "NONE", "--", "-", "SEM META"]):
        return 0, "VENCIDA", "#E74C3C", "rgba(231, 76, 60, 0.22)", al_str or f"VENCIDA ({fmt(saldo_num)}{'d' if is_por_dia else 'h'})", saldo_num
    if "CRITICO" in al_u:
        return 1, "CRÍTICO", "#E74C3C", "rgba(231, 76, 60, 0.18)", al_str, saldo_num
    if any(k in al_u for k in ["ATENCAO", "PROXIMA"]):
        return 2, "ATENÇÃO", "#FFD600", "rgba(255, 214, 0, 0.16)", al_str, saldo_num
    if any(k in al_u for k in ["NORMAL", "EM DIA"]):
        return 3, "EM DIA", "#00D672", "rgba(0, 214, 114, 0.14)", al_str, saldo_num
    if is_por_dia:
        if saldo_num <= 2: return 1, "CRÍTICO", "#E74C3C", "rgba(231, 76, 60, 0.18)", f"CRÍTICO ({fmt(saldo_num)}d)", saldo_num
        if saldo_num <= 5: return 2, "ATENÇÃO", "#FFD600", "rgba(255, 214, 0, 0.16)", f"ATENÇÃO ({fmt(saldo_num)}d)", saldo_num
        return 3, "EM DIA", "#00D672", "rgba(0, 214, 114, 0.14)", f"EM DIA (+{fmt(saldo_num)}d)", saldo_num
    if saldo_num <= 50: return 1, "CRÍTICO", "#E74C3C", "rgba(231, 76, 60, 0.18)", f"CRÍTICO ({fmt(saldo_num)}h)", saldo_num
    if saldo_num <= 100: return 2, "ATENÇÃO", "#FFD600", "rgba(255, 214, 0, 0.16)", f"ATENÇÃO ({fmt(saldo_num)}h)", saldo_num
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
        ch_eq = norm_tag_equip(eq_r)
        if per_r.startswith(norm_txt(turno_op_periodo)[:5]) or ch_eq not in mapa_rodizio:
            mapa_rodizio[ch_eq] = {
                "tag_orig": eq_r,
                "posto": str(_get_col_ci(rr, "POSTO_OFICIAL", default="")).strip().upper(),
                "escala": str(_get_col_ci(rr, "STATUS_ESCALA", default="")).strip().upper(),
            }

lista_preventiva_inspecao, mapa_prev = [], {}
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
        sev_p, st_p, cor_p, bg_p, alerta_p_txt, saldo_p_num = classificar_manut_item(
            _get_col_ci(rp, "ALERTA_PREVENTIVA", default="--"), _get_col_ci(rp, "SALDO_PREVENTIVA", default="--"), is_dia
        )
        meta_insp_fmt = fmt_horim(_get_col_ci(rp, "META_INSPECAO_125H", "META_INSPECAO", default="--"))
        sev_i, st_i, cor_i, bg_i, alerta_i_txt, saldo_i_num = classificar_manut_item(
            _get_col_ci(rp, "ALERTA_INSPECAO_125H", "ALERTA_INSPECAO", default="SEM META"),
            _get_col_ci(rp, "SALDO_INSPECAO_125H", "SALDO_INSPECAO", default="--"), False
        )
        disp_p = norm_txt(_get_col_ci(rp, "DISPONIBILIDADE", default="ONLINE"))
        st_op_p = norm_txt(_get_col_ci(rp, "STATUS_OPERACIONAL", "STATUS_OPERACAO", default=""))
        off_p = ("OFFLINE" in disp_p) or ("INDISP" in disp_p) or ("MANUT" in st_op_p)

        sev_geral = min(sev_p, sev_i)
        if sev_p <= sev_i:
            foco = ("Prev.", st_p, cor_p, bg_p, alerta_p_txt, meta_prev_fmt, saldo_p_num)
        else:
            foco = ("Insp.", st_i, cor_i, bg_i, alerta_i_txt, meta_insp_fmt, saldo_i_num)

        reg_prev = {
            "tag": tag_p, "cls_id": cls_id, "ordem_tipo": ord_cls, "tipo": tipo_limpo, "off": off_p,
            "st_op": st_op_p or ("MANUTENÇÃO" if off_p else "OPERAÇÃO"), "horim": horim_fmt,
            "meta_prev": meta_prev_fmt, "alerta_prev": alerta_p_txt, "st_prev": st_p, "cor_prev": cor_p, "bg_prev": bg_p, "sev_prev": sev_p, "saldo_prev_num": saldo_p_num,
            "meta_insp": meta_insp_fmt, "alerta_insp": alerta_i_txt, "st_insp": st_i, "cor_insp": cor_i, "bg_insp": bg_i, "sev_insp": sev_i, "saldo_insp_num": saldo_i_num,
            "sev": sev_geral, "foco_tipo": foco[0], "foco_st": foco[1], "foco_cor": foco[2], "foco_bg": foco[3],
            "foco_alerta": foco[4], "foco_meta": foco[5], "foco_saldo": foco[6],
        }
        lista_preventiva_inspecao.append(reg_prev)
        mapa_prev[norm_tag_equip(tag_p)] = reg_prev

frota, hora_ref_equip = [], ""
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
        is_off = ("MANUT" in st_disp) or ("INDISP" in st_disp) or ("OFFLINE" in st_disp) or ("MANUT" in norm_txt(st_oper)) or ("DISPON" not in st_disp and st_disp != "")
        ch_n = norm_tag_equip(tag_d)
        info_p, info_r = mapa_prev.get(ch_n, {}), mapa_rodizio.get(ch_n, {})
        detalhe_op = f"{st_oper} • {info_r['posto']}" if (info_r.get("posto") and not is_off) else st_oper
        frota.append({
            "tag": tag_d, "cls_id": cls_id, "ordem_tipo": ord_cls, "tipo": tp_nome, "off": is_off,
            "st_label": st_oper if is_off else detalhe_op, "sev": info_p.get("sev", 4),
            "horim": info_p.get("horim", fmt_horim(_get_col_ci(rd, "HORIMETRO", default="--"))),
        })
elif lista_preventiva_inspecao:
    for info_p in lista_preventiva_inspecao:
        info_r = mapa_rodizio.get(norm_tag_equip(info_p["tag"]), {})
        frota.append({
            "tag": info_p["tag"], "cls_id": info_p["cls_id"], "ordem_tipo": info_p["ordem_tipo"], "tipo": info_p["tipo"],
            "off": info_p["off"], "st_label": info_p["st_op"] + (f" • {info_r['posto']}" if info_r.get("posto") and not info_p["off"] else ""),
            "sev": info_p["sev"], "horim": info_p["horim"],
        })

frota.sort(key=lambda e: (e["ordem_tipo"], e["tag"]))
equip_disponiveis = [e for e in frota if not e["off"]]
equip_indisponiveis = [e for e in frota if e["off"]]
total_online, total_offline = len(equip_disponiveis), len(equip_indisponiveis)
total_frota = total_online + total_offline

# Disponibilidade EXCLUSIVA de Empilhadeiras (Especificação 8)
emp_frota = [e for e in frota if e["cls_id"] == "emp"]
emp_online = [e for e in emp_frota if not e["off"]]
emp_offline = [e for e in emp_frota if e["off"]]
total_emp_on, total_emp_off, total_emp = len(emp_online), len(emp_offline), len(emp_frota)
disp_frota = (total_emp_on / total_emp * 100.0) if total_emp else 0.0
hora_base_equip = hora_ref_equip or hora_att_disp or hora_att_prev or ""

qtd_prev_crit = sum(1 for e in lista_preventiva_inspecao if e["sev"] <= 1)
qtd_prev_atenc = sum(1 for e in lista_preventiva_inspecao if e["sev"] == 2)
qtd_prev_emdia = sum(1 for e in lista_preventiva_inspecao if e["sev"] == 3)
qtd_criticos = qtd_prev_crit
txt_base_prev = f"Base {hora_att_prev.split(' ')[1][:5]}" if hora_att_prev and " " in hora_att_prev else ""

# ==============================================================================
# ⚙️ PESSOAL + BAFÔMETRO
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
cor_baf = "#00D672" if not lst_pend else "#E74C3C"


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
            idx = next((i for i in range(min(6, len(df_raw))) if any("FLUXO" in str(x).strip().upper() for x in df_raw.iloc[i].tolist())), None)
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
        if "TRANSF" in fluxo: pedidos_transf.append(item); tot_saldo_transf += saldo
        else: pedidos_mi.append(item); tot_saldo_mi += saldo
pedidos_transf.sort(key=lambda x: (not x["is_fim"], x["destino"]))
pedidos_mi.sort(key=lambda x: (not x["is_fim"], x["destino"]))
tot_saldo_geral = tot_saldo_transf + tot_saldo_mi
n_fim = sum(1 for i in pedidos_transf + pedidos_mi if i["is_fim"])

# ==============================================================================
# ⚙️ COMPARATIVO ANUAL + FECHAMENTO MÊS + CONSOLIDADO TURNOS + GLP
# ==============================================================================
params, data_ref_ano = carregar_parametros_ano()
meses_fechamento = carregar_fechamento_mes()
turnos_consolidado = carregar_consolidado_turnos()
meses_glp, maqs_glp = carregar_consolidado_glp()
plano_vig_datas, plano_vig_itens, plano_vig_meta = carregar_plano_expedicao_vigente()
prog_prod_orient, prog_prod_att, prog_prod_email, prog_prod_ms1, prog_prod_ms2 = carregar_programacao_producao()

fim_ano_date = date(hoje_date.year, 12, 31)
dias_rest_lista = [hoje_date + timedelta(days=i) for i in range(1, max(0, (fim_ano_date - hoje_date).days) + 1)]
d_res = max(1, len(dias_rest_lista))
n_dom = sum(1 for dt in dias_rest_lista if dt.weekday() == 6)
n_seg = sum(1 for dt in dias_rest_lista if dt.weekday() == 0)
n_ter_sab = sum(1 for dt in dias_rest_lista if dt.weekday() in (1, 2, 3, 4, 5))

carr_base, prod_base = params.get("CARREGAMENTO_BASE", 0.0), params.get("PRODUCAO_BASE", 0.0)
meta_est_ano = forcar_par(params.get("META_ESTOQUE_ANO", 3468.0))
if meta_est_ano < 100: meta_est_ano = 3468
carr_dia, prod_dia = params.get("CARREGAMENTO_DIA", 0.0), params.get("PRODUCAO_DIA", 0.0)
tot_carr, tot_prod = params.get("TOTAL_CARREGAMENTO", 0.0), params.get("TOTAL_PRODUCAO", 0.0)

ca_at = forcar_par(tot_carr) if tot_carr > 0 else (forcar_par(carr_base + max(vol_hoje, carr_dia)) if carr_base > 0 else forcar_par(1604858.0 + vol_hoje))
pa_at = forcar_par(tot_prod) if tot_prod > 0 else (forcar_par(prod_base + max(prod_hoje_calc, prod_dia)) if prod_base > 0 else forcar_par(1607494.0 + prod_hoje_calc))

if "DIFERENCA_ESTOQUE" in params:
    dif_est_raw = params["DIFERENCA_ESTOQUE"]
    exp_supera, df_pc = (dif_est_raw >= 0), forcar_par(abs(dif_est_raw))
else:
    exp_supera, df_pc = (ca_at >= pa_at), forcar_par(abs(pa_at - ca_at))

tv = f"+{fmt(df_pc)} t (Expedição Superando)" if exp_supera else f"+{fmt(df_pc)} t (Produção Superando)"
cv = "#00D672" if exp_supera else "#FF9F1C"

# Regra Matemática Obrigatória até 31/12 (Dom máx 3.500 t | Seg máx 4.500 t | Restante em Ter–Sáb)
vol_total_expedir = max(0.0, (estoque_total + (d_res * 5200.0)) - meta_est_ano)
cap_dom_seg = (n_dom * 3500.0) + (n_seg * 4500.0)
vol_rest_ter_sab = max(0.0, vol_total_expedir - cap_dom_seg)
meta_ter_sab = forcar_par(vol_rest_ter_sab / max(1, n_ter_sab))
mdc = forcar_par(5200.0 + (max(0.0, estoque_total - meta_est_ano) / d_res))
ppf = forcar_par(pa_at + (d_res * 5200.0))
pcf = forcar_par(ca_at + ((estoque_total + (d_res * 5200.0)) - meta_est_ano))

# Mês Atual (Fechamento_Mes + Consolidado_Turnos)
MESES_PT = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
mes_ref_hoje = f"{hoje_date.month:02d}/{hoje_date.year}"
mes_atual_fech = next((m for m in meses_fechamento if m["mm"] == hoje_date.month and m["yy"] == hoje_date.year), None)
if mes_atual_fech is None and meses_fechamento:
    mes_atual_fech = meses_fechamento[-1]
lbl_mes_atual = f'{MESES_PT[mes_atual_fech["mm"] - 1]}/{str(mes_atual_fech["yy"])[-2:]}' if mes_atual_fech else f"{MESES_PT[hoje_date.month - 1]}/{str(hoje_date.year)[-2:]}"

turnos_mes_atual = [t for t in turnos_consolidado if t["mes_ref"] == mes_ref_hoje]
if not turnos_mes_atual and turnos_consolidado:
    ult_mes_t = turnos_consolidado[-1]["mes_ref"]
    turnos_mes_atual = [t for t in turnos_consolidado if t["mes_ref"] == ult_mes_t]

# Perfil de Frota do Mês (Grade Baixa / Sider vs Graneleiro — Consolidado_Turnos)
tot_carr_mes = sum(t["carretas"] for t in turnos_mes_atual)
tot_sider_mes = sum(t["sider"] for t in turnos_mes_atual)
tot_gran_mes = sum(t["graneleiro"] for t in turnos_mes_atual)
tot_ni_mes = sum(t["ni"] for t in turnos_mes_atual)
base_carr_mes = max(tot_carr_mes, tot_sider_mes + tot_gran_mes + tot_ni_mes, 1)
pct_sider_mes = (tot_sider_mes / base_carr_mes) * 100.0
pct_gran_mes = (tot_gran_mes / base_carr_mes) * 100.0
pct_ni_mes = (tot_ni_mes / base_carr_mes) * 100.0

carretas_por_dia = []
_agg_dia = {}
for t in turnos_mes_atual:
    dt_k = t["data"]
    if dt_k not in _agg_dia:
        _agg_dia[dt_k] = {"data": dt_k, "total": 0, "sider": 0, "graneleiro": 0, "ni": 0, "real": 0, "meta": 0, "turnos": 0}
    _agg_dia[dt_k]["total"] += t["carretas"]
    _agg_dia[dt_k]["sider"] += t["sider"]
    _agg_dia[dt_k]["graneleiro"] += t["graneleiro"]
    _agg_dia[dt_k]["ni"] += t["ni"]
    _agg_dia[dt_k]["real"] += t["real"]
    _agg_dia[dt_k]["meta"] += t["meta"]
    _agg_dia[dt_k]["turnos"] += 1
for dt_k, dv in _agg_dia.items():
    b_d = max(dv["total"], dv["sider"] + dv["graneleiro"] + dv["ni"], 1)
    dv["pct_sider"] = (dv["sider"] / b_d) * 100.0 if dv["total"] > 0 else 0.0
    dv["pct_gran"] = (dv["graneleiro"] / b_d) * 100.0 if dv["total"] > 0 else 0.0
    dv["pct_ni"] = (dv["ni"] / b_d) * 100.0 if dv["total"] > 0 else 0.0
    carretas_por_dia.append(dv)

hoje_str_br = hoje_date.strftime("%d/%m/%Y")
turnos_hoje_cons = [t for t in turnos_consolidado if t["data"] == hoje_str_br]
turnos_recentes_cons = turnos_hoje_cons if turnos_hoje_cons else turnos_mes_atual[-3:]

# GLP Mês Atual
glp_atual = next((m for m in meses_glp if m["is_atual"]), meses_glp[-1] if meses_glp else {"mes": mes_ref_hoje, "litros": 0.0, "kg": 0.0, "t00": 0.0, "t08": 0.0, "t16": 0.0, "status": ""})
tot_abast_glp = sum(m["abast"] for m in maqs_glp)
media_geral_glp = (sum(m["kg"] for m in maqs_glp) / tot_abast_glp) if tot_abast_glp > 0 else 0.0

# ==============================================================================
# 🎨 CAMADA VISUAL PREMIUM (DARK INDUSTRIAL EXECUTIVE — ZERO SCROLL 100VH)
# ==============================================================================
CSS_EXECUTIVE = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&family=JetBrains+Mono:wght@500;700;800&display=swap');

*, *::before, *::after { box-sizing: border-box; }
html, body, [data-testid="stAppViewContainer"], .stApp, [data-testid="stMain"] { background: radial-gradient(circle at 14% 0%, rgba(0, 214, 114, 0.08) 0%, transparent 40%), radial-gradient(circle at 90% 100%, rgba(56, 189, 248, 0.05) 0%, transparent 40%), #060b14 !important; font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif !important; color: #f8fafc; margin: 0 !important; padding: 0 !important; -webkit-font-smoothing: antialiased; }

/* BLOQUEIA ESCURECIMENTO/OPACIDADE DO STREAMLIT NO RERUN */
[data-testid="stAppViewBlockContainer"], [data-testid="stMainBlockContainer"], [data-testid="stAppViewContainer"], [data-testid="stVerticalBlock"], [data-testid="stElementContainer"], .element-container, .stMarkdown, .stApp > div { opacity: 1 !important; transition: none !important; filter: none !important; }

/* OCULTA BARRAS E BOTÃO FLUTUANTE "GERENCIAR APLICATIVO" DO STREAMLIT CLOUD (PRESERVANDO stIFrame) */
#MainMenu, footer, [data-testid="stHeader"], [data-testid="stFooter"], [data-testid="stToolbar"], [data-testid="stDecoration"], [data-testid="stStatusWidget"], [data-testid="stSidebar"], [data-testid="collapsedControl"], [data-testid="manage-app-button"], button[kind="manageApp"], .stAppDeployButton, div[class*="viewerBadge"], div[class*="StatusWidget"], div[class*="_profileContainer"], div[class*="_link_"], a[href*="share.streamlit.io"] { display: none !important; visibility: hidden !important; opacity: 0 !important; pointer-events: none !important; width: 0 !important; height: 0 !important; margin: 0 !important; padding: 0 !important; position: fixed !important; bottom: -9999px !important; right: -9999px !important; }

/* CAMADA FÍSICA DE COBERTURA NO CANTO INFERIOR DIREITO (NEUTRALIZA BADGE DO HOST) */
.st-badge-shield { position: fixed; bottom: 0; right: 0; width: 220px; height: 42px; background: #060b14; z-index: 999999; pointer-events: auto; }
[data-testid="stVerticalBlock"], [data-testid="stMainBlockContainer"], .block-container { gap: 0 !important; padding: 0 !important; margin: 0 !important; max-width: 100% !important; }

/* POSICIONAMENTO DO WIDGET INTERATIVO EVOLUÇÃO OPERACIONAL (components.v1.html) */
[data-testid="stElementContainer"]:has(iframe[data-testid="stIFrame"]), .element-container:has(iframe) { position: fixed !important; z-index: 25 !important; margin: 0 !important; padding: 0 !important; border-radius: 12px !important; overflow: hidden !important; background: transparent !important; }
iframe[data-testid="stIFrame"] { width: 100% !important; height: 100% !important; border: none !important; display: block !important; background: transparent !important; }

/* TIPOGRAFIA TABULAR GLOBAL PARA NÚMEROS E TONELADAS */
.tnum, .kpi .v, .big, .mini .b, table.tb td, .row b, .up-ts, .lab-val, .shift-val, .prev-cnt, .mono { font-variant-numeric: tabular-nums; font-feature-settings: "tnum" 1; }

/* SPLASH DE CARREGAMENTO EM CSS PURO */
@keyframes aloveType { 0% { max-width: 0; opacity: 0.3; } 55% { max-width: 320px; opacity: 1; } 100% { max-width: 320px; opacity: 1; } }
@keyframes aloveBar { 0% { width: 8%; } 65% { width: 92%; } 100% { width: 100%; } }
@keyframes aloveSplashOut { 0%, 62% { opacity: 1; visibility: visible; } 100% { opacity: 0; visibility: hidden; pointer-events: none; } }
.alove-splash { position: fixed; inset: 0; z-index: 3000; background: radial-gradient(circle at 50% 45%, #0b2219 0%, #050911 68%); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; pointer-events: none; animation: aloveSplashOut 1.15s cubic-bezier(0.22, 1, 0.36, 1) forwards; }
.md:target ~ .alove-splash { display: none !important; }
.splash-word { overflow: hidden; white-space: nowrap; font-family: 'JetBrains Mono', monospace; font-size: 2.1rem; font-weight: 800; letter-spacing: 6px; color: #00FF7F; text-shadow: 0 0 22px rgba(0, 214, 114, 0.55); border-right: 3px solid #00D672; padding-right: 6px; animation: aloveType 0.75s steps(10, end) forwards; }
.splash-sub { color: #94a3b8; font-size: 0.72rem; font-weight: 700; letter-spacing: 2px; text-transform: uppercase; }
.splash-track { width: 220px; height: 4px; border-radius: 999px; background: rgba(148, 163, 184, 0.16); overflow: hidden; }
.splash-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, #00D672, #38bdf8); box-shadow: 0 0 12px #00D672; animation: aloveBar 0.85s ease-out forwards; }

/* DESKTOP >= 1280px: TRAVA ZERO-SCROLL 100VW x 100VH REAL SEM CORTES */
@media (min-width: 1280px) {
    html, body, [data-testid="stAppViewContainer"], .stApp, [data-testid="stMain"], .block-container { width: 100vw !important; height: 100vh !important; max-height: 100vh !important; overflow: hidden !important; }
    #app { position: fixed; inset: 0; width: 100vw; height: 100vh; overflow: hidden; display: grid; grid-template-columns: 206px minmax(0, 1fr); background: radial-gradient(circle at 12% 0%, rgba(0, 214, 114, 0.07) 0%, transparent 42%), #060b14; z-index: 10; }
    .dash { height: 100vh; min-height: 0; min-width: 0; padding: 8px 13px 44px 13px; display: grid; grid-template-rows: clamp(44px, 5.6vh, 50px) minmax(0, 2.32fr) minmax(0, 1fr); gap: 8px; overflow: hidden; }
    [data-testid="stElementContainer"]:has(iframe[data-testid="stIFrame"]), .element-container:has(iframe) { left: 226px; top: calc(8px + clamp(44px, 5.6vh, 50px) + 8px + 23px + clamp(78px, 11vh, 92px) + 8px); width: calc((100vw - 246px - 18px) * 5.2 / 12); height: calc((100vh - 52px - clamp(44px, 5.6vh, 50px) - 16px) * 2.32 / 3.32 - 30px - clamp(78px, 11vh, 92px) - 8px); }
}

/* SIDEBAR EXECUTIVA COM LOGO ELDORADO SEM DISTORÇÃO + SEPARADOR MANUTENÇÃO OURO */
.sb { background: linear-gradient(180deg, #08121f 0%, #050a12 100%); border-right: 1px solid rgba(0, 214, 114, 0.18); padding: clamp(6px, 0.9vh, 10px) 9px; display: flex; flex-direction: column; justify-content: space-between; height: 100%; min-height: 0; overflow: hidden; z-index: 50; }
.sb-logo { display: flex; flex-direction: column; justify-content: center; gap: clamp(4px, 0.6vh, 7px); padding: 1px 1px clamp(5px, 0.7vh, 8px) 1px; border-bottom: 1px solid rgba(148, 163, 184, 0.12); margin-bottom: clamp(3px, 0.5vh, 6px); flex-shrink: 0; }
.sb-eldorado { background: linear-gradient(180deg, rgba(12, 23, 39, 0.95) 0%, rgba(6, 11, 20, 0.98) 100%); border: 1px solid rgba(0, 214, 114, 0.24); border-radius: 10px; padding: 6px 9px; display: flex; align-items: center; justify-content: center; box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04), 0 4px 12px rgba(0, 0, 0, 0.28); overflow: hidden; }
.sb-eldorado img { width: 100%; max-height: 48px; object-fit: contain; transform: none; display: block; }
.sb-brand-div { height: 1px; width: 100%; background: linear-gradient(90deg, transparent, rgba(0, 214, 114, 0.34), rgba(148, 163, 184, 0.20), transparent); flex-shrink: 0; }
.sb-alove { display: flex; align-items: center; gap: 8px; padding: 1px 3px; }
.sb-alove img { width: clamp(28px, 3.9vh, 36px); height: clamp(28px, 3.9vh, 36px); object-fit: contain; border-radius: 8px; flex-shrink: 0; filter: drop-shadow(0 0 8px rgba(0, 214, 114, 0.25)); }
.sb-logo-txt b { display: block; color: #ffffff; font-size: clamp(0.84rem, 1.25vh, 0.96rem); font-weight: 800; letter-spacing: 1.8px; line-height: 1.1; }
.sb-logo-txt small { display: block; color: #94a3b8; font-size: 0.58rem; font-weight: 500; margin-top: 1px; }
.sb-nav { display: flex; flex-direction: column; gap: clamp(1px, 0.22vh, 2.5px); flex: 1; min-height: 0; justify-content: space-between; padding: 1px 0; }
.sb-nav a { display: flex; align-items: center; gap: 7px; padding: clamp(2.5px, 0.44vh, 5px) 8px; border-radius: 7px; color: #cbd5e1 !important; text-decoration: none !important; font-size: clamp(0.67rem, 0.98vh, 0.77rem); font-weight: 600; border: 1px solid transparent; transition: all 0.16s ease; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sb-nav a .nav-ico { width: 16px; text-align: center; font-size: 0.78rem; flex-shrink: 0; }
.sb-nav a:hover { background: rgba(0, 214, 114, 0.10); border-color: rgba(0, 214, 114, 0.24); color: #ffffff !important; }
.sb-nav a.on { background: linear-gradient(90deg, rgba(0, 214, 114, 0.22) 0%, rgba(0, 214, 114, 0.06) 100%); border-color: rgba(0, 214, 114, 0.48); color: #ffffff !important; box-shadow: 0 0 12px rgba(0, 214, 114, 0.18); }
.sb-nav a.nav-manut { border-left: 2px solid rgba(255, 214, 0, 0.65); }
.sb-nav a.nav-manut:hover { background: rgba(255, 214, 0, 0.12); border-color: rgba(255, 214, 0, 0.48); }
.sb-sep { display: flex; align-items: center; gap: 6px; padding: 2px 6px 1px 6px; font-size: 0.54rem; font-weight: 800; letter-spacing: 1px; color: #FFD600; text-transform: uppercase; }
.sb-sep::after { content: ""; flex: 1; height: 1px; background: linear-gradient(90deg, rgba(255, 214, 0, 0.50), transparent); }
.sb-st { flex-shrink: 0; margin-top: clamp(3px, 0.5vh, 6px); border: 1px solid rgba(0, 214, 114, 0.28); border-radius: 9px; padding: clamp(4px, 0.6vh, 7px) 8px; background: rgba(9, 16, 28, 0.85); }
.sb-st b { display: flex; align-items: center; gap: 6px; font-size: 0.66rem; font-weight: 800; letter-spacing: 0.3px; }
.sb-st small { display: block; color: #94a3b8; font-size: 0.57rem; margin-top: 1px; }

/* TOPBAR COM BADGE TECNOLÓGICO ANIMADO + TURNO EM OPERAÇÃO */
@keyframes pulseBeacon { 0% { box-shadow: 0 0 0 0 rgba(0, 214, 114, 0.75); } 70% { box-shadow: 0 0 0 8px rgba(0, 214, 114, 0); } 100% { box-shadow: 0 0 0 0 rgba(0, 214, 114, 0); } }
@keyframes scanBeam { 0% { transform: translateX(-130%) skewX(-22deg); } 55%, 100% { transform: translateX(260%) skewX(-22deg); } }
.hd { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 10px; background: linear-gradient(90deg, #091322 0%, #0b1c24 50%, #091322 100%); border: 1px solid rgba(0, 214, 114, 0.22); border-radius: 12px; padding: 0 14px; min-height: 0; height: 100%; box-shadow: 0 4px 18px rgba(0, 0, 0, 0.35); }
.hd-left { justify-self: start; display: flex; align-items: center; min-width: 0; }
.hd-center { justify-self: center; display: flex; align-items: center; min-width: 0; }
.hd-clima-btn { display: inline-flex; align-items: center; gap: 7px; padding: 5px 11px; border-radius: 9px; background: rgba(6, 11, 20, 0.78); border: 1px solid rgba(56, 189, 248, 0.35); color: #f8fafc !important; text-decoration: none !important; font-size: 0.72rem; font-weight: 700; white-space: nowrap; transition: all 0.15s ease; }
.hd-clima-btn:hover { border-color: #00D672; background: rgba(0, 214, 114, 0.10); }
.hd-right-wrap { justify-self: end; display: flex; align-items: center; gap: 8px; }
.hd-shift-pill { display: flex; align-items: center; gap: 7px; background: linear-gradient(180deg, rgba(0, 214, 114, 0.14) 0%, rgba(6, 14, 24, 0.9) 100%); border: 1px solid rgba(0, 214, 114, 0.42); border-radius: 9px; padding: 4px 10px; white-space: nowrap; }
.hd-shift-lbl { display: block; color: #94a3b8; font-size: 0.55rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.4px; line-height: 1.1; }
.hd-shift-val { display: block; color: #00FF7F; font-size: 0.73rem; font-weight: 800; letter-spacing: 0.3px; line-height: 1.15; }
.hd-right { display: flex; align-items: center; gap: 9px; background: rgba(6, 11, 20, 0.72); border: 1px solid rgba(148, 163, 184, 0.16); border-radius: 10px; padding: 4px 6px 4px 10px; }
.up-meta { text-align: right; line-height: 1.15; }
.up-lbl { display: block; color: #94a3b8; font-size: 0.58rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.4px; }
.up-ts { color: #f8fafc; font-size: 0.72rem; font-weight: 700; white-space: nowrap; }
.btn-ref { width: 28px; height: 28px; border-radius: 7px; border: 1px solid rgba(56, 189, 248, 0.45); background: rgba(56, 189, 248, 0.10); display: flex; align-items: center; justify-content: center; color: #e0f2fe !important; text-decoration: none !important; font-size: 0.84rem; transition: all 0.16s ease; flex-shrink: 0; }
.btn-ref:hover { background: rgba(56, 189, 248, 0.25); border-color: #38bdf8; transform: rotate(35deg); }
.dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }

/* GRIDS DO DASHBOARD + CONTAINERS DE DOMÍNIO (OPERAÇÃO VERDE | EQUIPE ROXO | MANUTENÇÃO OURO) */
.op-domain-grid { display: grid; grid-template-rows: clamp(78px, 11vh, 92px) minmax(0, 1fr); gap: 8px; flex: 1; min-height: 0; min-width: 0; }
.r2 { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 8px; min-height: 0; }
.r3 { display: grid; grid-template-columns: 5.2fr 3.5fr 3.3fr; gap: 8px; min-height: 0; }
.r4 { display: grid; grid-template-columns: 2.15fr 3fr; gap: 10px; min-height: 0; }
.stack-2 { display: grid; grid-template-rows: 1fr 1fr; gap: 7px; min-height: 0; min-width: 0; }
.r4-domain { background: linear-gradient(180deg, rgba(14, 22, 38, 0.72) 0%, rgba(7, 12, 22, 0.88) 100%); border: 1px solid var(--dc, rgba(148, 163, 184, 0.22)); border-radius: 13px; padding: 5px 7px 7px 7px; display: flex; flex-direction: column; gap: 5px; min-height: 0; min-width: 0; box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.03); }
.r4-domain-hd { display: flex; align-items: center; gap: 6px; padding: 0 3px; font-size: 0.56rem; font-weight: 800; letter-spacing: 0.95px; text-transform: uppercase; color: var(--dc, #94a3b8); flex-shrink: 0; }
.r4-domain-hd::after { content: ""; flex: 1; height: 1px; background: linear-gradient(90deg, var(--dc, rgba(148, 163, 184, 0.35)), transparent); }
.r4-grp-eq { display: grid; grid-template-columns: 1fr 1.12fr; gap: 8px; flex: 1; min-height: 0; min-width: 0; }
.r4-grp-mn { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; flex: 1; min-height: 0; min-width: 0; }
.pcp-bars-wrap { flex: 1; min-height: 0; overflow-y: auto; overflow-x: hidden; display: flex; flex-direction: column; justify-content: space-evenly; gap: 3px; padding-right: 2px; }
.pcp-bar-item { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.14); border-radius: 6px; padding: 2.5px 6px; display: flex; flex-direction: column; gap: 2px; }
.pcp-bar-top { display: flex; align-items: center; justify-content: space-between; gap: 6px; font-size: clamp(0.6rem, 0.88vh, 0.68rem); min-width: 0; }
.pcp-bar-nm { font-weight: 800; color: #f1f5f9; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.pcp-bar-vals { font-family: 'JetBrains Mono', monospace; font-size: clamp(0.58rem, 0.84vh, 0.65rem); color: #cbd5e1; white-space: nowrap; flex-shrink: 0; display: flex; align-items: center; gap: 5px; }
.pcp-bar-row { display: grid; grid-template-columns: minmax(0, 1fr) 34px; align-items: center; gap: 6px; }
.pcp-bar-rail { height: 5px; border-radius: 999px; background: #101b2e; overflow: hidden; }
.pcp-bar-fill { height: 100%; border-radius: 999px; }
.pcp-foot { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 5px; flex-shrink: 0; margin-bottom: 5px; }
.pcp-foot-box { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.16); border-top: 2px solid var(--c); border-radius: 7px; padding: 3.5px 6px; text-align: center; min-width: 0; }
.pcp-foot-box span { display: block; font-size: 0.51rem; font-weight: 800; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.3px; white-space: nowrap; }
.pcp-foot-box b { display: block; font-size: clamp(0.74rem, 1.12vh, 0.86rem); font-weight: 800; color: var(--c); font-family: 'JetBrains Mono', monospace; white-space: nowrap; }
.frota-tot-box { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.15); border-radius: 9px; padding: 6px 9px; display: flex; flex-direction: column; justify-content: center; gap: 3px; width: 100%; min-width: 0; }
.frota-foot-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; flex-shrink: 0; }
.frota-foot-pill { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.18); border-top: 2px solid var(--c, #00D672); border-radius: 8px; padding: 5px 9px; display: flex; align-items: center; justify-content: space-between; gap: 5px; font-size: 0.66rem; color: #cbd5e1; font-weight: 700; }

/* CARDS / PAINÉIS DARK INDUSTRIAL EXECUTIVE + ASSINATURA MANUTENÇÃO OURO + TEMA ROXO PESSOAS */
.pn { background: linear-gradient(180deg, #0c1524 0%, #09101c 100%); border: 1px solid rgba(0, 214, 114, 0.18); border-radius: 12px; padding: clamp(6px, 0.9vh, 9px) 10px; box-shadow: 0 6px 20px rgba(0, 0, 0, 0.32), inset 0 1px 0 rgba(255, 255, 255, 0.03); min-width: 0; min-height: 0; overflow: hidden; display: flex; flex-direction: column; }
.pn-manut { border-color: rgba(255, 214, 0, 0.42) !important; border-top: 2px solid #FFD600 !important; border-left: 3px solid #FFD600 !important; }
.pn-pessoas { background: radial-gradient(circle at 20% 0%, rgba(168, 85, 247, 0.16) 0%, transparent 62%), linear-gradient(180deg, #120d26 0%, #090a1a 100%) !important; border-color: rgba(147, 51, 234, 0.58) !important; border-top: 2px solid #a855f7 !important; border-left: 3px solid #a855f7 !important; box-shadow: 0 6px 22px rgba(0, 0, 0, 0.38), 0 0 18px rgba(168, 85, 247, 0.12) !important; }
a.tile.pn-pessoas:hover { border-color: #c084fc !important; box-shadow: 0 8px 26px rgba(0, 0, 0, 0.52), 0 0 22px rgba(168, 85, 247, 0.28) !important; }
.cc-badge { margin-left: auto; font-family: 'JetBrains Mono', monospace; font-size: 0.52rem; font-weight: 800; letter-spacing: 0.35px; padding: 1.5px 5.5px; border-radius: 4px; background: rgba(168, 85, 247, 0.18); border: 1px solid rgba(192, 132, 252, 0.55); color: #d8b4fe; flex-shrink: 0; white-space: nowrap; }
.pn-t { color: #f1f5f9; font-weight: 800; font-size: clamp(0.6rem, 0.74vw, 0.72rem); text-transform: uppercase; letter-spacing: 0.2px; margin-bottom: clamp(4px, 0.55vh, 6px); display: flex; align-items: center; gap: 4px; flex-shrink: 0; padding-right: 14px; min-width: 0; white-space: nowrap; }
.pn-ttl { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.manut-badge { margin-left: auto; font-size: 0.47rem; font-weight: 800; letter-spacing: 0.35px; padding: 1px 4px; border-radius: 4px; background: rgba(255, 214, 0, 0.15); border: 1px solid rgba(255, 214, 0, 0.58); color: #FFD600; text-transform: uppercase; flex-shrink: 0; white-space: nowrap; }

/* TILES INTERATIVOS */
a.tile { position: relative; text-decoration: none !important; color: inherit !important; cursor: pointer; transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease; }
a.tile:hover { transform: translateY(-1px); border-color: rgba(0, 214, 114, 0.58) !important; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.48), 0 0 16px rgba(0, 214, 114, 0.16); }
a.tile.pn-manut:hover { border-color: rgba(255, 214, 0, 0.85) !important; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.48), 0 0 16px rgba(255, 214, 0, 0.22); }
a.tile .exp { position: absolute; top: 7px; right: 8px; color: #64748b; font-size: 0.74rem; line-height: 1; transition: color 0.16s ease, transform 0.16s ease; }
a.tile:hover .exp { color: #00D672; transform: scale(1.12); }
.flexfill { flex: 1; min-height: 0; min-width: 0; display: flex; flex-direction: column; }
.spread-rows { flex: 1; min-height: 0; display: flex; flex-direction: column; justify-content: space-evenly; }

/* KPI CARDS (LINHA 1 — 6 KPIs) + 4 LINHAS EMBUTIDAS EM PRODUÇÃO HOJE */
.kpi { border-left: 3px solid var(--c) !important; justify-content: space-between; padding: clamp(5px, 0.75vh, 8px) 9px !important; }
.kpi .l { color: #cbd5e1; font-size: clamp(0.56rem, 0.66vw, 0.65rem); text-transform: uppercase; font-weight: 700; letter-spacing: 0.2px; display: flex; align-items: center; gap: 4px; white-space: nowrap; padding-right: 12px; overflow: hidden; text-overflow: ellipsis; }
.kpi .v { color: #ffffff; font-size: clamp(1.08rem, 1.85vh, 1.48rem); font-weight: 800; line-height: 1.05; margin: 1px 0; letter-spacing: -0.35px; white-space: nowrap; }
.kpi .v span { font-size: 0.68rem; color: #94a3b8; font-weight: 600; }
.kpi .s { font-size: clamp(0.58rem, 0.66vw, 0.64rem); color: var(--c); font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.bar { width: 100%; height: 4.5px; background: #132036; border-radius: 999px; overflow: hidden; margin-top: 2px; flex-shrink: 0; }
.bar > div { height: 100%; border-radius: 999px; background: var(--c); box-shadow: 0 0 8px var(--c); }
.kpi-prod-split { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 5px; align-items: center; flex: 1; min-height: 0; }
.kpi-lin-grid { display: grid; grid-template-columns: repeat(2, auto); gap: 3px; align-self: center; }
.lin-chip { display: inline-flex; align-items: center; justify-content: center; gap: 2px; padding: 1.5px 4.5px; border-radius: 4px; font-size: 0.53rem; font-weight: 800; border: 1px solid currentColor; white-space: nowrap; }

/* COMPONENTES INTERNOS DOS CARDS + DONUT SVG */
.big { color: #ffffff; font-size: clamp(1.04rem, 1.7vh, 1.36rem); font-weight: 800; line-height: 1.08; margin-bottom: 2px; letter-spacing: -0.3px; }
.big span { font-size: 0.66rem; color: #94a3b8; font-weight: 600; letter-spacing: 0; }
.row { display: flex; justify-content: space-between; align-items: center; gap: 5px; padding: clamp(2px, 0.3vh, 4px) 0; border-bottom: 1px solid rgba(148, 163, 184, 0.08); font-size: clamp(0.64rem, 0.96vh, 0.74rem); color: #e2e8f0; min-width: 0; }
.row:last-child { border-bottom: none; }
.row > span:first-child { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.row b { color: #ffffff; font-weight: 700; flex-shrink: 0; white-space: nowrap; }
.pill { display: inline-flex; align-items: center; justify-content: center; padding: 2px 7px; border-radius: 999px; font-size: 0.58rem; font-weight: 800; letter-spacing: 0.2px; flex-shrink: 0; }
.donut-row { display: flex; align-items: center; justify-content: center; gap: 10px; min-height: 0; flex: 1; }
.donut-leg { display: flex; flex-direction: column; gap: 4px; flex: 1; min-width: 0; }
.donut-leg-item { display: flex; align-items: center; justify-content: space-between; gap: 4px; font-size: clamp(0.62rem, 0.92vh, 0.71rem); color: #cbd5e1; min-width: 0; }
.donut-leg-item > span { display: inline-flex; align-items: center; gap: 4px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.donut-leg-item b { font-family: 'JetBrains Mono', monospace; color: #ffffff; font-weight: 800; white-space: nowrap; flex-shrink: 0; }

/* CARD PLANO VS CARREGADO HOJE (EXPEDIÇÃO DONUT + TURNOS CSS PURO) */
.pcp-wrap { position: relative; flex: 1; min-height: 0; display: flex; flex-direction: column; }
.pcp-wrap > input[type="radio"] { display: none !important; }
.pcp-hd { display: flex; align-items: center; justify-content: space-between; gap: 4px; margin-bottom: clamp(4px, 0.6vh, 7px); flex-shrink: 0; }
.pcp-hd-t { color: #f1f5f9; font-weight: 800; font-size: clamp(0.6rem, 0.74vw, 0.72rem); text-transform: uppercase; letter-spacing: 0.2px; display: flex; align-items: center; gap: 4px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.pcp-sw { display: inline-flex; background: #060b14; border: 1px solid rgba(148, 163, 184, 0.22); border-radius: 7px; padding: 2px; gap: 2px; flex-shrink: 0; }
.pcp-sw label { padding: 1.5px 7px; border-radius: 5px; font-size: 0.58rem; font-weight: 800; color: #94a3b8; cursor: pointer; transition: all 0.15s ease; user-select: none; letter-spacing: 0.3px; white-space: nowrap; }
.pcp-sw label:hover { color: #ffffff; }
#sw_plan_1:checked ~ .pcp-hd .pcp-sw label[for="sw_plan_1"] { background: rgba(0, 214, 114, 0.22); color: #00FF7F; border: 1px solid rgba(0, 214, 114, 0.50); }
#sw_plan_2:checked ~ .pcp-hd .pcp-sw label[for="sw_plan_2"] { background: rgba(255, 214, 0, 0.20); color: #FFD600; border: 1px solid rgba(255, 214, 0, 0.50); }
#sw_plan_3:checked ~ .pcp-hd .pcp-sw label[for="sw_plan_3"] { background: rgba(56, 189, 248, 0.22); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.50); }
.pcp-pane { display: none; flex: 1; min-height: 0; flex-direction: column; justify-content: space-between; gap: 5px; }
#sw_plan_1:checked ~ .pane-plan-1, #sw_plan_2:checked ~ .pane-plan-2, #sw_plan_3:checked ~ .pane-plan-3 { display: flex; }
.plan-turno-box { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.14); border-left: 3px solid #38bdf8; border-radius: 7px; padding: 4px 7px; display: flex; flex-direction: column; gap: 2px; }
.plan-turno-top { display: flex; align-items: center; justify-content: space-between; gap: 4px; font-size: 0.66rem; }
.plan-turno-sub { display: flex; align-items: center; justify-content: space-between; gap: 4px; font-size: 0.59rem; color: #94a3b8; }
.pce-dev-box { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; gap: 6px; background: radial-gradient(circle at 50% 45%, rgba(255, 214, 0, 0.08) 0%, rgba(6, 11, 20, 0.92) 70%); border: 1px dashed rgba(255, 214, 0, 0.38); border-radius: 10px; padding: 10px; }
.pce-dev-badge { padding: 3px 10px; border-radius: 999px; background: rgba(255, 214, 0, 0.16); border: 1px solid rgba(255, 214, 0, 0.55); color: #FFD600; font-size: 0.64rem; font-weight: 800; letter-spacing: 0.6px; white-space: nowrap; }

/* CARD PLANO VS CARREGADO MÊS + PREVENTIVA + GLP NO DASHBOARD */
.mes-bar-row { display: flex; flex-direction: column; gap: 3px; background: #060b14; border: 1px solid rgba(148, 163, 184, 0.14); border-radius: 8px; padding: 5px 7px; }
.mes-bar-top { display: flex; justify-content: space-between; align-items: center; font-size: 0.65rem; font-weight: 700; gap: 4px; }
.prev-kpi-strip { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 4px; margin-bottom: 3px; flex-shrink: 0; }
.prev-kpi-box { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.14); border-top: 2px solid var(--c); border-radius: 6px; padding: 2.5px 5px; display: flex; align-items: center; justify-content: space-between; gap: 3px; }
.prev-kpi-box span { font-size: 0.52rem; font-weight: 700; color: #94a3b8; text-transform: uppercase; white-space: nowrap; }
.prev-cnt { font-size: 0.8rem; font-weight: 800; color: var(--c); }
.prev-row { display: flex; align-items: center; justify-content: space-between; gap: 4px; padding: clamp(1.5px, 0.28vh, 3px) 0; border-bottom: 1px solid rgba(148, 163, 184, 0.08); font-size: clamp(0.62rem, 0.92vh, 0.7rem); min-width: 0; }
.prev-row:last-child { border-bottom: none; }
.prev-tag { font-family: 'JetBrains Mono', monospace; font-weight: 800; color: #ffffff; flex-shrink: 0; }
.prev-hm { color: #94a3b8; font-size: 0.58rem; font-family: 'JetBrains Mono', monospace; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.prev-badge { font-size: 0.54rem; font-weight: 800; padding: 1px 5px; border-radius: 4px; border: 1px solid currentColor; white-space: nowrap; flex-shrink: 0; }

/* MODAIS EXECUTIVOS */
.md { display: none; position: fixed; inset: 0; z-index: 1000; align-items: center; justify-content: center; padding: 16px; background: rgba(3, 7, 14, 0.78); backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px); }
.md:target { display: flex; }
.md-bg { position: absolute; inset: 0; cursor: default; }
.md-box { position: relative; width: min(780px, 92vw); height: auto; max-height: 87vh; display: flex; flex-direction: column; background: linear-gradient(180deg, #0c1524 0%, #09101c 100%); border: 1px solid rgba(0, 214, 114, 0.28); border-radius: 14px; box-shadow: 0 24px 64px rgba(0, 0, 0, 0.82), 0 0 0 1px rgba(255, 255, 255, 0.04) inset; overflow: hidden; z-index: 2; }
.md-wide-est { width: min(1080px, 95vw) !important; max-height: 91vh !important; }
.md-wide-ano { width: min(1060px, 95vw) !important; max-height: 91vh !important; }
.md-wide-std { width: min(980px, 94vw) !important; max-height: 90vh !important; }
.md-hd { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 10px 16px; background: rgba(6, 11, 20, 0.78); border-bottom: 1px solid rgba(148, 163, 184, 0.14); flex-shrink: 0; }
.md-title { display: flex; align-items: center; gap: 8px; color: #ffffff; font-size: 0.9rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.5px; }
.md-extra { margin-left: 6px; padding: 2px 8px; border-radius: 6px; background: rgba(148, 163, 184, 0.12); color: #cbd5e1; font-size: 0.66rem; font-weight: 600; text-transform: none; }
.md-x { width: 28px; height: 28px; border-radius: 8px; border: 1px solid rgba(231, 76, 60, 0.55); background: rgba(231, 76, 60, 0.10); color: #f8fafc !important; text-decoration: none !important; display: flex; align-items: center; justify-content: center; font-size: 0.85rem; font-weight: 800; transition: all 0.15s ease; flex-shrink: 0; }
.md-x:hover { background: #E74C3C; border-color: #E74C3C; color: #ffffff !important; }
.md-body { padding: 13px 16px 15px 16px; overflow-y: auto; overflow-x: hidden; flex: 1; min-height: 0; }

/* ABAS EM CSS PURO (2 E 3 ABAS) + SELETORES INTERATIVOS GLP */
.css-tabs { display: flex; flex-direction: column; }
.css-tabs > input[type="radio"] { display: none !important; }
.tab-bar { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; background: #060b14; padding: 5px; border-radius: 10px; border: 1px solid rgba(148, 163, 184, 0.16); margin-bottom: 10px; }
.tab-bar-3 { grid-template-columns: repeat(3, 1fr); }
.tab-btn { text-align: center; padding: 7px 10px; border-radius: 7px; font-size: 0.74rem; font-weight: 800; color: #94a3b8; cursor: pointer; transition: all 0.16s ease; border: 1px solid transparent; user-select: none; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tab-btn:hover { color: #f8fafc; background: rgba(148, 163, 184, 0.08); }
.tab-panes > .tab-pane { display: none; }
#tab_exp_1:checked ~ .tab-bar label[for="tab_exp_1"], #tab_exp_2:checked ~ .tab-bar label[for="tab_exp_2"], #tab_exp_3:checked ~ .tab-bar label[for="tab_exp_3"], #tab_ped_2:checked ~ .tab-bar label[for="tab_ped_2"], #tab_prev_2:checked ~ .tab-bar label[for="tab_prev_2"], #tab_prod_1:checked ~ .tab-bar label[for="tab_prod_1"], #tab_pat_1:checked ~ .tab-bar label[for="tab_pat_1"] { background: linear-gradient(90deg, rgba(0, 214, 114, 0.22), rgba(0, 214, 114, 0.08)); border-color: rgba(0, 214, 114, 0.52); color: #00FF7F; }
#tab_ped_1:checked ~ .tab-bar label[for="tab_ped_1"], #tab_prod_2:checked ~ .tab-bar label[for="tab_prod_2"], #tab_pat_2:checked ~ .tab-bar label[for="tab_pat_2"] { background: linear-gradient(90deg, rgba(0, 132, 255, 0.24), rgba(0, 132, 255, 0.08)); border-color: rgba(56, 189, 248, 0.55); color: #38bdf8; }
#tab_prev_1:checked ~ .tab-bar label[for="tab_prev_1"] { background: linear-gradient(90deg, rgba(255, 159, 28, 0.22), rgba(255, 159, 28, 0.08)); border-color: rgba(255, 159, 28, 0.55); color: #FFD600; }
#tab_exp_1:checked ~ .tab-panes > .pane-1, #tab_exp_2:checked ~ .tab-panes > .pane-2, #tab_exp_3:checked ~ .tab-panes > .pane-3, #tab_ped_1:checked ~ .tab-panes > .pane-1, #tab_ped_2:checked ~ .tab-panes > .pane-2, #tab_prev_1:checked ~ .tab-panes > .pane-1, #tab_prev_2:checked ~ .tab-panes > .pane-2, #tab_prod_1:checked ~ .tab-panes > .pane-1, #tab_prod_2:checked ~ .tab-panes > .pane-2, #tab_pat_1:checked ~ .tab-panes > .pane-1, #tab_pat_2:checked ~ .tab-panes > .pane-2 { display: block; }

/* PATIO MODERNO + COBERTURA CARRETAS + PLANO VIGENTE + PROGRAMAÇÃO PRODUÇÃO + GLP EXECUTIVO */
.pat-dest-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(215px, 1fr)); gap: 7px; margin-top: 7px; }
.pat-dest-card { background: linear-gradient(180deg, #0d1728 0%, #08101d 100%); border: 1px solid rgba(148, 163, 184, 0.16); border-left: 3px solid var(--c); border-radius: 9px; padding: 7px 9px; display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.pat-dest-top { display: flex; align-items: center; justify-content: space-between; gap: 6px; min-width: 0; }
.pat-dest-nm { color: #f8fafc; font-size: 0.73rem; font-weight: 800; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pat-dest-badge { padding: 1.5px 7px; border-radius: 999px; font-family: 'JetBrains Mono', monospace; font-size: 0.62rem; font-weight: 800; background: rgba(148, 163, 184, 0.12); border: 1px solid var(--c); color: var(--c); white-space: nowrap; flex-shrink: 0; }
.pat-dest-mid { display: flex; align-items: center; justify-content: space-between; font-size: 0.68rem; color: #94a3b8; }
.cob-row { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.16); border-radius: 9px; padding: 8px 11px; display: flex; flex-direction: column; gap: 5px; margin-bottom: 7px; }
.cob-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
.cob-nm { font-weight: 800; color: #f8fafc; font-size: 0.78rem; }
.cob-nums { font-family: 'JetBrains Mono', monospace; font-size: 0.7rem; color: #cbd5e1; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.cob-badge { font-size: 0.62rem; font-weight: 800; padding: 1.5px 7px; border-radius: 5px; border: 1px solid currentColor; white-space: nowrap; }
.cob-bar-wrap { position: relative; height: 12px; background: #101c30; border-radius: 999px; overflow: visible; }
.cob-bar-in { height: 100%; display: flex; border-radius: 999px; overflow: hidden; }
.cob-seg-g { background: #00D672; height: 100%; }
.cob-seg-b { background: #38a9ff; height: 100%; }
.cob-meta-pin { position: absolute; top: -3px; bottom: -3px; width: 2.5px; background: #FFD600; box-shadow: 0 0 8px #FFD600; }
.pv-hoje-th { background: rgba(0, 214, 114, 0.20) !important; color: #00FF7F !important; border-bottom: 2px solid #00D672 !important; }
.pv-hoje-td { background: rgba(0, 214, 114, 0.11); color: #00FF7F; font-weight: 800; border-left: 1px solid rgba(0, 214, 114, 0.35); border-right: 1px solid rgba(0, 214, 114, 0.35); }
.pv-tot-tr td { background: rgba(56, 189, 248, 0.12); font-weight: 800; color: #ffffff; border-top: 1.5px solid rgba(56, 189, 248, 0.45); }
.pv-banner { background: #060b14; border: 1px solid rgba(56, 189, 248, 0.28); border-left: 3px solid #38bdf8; border-radius: 9px; padding: 8px 11px; margin-bottom: 8px; font-size: 0.72rem; color: #e2e8f0; line-height: 1.45; }
.prog-split { display: grid; grid-template-columns: 1fr 1fr; gap: 11px; align-items: start; }
.prog-card { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.16); border-left: 3px solid var(--c); border-radius: 9px; padding: 7px 10px; margin-bottom: 6px; display: flex; flex-direction: column; gap: 3px; }
.prog-card.is-live { background: linear-gradient(180deg, rgba(0, 214, 114, 0.12) 0%, #07121e 100%); border-color: rgba(0, 214, 114, 0.55); box-shadow: 0 0 12px rgba(0, 214, 114, 0.16); }
.glp-scope, .glp-f-scope { display: flex; flex-direction: column; }
.glp-scope > input[type="radio"], .glp-f-scope > input[type="radio"] { display: none !important; }
.glp-sel-bar { display: flex; flex-wrap: wrap; gap: 5px; margin-bottom: 9px; }
.glp-sel-btn { flex: 1; min-width: 78px; text-align: center; padding: 5px 7px; border-radius: 8px; background: #0b1424; border: 1px solid rgba(148, 163, 184, 0.18); color: #94a3b8; font-size: 0.7rem; font-weight: 800; cursor: pointer; transition: all 0.15s ease; user-select: none; display: flex; flex-direction: column; align-items: center; gap: 2px; }
.glp-sel-btn:hover { color: #ffffff; border-color: rgba(255, 159, 28, 0.45); }
.glp-sel-st { font-size: 0.5rem; font-weight: 800; padding: 1px 5px; border-radius: 4px; letter-spacing: 0.3px; }
.glp-mpanes > .glp-mpane { display: none; }
#glp_m_0:checked ~ .glp-sel-bar label[for="glp_m_0"], #glp_m_1:checked ~ .glp-sel-bar label[for="glp_m_1"], #glp_m_2:checked ~ .glp-sel-bar label[for="glp_m_2"], #glp_m_3:checked ~ .glp-sel-bar label[for="glp_m_3"], #glp_m_4:checked ~ .glp-sel-bar label[for="glp_m_4"], #glp_m_5:checked ~ .glp-sel-bar label[for="glp_m_5"] { background: linear-gradient(180deg, rgba(255, 159, 28, 0.22), rgba(255, 159, 28, 0.06)); border-color: #FF9F1C; color: #ffffff; box-shadow: 0 0 10px rgba(255, 159, 28, 0.20); }
#glp_m_0:checked ~ .glp-mpanes > .glp-mpane-0, #glp_m_1:checked ~ .glp-mpanes > .glp-mpane-1, #glp_m_2:checked ~ .glp-mpanes > .glp-mpane-2, #glp_m_3:checked ~ .glp-mpanes > .glp-mpane-3, #glp_m_4:checked ~ .glp-mpanes > .glp-mpane-4, #glp_m_5:checked ~ .glp-mpanes > .glp-mpane-5 { display: block; }
.glp-f-bar { display: inline-flex; flex-wrap: wrap; gap: 4px; background: #0b1424; border: 1px solid rgba(148, 163, 184, 0.16); border-radius: 8px; padding: 3px; margin-bottom: 7px; }
.glp-f-bar label { flex: 1; text-align: center; padding: 3px 7px; border-radius: 6px; font-size: 0.64rem; font-weight: 800; color: #94a3b8; cursor: pointer; white-space: nowrap; transition: all 0.14s ease; user-select: none; }
.glp-f-bar label:hover { color: #ffffff; }
.glp-f-panes > .glp-f-pane { display: none; }
#glp_f_0:checked ~ .glp-f-bar label[for="glp_f_0"] { background: rgba(255, 159, 28, 0.22); color: #FF9F1C; }
#glp_f_1:checked ~ .glp-f-bar label[for="glp_f_1"] { background: rgba(56, 189, 248, 0.22); color: #38bdf8; }
#glp_f_2:checked ~ .glp-f-bar label[for="glp_f_2"] { background: rgba(0, 214, 114, 0.22); color: #00D672; }
#glp_f_3:checked ~ .glp-f-bar label[for="glp_f_3"] { background: rgba(255, 159, 28, 0.22); color: #FFD600; }
#glp_f_0:checked ~ .glp-f-panes > .glp-fp-0, #glp_f_1:checked ~ .glp-f-panes > .glp-fp-1, #glp_f_2:checked ~ .glp-f-panes > .glp-fp-2, #glp_f_3:checked ~ .glp-f-panes > .glp-fp-3 { display: block; }
.glp-maq-card { background: linear-gradient(180deg, #0d1728 0%, #08101c 100%); border: 1px solid rgba(148, 163, 184, 0.16); border-left: 3px solid #FF9F1C; border-radius: 9px; padding: 7px 10px; margin-bottom: 6px; display: flex; flex-direction: column; gap: 4px; }
.glp-abast-badge { display: inline-flex; align-items: center; gap: 4px; padding: 1.5px 7px; border-radius: 999px; background: rgba(56, 189, 248, 0.15); border: 1px solid rgba(56, 189, 248, 0.45); color: #7dd3fc; font-size: 0.61rem; font-weight: 800; white-space: nowrap; }

/* FROTA: CARDS CLICÁVEIS DISPONÍVEIS / INDISPONÍVEIS + SIDEBAR VERTICAL 210px */
.eq-scope { display: flex; flex-direction: column; }
.eq-scope > input[type="radio"] { display: none !important; }
.mini-click { cursor: pointer; transition: all 0.16s ease; display: block; }
.mini-click:hover { transform: translateY(-1px); filter: brightness(1.15); }
.eq-layout { display: grid; grid-template-columns: 210px minmax(0, 1fr); gap: 12px; align-items: start; }
.eq-side { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.16); border-radius: 10px; padding: 6px; display: flex; flex-direction: column; gap: 4px; }
.eq-side label { display: flex; align-items: center; justify-content: space-between; gap: 6px; padding: 8px 10px; border-radius: 8px; font-size: 0.74rem; font-weight: 700; color: #cbd5e1; cursor: pointer; border: 1px solid transparent; transition: all 0.15s ease; user-select: none; }
.eq-side label:hover { background: rgba(255, 159, 28, 0.10); color: #ffffff; }
.eq-side .eq-cnt { font-family: 'JetBrains Mono', monospace; font-size: 0.66rem; padding: 1px 6px; border-radius: 999px; background: rgba(148, 163, 184, 0.14); color: #94a3b8; }
.eq-panes > .eq-pane { display: none; }
#tab_eq_0:checked ~ .eq-layout .eq-side label[for="tab_eq_0"], #tab_eq_1:checked ~ .eq-layout .eq-side label[for="tab_eq_1"], #tab_eq_2:checked ~ .eq-layout .eq-side label[for="tab_eq_2"], #tab_eq_3:checked ~ .eq-layout .eq-side label[for="tab_eq_3"], #tab_eq_4:checked ~ .eq-layout .eq-side label[for="tab_eq_4"], #tab_eq_5:checked ~ .eq-layout .eq-side label[for="tab_eq_5"], #tab_eq_6:checked ~ .eq-layout .eq-side label[for="tab_eq_6"] { background: linear-gradient(90deg, rgba(255, 159, 28, 0.22), rgba(255, 159, 28, 0.06)); border-color: rgba(255, 159, 28, 0.55); color: #FF9F1C; }
#tab_eq_all_ok:checked ~ .cols label[for="tab_eq_all_ok"] { background: rgba(0, 214, 114, 0.16); border-color: #00FF7F !important; box-shadow: 0 0 14px rgba(0, 214, 114, 0.25); }
#tab_eq_all_off:checked ~ .cols label[for="tab_eq_all_off"] { background: rgba(231, 76, 60, 0.18); border-color: #E74C3C !important; box-shadow: 0 0 14px rgba(231, 76, 60, 0.25); }
#tab_eq_0:checked ~ .eq-layout .eq-panes > .eq-pane-0, #tab_eq_1:checked ~ .eq-layout .eq-panes > .eq-pane-1, #tab_eq_2:checked ~ .eq-layout .eq-panes > .eq-pane-2, #tab_eq_3:checked ~ .eq-layout .eq-panes > .eq-pane-3, #tab_eq_4:checked ~ .eq-layout .eq-panes > .eq-pane-4, #tab_eq_5:checked ~ .eq-layout .eq-panes > .eq-pane-5, #tab_eq_6:checked ~ .eq-layout .eq-panes > .eq-pane-6, #tab_eq_all_ok:checked ~ .eq-layout .eq-panes > .eq-pane-ok, #tab_eq_all_off:checked ~ .eq-layout .eq-panes > .eq-pane-off { display: block; }

/* ELEMENTOS DENSOS DE MODAL */
.cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(0, 1fr)); gap: 8px; }
.mini { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.16); border-radius: 10px; padding: 8px 11px; text-align: center; }
.mini .a { color: #94a3b8; font-size: 0.64rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.4px; }
.mini .b { color: #ffffff; font-size: 1.2rem; font-weight: 800; margin-top: 2px; line-height: 1.15; }
.sec-lbl { color: #cbd5e1; font-size: 0.7rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.5px; margin: 10px 0 6px 0; padding-left: 7px; border-left: 3px solid #38bdf8; display: flex; align-items: center; justify-content: space-between; }
.scroll { max-height: 300px; overflow-y: auto; }
table.tb { width: 100%; border-collapse: collapse; font-size: 0.76rem; color: #f8fafc; }
table.tb th { color: #94a3b8; font-size: 0.63rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.4px; text-align: center; padding: 6px 6px; border-bottom: 1px solid rgba(148, 163, 184, 0.18); background: rgba(6, 11, 20, 0.55); }
table.tb td { padding: 5.5px 6px; text-align: center; border-bottom: 1px dashed rgba(148, 163, 184, 0.12); }
table.tb th:first-child, table.tb td:first-child { text-align: left; }
table.tb tr:last-child td { border-bottom: none; }

/* EXPEDIÇÃO & PRODUÇÃO & EQUIPAMENTOS CARDS */
.exp-strip { background: #060b14; border: 1px solid rgba(0, 214, 114, 0.22); border-radius: 10px; padding: 9px 12px; margin-bottom: 10px; }
.exp-strip-top { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; font-size: 0.78rem; color: #cbd5e1; margin-bottom: 6px; }
.shift-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.shift-card { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.16); border-radius: 10px; padding: 9px 11px; display: flex; flex-direction: column; gap: 4px; position: relative; }
.shift-card.is-live { background: linear-gradient(180deg, rgba(0, 214, 114, 0.11) 0%, #07121e 100%); border: 1.5px solid #00D672; box-shadow: 0 0 16px rgba(0, 214, 114, 0.25); }
.shift-top { display: flex; align-items: center; justify-content: space-between; gap: 4px; }
.shift-nm { color: #e2e8f0; font-size: 0.74rem; font-weight: 800; text-transform: uppercase; }
.shift-hr { color: #94a3b8; font-size: 0.65rem; font-weight: 600; font-family: 'JetBrains Mono', monospace; }
.badge-live { display: inline-flex; align-items: center; gap: 4px; padding: 2px 6px; border-radius: 999px; background: rgba(0, 214, 114, 0.18); border: 1px solid rgba(0, 214, 114, 0.55); color: #00FF7F; font-size: 0.58rem; font-weight: 800; white-space: nowrap; }
.shift-val { font-size: 1.24rem; font-weight: 800; line-height: 1.15; margin: 1px 0; }
.shift-foot { display: flex; justify-content: space-between; align-items: center; font-size: 0.63rem; color: #94a3b8; font-weight: 600; }
.dest-empty-bar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; background: #060b14; border: 1px dashed rgba(148, 163, 184, 0.22); border-radius: 10px; padding: 9px 12px; font-size: 0.76rem; color: #94a3b8; }
.prod-top-bar { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 10px; }
.prod-stat { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.18); border-radius: 10px; padding: 8px 12px; display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.prod-stat .ps-l { color: #94a3b8; font-size: 0.68rem; font-weight: 800; text-transform: uppercase; }
.prod-stat .ps-v { font-size: 1.32rem; font-weight: 800; color: #ffffff; font-variant-numeric: tabular-nums; }
.maq-card { background: linear-gradient(180deg, #0e192b 0%, #09111e 100%); border: 1px solid rgba(148, 163, 184, 0.18); border-radius: 12px; padding: 11px 13px; margin-bottom: 9px; }
.maq-card:last-child { margin-bottom: 0; }
.maq-hd { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-bottom: 9px; }
.maq-lines { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; font-size: 0.75rem; color: #cbd5e1; }
.maq-line-pill { display: inline-flex; align-items: center; gap: 5px; background: #060b14; border: 1px solid rgba(56, 189, 248, 0.25); border-radius: 6px; padding: 3px 8px; font-size: 0.72rem; }
.lab-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }
.lab-box { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.14); border-radius: 9px; padding: 8px 9px; display: flex; flex-direction: column; gap: 3px; }
.lab-top { display: flex; align-items: center; justify-content: space-between; gap: 4px; }
.lab-nm { font-size: 0.65rem; font-weight: 800; color: #94a3b8; }
.lab-st { font-size: 0.56rem; font-weight: 800; padding: 1px 5px; border-radius: 4px; text-transform: uppercase; }
.lab-val { font-size: 1.38rem; font-weight: 800; line-height: 1.1; margin: 2px 0; }
.lab-ref { font-size: 0.62rem; color: #64748b; font-weight: 600; }
.maq-ft { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-top: 8px; padding-top: 7px; border-top: 1px dashed rgba(148, 163, 184, 0.14); font-size: 0.72rem; color: #94a3b8; }
.eq-badge-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(185px, 1fr)); gap: 8px; margin-bottom: 10px; }
.eq-badge { display: flex; flex-direction: column; gap: 3px; padding: 8px 10px; border-radius: 9px; background: #060b14; border: 1px solid rgba(0, 214, 114, 0.34); border-left: 3px solid #00D672; }
.eq-badge.is-off { background: rgba(231, 76, 60, 0.08); border-color: rgba(231, 76, 60, 0.48); border-left: 3px solid #E74C3C; }
.eq-tag { display: flex; align-items: center; justify-content: space-between; font-family: 'JetBrains Mono', monospace; font-size: 0.76rem; font-weight: 800; color: #ffffff; }
.eq-meta { font-size: 0.64rem; color: #cbd5e1; font-weight: 700; display: flex; justify-content: space-between; align-items: center; gap: 6px; min-width: 0; }
.eq-meta > span:first-child { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.eq-hm { font-family: 'JetBrains Mono', monospace; font-size: 0.62rem; color: #38bdf8; white-space: nowrap; flex-shrink: 0; }

/* MODAL ESTOQUE FÍSICO + PLANTA BAIXA EWM (2 COLUNAS LADO A LADO) */
.est-split { display: grid; grid-template-columns: 42fr 58fr; gap: 12px; align-items: start; }
.est-panel { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.14); border-radius: 11px; padding: 9px 10px; min-width: 0; }
.ewm-leg { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 8px; font-size: 0.62rem; font-weight: 700; color: #cbd5e1; text-transform: none; letter-spacing: 0; }
.ewm-leg span { display: inline-flex; align-items: center; gap: 4px; }
.ewm-blueprint { background: radial-gradient(circle at 50% 50%, rgba(56, 189, 248, 0.05) 0%, transparent 70%), repeating-linear-gradient(0deg, rgba(148, 163, 184, 0.035) 0px, rgba(148, 163, 184, 0.035) 1px, transparent 1px, transparent 16px), repeating-linear-gradient(90deg, rgba(148, 163, 184, 0.035) 0px, rgba(148, 163, 184, 0.035) 1px, transparent 1px, transparent 16px), #050911; border: 1px solid rgba(56, 189, 248, 0.24); border-radius: 10px; padding: 8px; }
.ewm-grid { display: grid; grid-template-columns: 24px minmax(0, 1fr) 30px minmax(0, 1fr); grid-template-rows: repeat(9, minmax(38px, auto)); gap: 5px; align-items: stretch; }
.ewm-side-tag { display: flex; align-items: center; justify-content: center; border-radius: 6px; writing-mode: vertical-rl; transform: rotate(180deg); font-size: 0.56rem; font-weight: 800; letter-spacing: 0.9px; text-transform: uppercase; text-align: center; padding: 4px 2px; }
.ewm-portao { grid-column: 1; grid-row: 1 / span 2; background: rgba(56, 189, 248, 0.10); border: 1px solid rgba(56, 189, 248, 0.40); color: #7dd3fc; }
.ewm-linprod { grid-column: 1; grid-row: 4 / span 4; background: rgba(0, 214, 114, 0.10); border: 1px solid rgba(0, 214, 114, 0.38); color: #6ee7b7; }
.ewm-corridor { grid-column: 3; grid-row: 1 / span 9; position: relative; border-radius: 7px; background: linear-gradient(180deg, rgba(15, 23, 42, 0.95) 0%, rgba(10, 16, 28, 0.98) 100%); border: 1px dashed rgba(148, 163, 184, 0.28); display: flex; flex-direction: column; align-items: center; justify-content: space-between; padding: 6px 2px; overflow: hidden; }
.ewm-corridor::before { content: ""; position: absolute; top: 24px; bottom: 24px; left: 50%; border-left: 1.5px dashed rgba(255, 214, 0, 0.32); transform: translateX(-50%); pointer-events: none; }
.ewm-corridor-txt { position: relative; z-index: 1; writing-mode: vertical-rl; transform: rotate(180deg); font-size: 0.56rem; font-weight: 800; letter-spacing: 1.2px; color: #94a3b8; text-transform: uppercase; background: #0c1424; padding: 6px 2px; border-radius: 4px; }
.ewm-adm { grid-column: 4; grid-row: 1; background: linear-gradient(180deg, #161f2e 0%, #101723 100%); border: 1px solid #334155; border-radius: 7px; display: flex; align-items: center; justify-content: center; text-align: center; padding: 4px 6px; color: #94a3b8; font-size: 0.6rem; font-weight: 800; letter-spacing: 0.4px; text-transform: uppercase; }
.ewm-c34-wrap { grid-column: 4; grid-row: 4 / span 2; display: grid; grid-template-columns: 1fr 1fr; gap: 5px; padding: 3px; border-radius: 8px; background: rgba(56, 189, 248, 0.05); border: 1px dashed rgba(56, 189, 248, 0.26); }
.ewm-bay { border-radius: 7px; padding: 4px 7px; border: 1px solid var(--bc); border-left: 3px solid var(--bc); background: var(--bg); display: flex; flex-direction: column; justify-content: center; gap: 2px; min-width: 0; }
.ewm-bay-top { display: flex; align-items: center; justify-content: space-between; gap: 4px; min-width: 0; }
.ewm-bay-code { font-family: 'JetBrains Mono', monospace; font-size: 0.72rem; font-weight: 800; color: #ffffff; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ewm-bay-st { font-size: 0.54rem; font-weight: 800; padding: 1px 5px; border-radius: 4px; border: 1px solid var(--bc); color: var(--bc); background: rgba(6, 11, 20, 0.72); white-space: nowrap; flex-shrink: 0; }
.ewm-bay-load { display: flex; align-items: center; justify-content: space-between; gap: 4px; font-size: 0.66rem; font-family: 'JetBrains Mono', monospace; }
.ewm-bay-mat { color: #e2e8f0; font-weight: 800; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ewm-bay-ton { color: var(--bc); font-weight: 800; white-space: nowrap; flex-shrink: 0; }
.ewm-c34-wrap .ewm-bay { padding: 5px 6px; }
.ewm-c34-wrap .ewm-bay-st { font-size: 0.5rem; padding: 1px 4px; }
.ewm-c34-wrap .ewm-bay-load { font-size: 0.62rem; }
.ewm-footer { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; margin-top: 7px; padding-top: 7px; border-top: 1px dashed rgba(148, 163, 184, 0.22); }

/* MODAL COMPARATIVO ANUAL (#md-ano — 2 COLUNAS PURAS 2.4fr + 1.1fr) & PÁTIO 2 COLUNAS & ORGANOGRAMA BAFÔMETRO */
.ano-split-meta { display: grid; grid-template-columns: 2.4fr 1.1fr; gap: 13px; align-items: stretch; }
.ano-kpi-2x2 { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; }
.ano-kpi { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.16); border-left: 3px solid var(--c); border-radius: 9px; padding: 7px 9px; display: flex; flex-direction: column; justify-content: space-between; gap: 2px; min-width: 0; }
.ano-kpi .ak-l { color: #94a3b8; font-size: 0.57rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.25px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ano-kpi .ak-v { color: #ffffff; font-size: 1.08rem; font-weight: 800; line-height: 1.1; white-space: nowrap; }
.ano-kpi .ak-s { color: #94a3b8; font-size: 0.6rem; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.glp-split { display: grid; grid-template-columns: 48fr 52fr; gap: 12px; align-items: start; }
.pat-split-2 { display: grid; grid-template-columns: 44fr 56fr; gap: 12px; align-items: start; }
.pat-funnel-row { background: #08101d; border: 1px solid rgba(148, 163, 184, 0.15); border-left: 3.5px solid var(--c); border-radius: 9px; padding: 8px 10px; margin-bottom: 7px; display: flex; flex-direction: column; gap: 5px; }
.pat-funnel-row:last-child { margin-bottom: 0; }
.pat-funnel-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.org-head { display: grid; grid-template-columns: 1.15fr 1fr; gap: 10px; margin-bottom: 12px; }
.org-tree { display: flex; flex-direction: column; align-items: center; padding: 4px 2px; }
.org-lvl-lbl { font-size: 0.58rem; font-weight: 800; letter-spacing: 0.9px; text-transform: uppercase; color: #94a3b8; margin-bottom: 5px; }
.org-stem { width: 2px; height: 14px; background: linear-gradient(180deg, rgba(0, 214, 114, 0.65), rgba(56, 189, 248, 0.55)); }
.org-branch-bar { width: 76%; height: 2px; background: rgba(56, 189, 248, 0.45); position: relative; margin-bottom: 0; }
.org-lvl1-row { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; }
.org-leader-card { background: linear-gradient(180deg, rgba(255, 214, 0, 0.12) 0%, #07121e 100%); border: 1.5px solid rgba(255, 214, 0, 0.60); border-radius: 10px; padding: 7px 14px; text-align: center; min-width: 175px; box-shadow: 0 0 14px rgba(255, 214, 0, 0.14); }
.org-lvl2-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; width: 100%; }
.org-cell { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.16); border-top: 3px solid var(--c); border-radius: 10px; padding: 8px 10px; position: relative; }
.org-cell::before { content: ""; position: absolute; top: -11px; left: 50%; width: 2px; height: 10px; background: rgba(56, 189, 248, 0.45); transform: translateX(-50%); }
.org-cell-hd { display: flex; align-items: center; justify-content: space-between; font-size: 0.68rem; font-weight: 800; color: var(--c); text-transform: uppercase; letter-spacing: 0.4px; margin-bottom: 6px; padding-bottom: 4px; border-bottom: 1px solid rgba(148, 163, 184, 0.12); }
.org-person-pill { display: flex; align-items: center; justify-content: space-between; gap: 6px; padding: 4px 7px; border-radius: 6px; background: #0b1424; border: 1px solid rgba(148, 163, 184, 0.12); margin-bottom: 4px; font-size: 0.7rem; }
.org-person-pill:last-child { margin-bottom: 0; }
.org-lvl3-box { width: 100%; background: #060b14; border: 1px solid rgba(0, 214, 114, 0.25); border-top: 3px solid #00D672; border-radius: 10px; padding: 8px 11px; }
.org-aux-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(175px, 1fr)); gap: 6px; margin-top: 6px; }
.ano-card { background: #060b14; border: 1px solid rgba(148, 163, 184, 0.14); border-radius: 11px; padding: 10px 11px; min-width: 0; display: flex; flex-direction: column; }
.ano-bar-list { display: flex; flex-direction: column; gap: 3px; }
.ano-bar-list-tall { display: flex; flex-direction: column; justify-content: space-between; flex: 1; gap: 5px; }
.ano-m-row { display: grid; grid-template-columns: 82px minmax(0, 1fr); align-items: center; gap: 7px; padding: 3px 6px; border-radius: 6px; border: 1px solid transparent; }
.ano-m-row.is-now { background: rgba(0, 214, 114, 0.09); border-color: rgba(0, 214, 114, 0.38); }
.ano-m-lbl { display: inline-flex; align-items: center; gap: 4px; font-family: 'JetBrains Mono', monospace; font-size: 0.7rem; font-weight: 800; color: #e2e8f0; white-space: nowrap; }
.ano-now-tag { font-size: 0.5rem; font-weight: 800; padding: 1px 4px; border-radius: 4px; background: rgba(0, 214, 114, 0.22); border: 1px solid rgba(0, 214, 114, 0.55); color: #00FF7F; }
.ano-m-bars { display: flex; flex-direction: column; gap: 2.5px; min-width: 0; }
.ano-m-track { display: grid; grid-template-columns: minmax(0, 1fr) 72px; align-items: center; gap: 6px; }
.ano-m-rail { height: 7.5px; border-radius: 999px; background: #101b2e; overflow: hidden; }
.ano-m-fill { height: 100%; border-radius: 999px; }
.ano-m-num { font-family: 'JetBrains Mono', monospace; font-size: 0.65rem; font-weight: 700; text-align: right; white-space: nowrap; line-height: 1.1; }
.meta-hero { background: linear-gradient(180deg, rgba(255, 214, 0, 0.11) 0%, #07101d 100%); border: 1.5px solid rgba(255, 214, 0, 0.55); border-radius: 11px; padding: 10px 12px; text-align: center; }
.meta-hero .mh-lbl { color: #FFD600; font-size: 0.64rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.5px; }
.meta-hero .mh-val { color: #ffffff; font-size: 1.85rem; font-weight: 900; line-height: 1.1; margin: 3px 0; }
.meta-hero .mh-sub { color: #cbd5e1; font-size: 0.68rem; font-weight: 600; }
.baf-grp-hd { font-size: 0.62rem; font-weight: 800; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.6px; padding: 5px 0 2px 0; border-bottom: 1px solid rgba(148, 163, 184, 0.14); margin-top: 4px; }

/* SCROLLBAR FINA EXECUTIVA */
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: #060b14; }
::-webkit-scrollbar-thumb { background: #1e293b; border-radius: 999px; }
::-webkit-scrollbar-thumb:hover { background: #334155; }

/* RESPONSIVIDADE < 1280px */
@media (max-width: 1279px) {
    #app { display: flex; flex-direction: column; min-height: 100vh; width: 100%; }
    .sb { position: sticky; top: 0; width: 100%; height: auto; border-right: none; border-bottom: 1px solid rgba(0, 214, 114, 0.22); padding: 8px 12px; gap: 8px; }
    .sb-logo { flex-direction: row; align-items: center; justify-content: space-between; margin-bottom: 0; padding-bottom: 6px; gap: 10px; }
    .sb-eldorado { padding: 4px 10px; }
    .sb-eldorado img { max-height: 32px; }
    .sb-brand-div, .sb-sep, .sb-st { display: none; }
    .sb-nav { flex-direction: row; justify-content: flex-start; overflow-x: auto; gap: 6px; padding-bottom: 2px; }
    .dash { padding: 10px 12px 54px 12px; display: flex; flex-direction: column; gap: 10px; }
    .hd { grid-template-columns: 1fr; justify-items: center; padding: 10px 12px; gap: 8px; }
    .hd-left, .hd-right-wrap { justify-self: center; flex-wrap: wrap; justify-content: center; }
    .r2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .r3 { grid-template-columns: 1fr; }
    .r4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    #evol-slot { min-height: 290px; }
    .lab-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .shift-grid, .est-split, .ano-split-meta, .glp-split, .eq-layout, .prog-split, .pat-split-2, .org-head, .org-lvl2-grid { grid-template-columns: 1fr; }
    .ano-kpi-5 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
"""

# ==============================================================================
# 🖨️ COMPONENTES VISUAIS & HELPERS DE RENDERIZAÇÃO
# ==============================================================================
def pill(txt, cor, fg="#060b14"):
    return f'<span class="pill" style="background:{cor};color:{fg};">{esc(txt)}</span>'


def ktile(href, titulo, ico, valor, unid, sub, cor, pct=None):
    barra = f'<div class="bar"><div style="width:{pct:.0f}%"></div></div>' if pct is not None else '<div style="height:5px;margin-top:3px;"></div>'
    return (
        f'<a class="pn kpi tile" href="#{href}" style="--c:{cor};"><span class="exp">⤢</span>'
        f'<div class="l"><span>{ico}</span>{titulo}</div>'
        f'<div class="v">{valor} <span>{unid}</span></div>'
        f'<div class="s">{sub}</div>{barra}</a>'
    )


def tile(href, titulo, ico, corpo, cor="rgba(0, 214, 114, 0.18)", extra_hd="", manut=False):
    cls_m = " pn-manut" if manut else ""
    mbadge = '<span class="manut-badge">MANUTENÇÃO</span>' if manut else ""
    return (
        f'<a class="pn tile{cls_m}" href="#{href}" style="border-color:{cor};"><span class="exp">⤢</span>'
        f'<div class="pn-t"><span>{ico}</span><span class="pn-ttl">{titulo}</span>{extra_hd}{mbadge}</div>'
        f'<div class="flexfill">{corpo}</div></a>'
    )


def modal(id_, titulo, ico, corpo, cor="rgba(0, 214, 114, 0.32)", extra="", sec_id="", box_cls="", manut=False):
    ex_html = f'<span class="md-extra">{esc(extra)}</span>' if extra else ""
    mbadge = '<span class="manut-badge" style="margin-left:8px;">MANUTENÇÃO</span>' if manut else ""
    anchor_sec = f'<div id="{sec_id}"></div>' if sec_id else ""
    cls_full = f"md-box {box_cls}".strip()
    borda_m = "rgba(255, 159, 28, 0.55)" if manut else cor
    return (
        f'<div class="md" id="{id_}"><a class="md-bg" href="#sec-topo" aria-label="Fechar"></a>'
        f'<div class="{cls_full}" style="border-color:{borda_m};{"border-top:3px solid #FF9F1C;" if manut else ""}">'
        f'<div class="md-hd"><div class="md-title"><span>{ico}</span>{titulo}{mbadge}{ex_html}</div>'
        f'<a class="md-x" href="#sec-topo" title="Fechar">✕</a></div>'
        f'<div class="md-body">{anchor_sec}{corpo}</div></div></div>'
    )


def svg_donut(segments, center_top, center_sub="", size=98, stroke=12, top_color="#ffffff"):
    cx = cy = size / 2.0
    r = (size - stroke) / 2.0
    circ = 2.0 * 3.14159265 * r
    arcs, offset = "", 0.0
    for pct_val, col in segments:
        p = max(0.0, min(100.0, float(pct_val or 0.0)))
        if p <= 0.0:
            continue
        dash = (p / 100.0) * circ
        arcs += (
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.2f}" fill="none" stroke="{col}" '
            f'stroke-width="{stroke}" stroke-dasharray="{dash:.2f} {circ:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {cx:.1f} {cy:.1f})"/>'
        )
        offset += dash
    fs_top = max(12, int(size * 0.19))
    fs_sub = max(8, int(size * 0.095))
    y_top = cy + (fs_top * 0.12 if center_sub else fs_top * 0.35)
    sub_svg = f'<text x="{cx:.1f}" y="{cy + fs_top * 0.85:.1f}" text-anchor="middle" fill="#94a3b8" font-size="{fs_sub}" font-weight="700">{esc(center_sub)}</text>' if center_sub else ""
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" style="flex-shrink:0;display:block;">'
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.2f}" fill="none" stroke="#132036" stroke-width="{stroke}"/>'
        f'{arcs}'
        f'<text x="{cx:.1f}" y="{y_top:.1f}" text-anchor="middle" fill="{top_color}" font-size="{fs_top}" font-weight="800" font-family="JetBrains Mono,monospace">{esc(center_top)}</text>'
        f'{sub_svg}</svg>'
    )


# ---------- WIDGET INTERATIVO EVOLUÇÃO OPERACIONAL (CURVA HORÁRIA — components.v1.html) ----------
sh_pts = serie_expedicao(hoje_date) if lins_exp else [(0.0, 0)]
so_pts = serie_expedicao(ontem_date) if lins_exp else [(0.0, 0)]
def _gerar_projecao_branca(sh_list, vol_atual, prev_24h, dt_ref):
    # Paradas programadas: troca de turno (23h30-00h30, 07h30-08h30, 15h30-16h30), ceia (03h00-04h00) e refeição (12h00-13h00, 20h00-21h00)
    h_fim = sh_list[-1][0] if sh_list else max(0.0, dt_ref.hour + dt_ref.minute / 60.0)
    v_fim = float(sh_list[-1][1]) if sh_list else float(vol_atual or 0.0)
    meta_24h = float(prev_24h or vol_atual or 0.0)
    if meta_24h < v_fim:
        meta_24h = v_fim
    if h_fim >= 23.95:
        return [[round(h_fim, 4), int(round(v_fim))]]

    def _em_parada(h_val):
        h_mod = h_val % 24.0
        if h_mod >= 23.5 or h_mod <= 0.5:
            return True
        if 3.0 <= h_mod <= 4.0:
            return True
        if 7.5 <= h_mod <= 8.5:
            return True
        if 12.0 <= h_mod <= 13.0:
            return True
        if 15.5 <= h_mod <= 16.5:
            return True
        if 20.0 <= h_mod <= 21.0:
            return True
        return False

    # Gera pontos de 5 em 5 minutos (1/12 h) para degraus nítidos nas paradas
    step_h = 1.0 / 12.0
    cur_h = h_fim
    intervalos = []
    while cur_h < 24.0 - 1e-9:
        nxt_h = min(24.0, cur_h + step_h)
        mid_h = (cur_h + nxt_h) / 2.0
        folga_madrugada = (dt_ref.weekday() in [6, 0] and mid_h < 8.0)
        ativo = (not folga_madrugada) and (not _em_parada(mid_h))
        intervalos.append((cur_h, nxt_h, (nxt_h - cur_h) if ativo else 0.0))
        cur_h = nxt_h

    horas_ativas = sum(iv[2] for iv in intervalos)
    saldo_rest = max(0.0, meta_24h - v_fim)
    pts_proj = [[round(h_fim, 4), int(round(v_fim))]]
    acum = v_fim
    for _, nxt_h, dur_ativa in intervalos:
        if horas_ativas > 0 and dur_ativa > 0:
            acum += saldo_rest * (dur_ativa / horas_ativas)
        pts_proj.append([round(nxt_h, 4), int(round(acum))])
    return pts_proj


proj_pts = _gerar_projecao_branca(sh_pts, vol_hoje, prev_carr, agora_br)
evol_payload_json = json.dumps({"hoje": sh_pts, "ontem": so_pts, "proj": proj_pts}, ensure_ascii=False)

EVOL_WIDGET_HTML = f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{width:100%;height:100%;overflow:hidden;background:#09101c;font-family:'Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:#f8fafc;}}
.card{{width:100%;height:100%;display:flex;flex-direction:column;background:linear-gradient(180deg,#0c1524 0%,#09101c 100%);border:1px solid rgba(0,214,114,0.22);border-radius:12px;padding:8px 11px;position:relative;overflow:hidden;}}
.hd{{display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:5px;flex-shrink:0;}}
.ttl{{color:#f1f5f9;font-weight:800;font-size:11.5px;text-transform:uppercase;letter-spacing:.3px;display:flex;align-items:center;gap:5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;}}
.ctrls{{display:flex;align-items:center;gap:5px;flex-shrink:0;}}
.seg{{display:inline-flex;background:#060b14;border:1px solid rgba(148,163,184,0.20);border-radius:7px;padding:2px;gap:2px;}}
.seg button{{background:transparent;border:1px solid transparent;color:#94a3b8;font-size:9.5px;font-weight:800;padding:2px 7px;border-radius:5px;cursor:pointer;transition:all .15s;white-space:nowrap;}}
.seg button:hover{{color:#fff;}}
.seg button.on{{background:rgba(0,214,114,0.20);border-color:rgba(0,214,114,0.52);color:#00FF7F;}}
.seg button.on-blue{{background:rgba(56,189,248,0.20);border-color:rgba(56,189,248,0.55);color:#38bdf8;}}
.seg button.on-white{{background:rgba(248,250,252,0.18);border-color:rgba(248,250,252,0.55);color:#ffffff;}}
.btn-exp{{color:#64748b;background:transparent;border:none;font-size:13px;cursor:pointer;padding:0 2px;line-height:1;}}
.btn-exp:hover{{color:#00D672;}}
.body{{flex:1;min-height:0;position:relative;display:flex;flex-direction:column;}}
canvas#chart{{width:100%;height:100%;display:block;cursor:crosshair;}}
.tip{{position:absolute;pointer-events:none;display:none;z-index:20;background:rgba(6,11,20,0.96);border:1px solid rgba(0,214,114,0.52);border-radius:8px;padding:6px 9px;box-shadow:0 8px 24px rgba(0,0,0,0.7);font-size:11px;min-width:154px;}}
.tip-t{{font-family:'JetBrains Mono',monospace;font-size:10px;color:#94a3b8;font-weight:700;margin-bottom:2px;}}
.tip-s{{font-size:9.5px;font-weight:800;margin-bottom:4px;border-bottom:1px solid rgba(148,163,184,0.16);padding-bottom:3px;}}
.tip-r{{display:flex;justify-content:space-between;align-items:center;gap:10px;font-variant-numeric:tabular-nums;margin-top:2px;}}
</style></head><body>
<div class="card">
  <div class="hd">
    <div class="ttl"><span>📊</span><span>Evolução Operacional</span></div>
    <div class="ctrls">
      <div class="seg">
        <button id="bBoth" class="on" onclick="setFilter('both')">Ambos</button>
        <button id="bHoje" onclick="setFilter('hoje')">Hoje</button>
        <button id="bOntem" onclick="setFilter('ontem')">Ontem (D-1)</button>
        <button id="bProj" class="on-white" onclick="toggleProj()">Proj. 24h</button>
      </div>
      <button class="btn-exp" title="Abrir modal Expedição" onclick="openExp()">⤢</button>
    </div>
  </div>
  <div class="body" id="chartBody">
    <canvas id="chart"></canvas>
    <div class="tip" id="tip"></div>
  </div>
</div>
<script>
const DATA = {evol_payload_json};
let curFilter = 'both';
let showProj = true;
let geom = null;

function fmtT(n){{ return Math.round(n).toString().replace(/\\B(?=(\\d{{3}})+(?!\\d))/g, '.'); }}
function fmtH(h){{ const hh = Math.floor(h), mm = Math.min(59, Math.round((h - hh)*60)); return String(hh).padStart(2,'0') + ':' + String(mm).padStart(2,'0'); }}
function openExp(){{ try{{ window.parent.location.hash = '#md-exp'; }}catch(e){{}} }}

function janelaInfo(xh){{
  const hm = ((xh % 24) + 24) % 24;
  if(hm >= 23.5 || hm <= 0.5) return {{ txt: '🔄 Troca de Turno (23h30–00h30)', cor: '#FFD600', parada: true }};
  if(hm >= 3.0 && hm <= 4.0) return {{ txt: '🍽️ Ceia (03h00–04h00)', cor: '#FF9F1C', parada: true }};
  if(hm >= 7.5 && hm <= 8.5) return {{ txt: '🔄 Troca de Turno (07h30–08h30)', cor: '#FFD600', parada: true }};
  if(hm >= 12.0 && hm <= 13.0) return {{ txt: '🍽️ Refeição (12h00–13h00)', cor: '#FF9F1C', parada: true }};
  if(hm >= 15.5 && hm <= 16.5) return {{ txt: '🔄 Troca de Turno (15h30–16h30)', cor: '#FFD600', parada: true }};
  if(hm >= 20.0 && hm <= 21.0) return {{ txt: '🍽️ Refeição (20h00–21h00)', cor: '#FF9F1C', parada: true }};
  return {{ txt: '⚡ Janela Operacional', cor: '#00FF7F', parada: false }};
}}

function interp(pts, xh){{
  if(!pts || !pts.length) return null;
  if(xh < pts[0][0] || xh > pts[pts.length-1][0]) return null;
  for(let i=0;i<pts.length-1;i++){{
    const a=pts[i], b=pts[i+1];
    if(xh >= a[0] && xh <= b[0]){{
      const t = (b[0]===a[0]) ? 0 : (xh - a[0]) / (b[0] - a[0]);
      return a[1] + t*(b[1]-a[1]);
    }}
  }}
  return pts[pts.length-1][1];
}}

function drawPolyline(ctx, pts, px, py, color, width, dash){{
  if(!pts || pts.length < 2) return;
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.setLineDash(dash || []);
  ctx.beginPath();
  pts.forEach((p, idx) => {{
    const x = px(p[0]), y = py(p[1]);
    if(idx === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  }});
  ctx.stroke();
  ctx.restore();
}}

function renderChart(hoverXh, hoverPos){{
  const canvas = document.getElementById('chart');
  const body = document.getElementById('chartBody');
  const rcBox = body ? body.getBoundingClientRect() : {{ width: 720, height: 240 }};
  const W = Math.max(300, Math.round(rcBox.width || 720));
  const H = Math.max(140, Math.round(rcBox.height || 240));
  const dpr = Math.min(2.5, window.devicePixelRatio || 1);

  if(canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)){{
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
  }}

  const ctx = canvas.getContext('2d');
  ctx.save();
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, W, H);

  const L = 42, R = 12, T = 10, B = 22;
  const sh = DATA.hoje || [[0,0]], so = DATA.ontem || [[0,0]], sp = DATA.proj || [];
  let vals = [1000];
  if(curFilter==='both' || curFilter==='hoje') vals = vals.concat(sh.map(p=>p[1]));
  if(curFilter==='both' || curFilter==='ontem') vals = vals.concat(so.map(p=>p[1]));
  if(showProj && sp.length) vals = vals.concat(sp.map(p=>p[1]));
  let ymax = Math.max(...vals);
  const step = ymax <= 6000 ? 1000 : 2000;
  ymax = (Math.floor(ymax/step)+1)*step;

  const px = h => L + (h/24)*(W-L-R);
  const py = v => T + (H-T-B)*(1 - v/ymax);
  geom = {{ W, H, L, R, T, B, ymax, px, py }};

  ctx.font = '600 10.5px Inter, -apple-system, sans-serif';
  ctx.textBaseline = 'middle';
  for(let v=0; v<=ymax; v+=step){{
    const y = Math.round(py(v)) + 0.5;
    ctx.save();
    ctx.strokeStyle = '#16243a';
    ctx.lineWidth = 1;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(L, y);
    ctx.lineTo(W - R, y);
    ctx.stroke();
    ctx.restore();

    ctx.fillStyle = '#94a3b8';
    ctx.textAlign = 'right';
    ctx.fillText(v > 0 ? (v/1000) + 'k' : '0', L - 7, y);
  }}

  ctx.textAlign = 'center';
  for(let h=0; h<=24; h+=4){{
    const x = px(h);
    ctx.fillStyle = '#94a3b8';
    ctx.fillText(String(h).padStart(2,'0') + 'h', x, H - 6);
  }}

  if((curFilter==='both' || curFilter==='ontem') && so.length > 1){{
    drawPolyline(ctx, so, px, py, '#38bdf8', 2.0, [5, 4]);
  }}

  if((curFilter==='both' || curFilter==='hoje') && sh.length > 1){{
    const grad = ctx.createLinearGradient(0, T, 0, H - B);
    grad.addColorStop(0, 'rgba(0, 214, 114, 0.30)');
    grad.addColorStop(1, 'rgba(0, 214, 114, 0.01)');
    ctx.save();
    ctx.beginPath();
    sh.forEach((p, idx) => {{
      const x = px(p[0]), y = py(p[1]);
      if(idx === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }});
    const last = sh[sh.length - 1];
    ctx.lineTo(px(last[0]), py(0));
    ctx.lineTo(px(0), py(0));
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();
    ctx.restore();

    drawPolyline(ctx, sh, px, py, '#00D672', 2.6, []);

    ctx.beginPath();
    ctx.arc(px(last[0]), py(last[1]), 4, 0, Math.PI * 2);
    ctx.fillStyle = '#00D672';
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = '#060b14';
    ctx.stroke();
  }}

  if(showProj && sp.length > 1){{
    drawPolyline(ctx, sp, px, py, '#ffffff', 2.2, [4, 3]);
  }}

  const tip = document.getElementById('tip');
  if(typeof hoverXh === 'number' && !Number.isNaN(hoverXh)){{
    const gx = px(hoverXh);
    ctx.save();
    ctx.strokeStyle = 'rgba(248, 250, 252, 0.45)';
    ctx.lineWidth = 1.2;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(gx, T);
    ctx.lineTo(gx, H - B);
    ctx.stroke();
    ctx.restore();

    const vh = (curFilter==='both'||curFilter==='hoje') ? interp(sh, hoverXh) : null;
    const vo = (curFilter==='both'||curFilter==='ontem') ? interp(so, hoverXh) : null;
    const vp = showProj ? interp(sp, hoverXh) : null;

    const drawPt = (val, col) => {{
      if(val === null) return;
      ctx.beginPath();
      ctx.arc(gx, py(val), 4.5, 0, Math.PI * 2);
      ctx.fillStyle = col;
      ctx.fill();
      ctx.lineWidth = 1.8;
      ctx.strokeStyle = '#060b14';
      ctx.stroke();
    }};
    drawPt(vh, '#00FF7F');
    drawPt(vo, '#38bdf8');
    drawPt(vp, '#ffffff');

    if(vh !== null || vo !== null || vp !== null){{
      let rows = `<div class="tip-t">⏱️ Horário: ${{fmtH(hoverXh)}}</div>`;
      if(vh !== null) rows += `<div class="tip-r"><span style="color:#00FF7F;font-weight:700;">● Hoje</span><b>${{fmtT(vh)}} t</b></div>`;
    if(vo !== null) rows += `<div class="tip-r"><span style="color:#38bdf8;font-weight:700;">● Ontem</span><b>${{fmtT(vo)}} t</b></div>`;
    if(vh !== null && vo !== null){{
      const difVol = Math.round(vh - vo);
      const difCor = difVol >= 0 ? '#00D672' : '#FF9F1C';
      rows += `<div class="tip-r" style="border-top:1px dashed rgba(148,163,184,0.2);padding-top:2px;margin-top:2px;"><span style="color:#cbd5e1;font-weight:700;">Dif. (Hoje−Ontem)</span><b style="color:${{difCor}};">${{difVol >= 0 ? '+' : ''}}${{fmtT(difVol)}} t</b></div>`;
    }}
    if(vp !== null) rows += `<div class="tip-r"><span style="color:#ffffff;font-weight:700;">┄ Projeção</span><b>${{fmtT(vp)}} t</b></div>`;
      tip.innerHTML = rows;
      tip.style.display = 'block';
      const br = body.getBoundingClientRect();
      let tx = (hoverPos ? hoverPos.x : (gx - br.left)) + 12;
      let ty = (hoverPos ? hoverPos.y : T + 8) - 16;
      if(tx + 170 > br.width) tx = (hoverPos ? hoverPos.x : (gx - br.left)) - 174;
      if(ty < 4) ty = 4;
      if(ty + 96 > br.height) ty = br.height - 98;
      tip.style.left = tx + 'px';
      tip.style.top = ty + 'px';
    }} else if(tip){{
      tip.style.display = 'none';
    }}
  }} else if(tip){{
    tip.style.display = 'none';
  }}

  ctx.restore();
}}

(function bindEvents(){{
  const canvas = document.getElementById('chart');
  const body = document.getElementById('chartBody');
  canvas.addEventListener('mousemove', function(ev){{
    if(!geom || !body) return;
    const rc = canvas.getBoundingClientRect();
    const br = body.getBoundingClientRect();
    const xLocal = ev.clientX - rc.left;
    const xh = Math.max(0, Math.min(24, ((xLocal - geom.L) / (geom.W - geom.L - geom.R)) * 24));
    renderChart(xh, {{ x: ev.clientX - br.left, y: ev.clientY - br.top }});
  }});
  canvas.addEventListener('mouseleave', function(){{ renderChart(null, null); }});
}})();

function setFilter(f){{
  curFilter = f;
  document.getElementById('bBoth').className = f==='both' ? 'on' : '';
  document.getElementById('bHoje').className = f==='hoje' ? 'on' : '';
  document.getElementById('bOntem').className = f==='ontem' ? 'on-blue' : '';
  renderChart(null, null);
}}

function toggleProj(){{
  showProj = !showProj;
  document.getElementById('bProj').className = showProj ? 'on-white' : '';
  renderChart(null, null);
}}

function syncSlot(){{
  try{{
    const pdoc = window.parent.document;
    const slot = pdoc.getElementById('evol-slot');
    const fe = window.frameElement;
    if(!slot || !fe) return;
    const box = fe.closest('[data-testid="stElementContainer"]') || fe.parentElement;
    const r = slot.getBoundingClientRect();
    if(r.width > 40 && r.height > 40){{
      box.style.setProperty('position', 'fixed', 'important');
      box.style.setProperty('left', r.left + 'px', 'important');
      box.style.setProperty('top', r.top + 'px', 'important');
      box.style.setProperty('width', r.width + 'px', 'important');
      box.style.setProperty('height', r.height + 'px', 'important');
      box.style.setProperty('z-index', '25', 'important');
      fe.style.setProperty('height', r.height + 'px', 'important');
      fe.style.setProperty('width', r.width + 'px', 'important');
      renderChart(null, null);
    }}
  }}catch(e){{}}
}}

renderChart(null, null);
syncSlot();
try{{
  window.parent.addEventListener('resize', syncSlot);
  window.parent.addEventListener('scroll', syncSlot, true);
  const sEl = window.parent.document.getElementById('evol-slot');
  if(sEl && window.parent.ResizeObserver) new window.parent.ResizeObserver(syncSlot).observe(sEl);
}}catch(e){{}}
setTimeout(syncSlot, 120);
setTimeout(syncSlot, 450);
</script></body></html>"""

# ---------- CARD CENTRAL FILEIRA 2: PLANO VS CARR. HOJE (BARRAS VISUAIS + 3 BOTÕES: PCP | PCE | MÊS) ----------
m_prod_cur = mes_atual_fech["prod"] if mes_atual_fech else prod_hoje_calc
m_exp_cur = mes_atual_fech["exp"] if mes_atual_fech else vol_hoje
m_dif_cur = m_exp_cur - m_prod_cur
m_max_cur = max(m_prod_cur, m_exp_cur, 1)
m_cor_dif = "#00D672" if m_dif_cur >= 0 else "#FF9F1C"
m_sinal_dif = "+" if m_dif_cur > 0 else ("-" if m_dif_cur < 0 else "")

meta_turnos_mes = sum(t["meta"] for t in turnos_mes_atual)
real_turnos_mes = sum(t["real"] for t in turnos_mes_atual)
ader_turnos_mes = (real_turnos_mes / meta_turnos_mes * 100.0) if meta_turnos_mes > 0 else 0.0

pcp_bars_html = ""
for d_b in sorted(balanco_destinos, key=ordena_dest, reverse=True):
    if d_b["meta"] <= 0 and d_b["realizado"] <= 0:
        continue
    n_b = str(d_b["destino"]).upper()
    nm_b = "MI / LATAM" if ("MI" in n_b or "LATAM" in n_b) else (
        f"{n_b.split('-')[0].strip()} - {n_b.split('-')[1].strip()}" if len(n_b.split("-")) >= 2 else n_b
    )
    pct_b = max(0.0, float(d_b["atingimento"]))
    pct_bar = min(100.0, pct_b)
    cor_a = "#00D672" if pct_b >= 100 else ("#38bdf8" if pct_b > 0 else "#64748b")
    falta_tag = (
        '<span style="color:#00FF7F;font-weight:800;">OK</span>'
        if (d_b["saldo"] <= 0 and d_b["realizado"] > 0)
        else f'<span style="color:#FFD600;font-weight:700;">−{fmt(d_b["saldo"])}t</span>'
    )
    pcp_bars_html += (
        f'<div class="pcp-bar-item" title="{esc(d_b["destino"])}">'
        f'<div class="pcp-bar-top">'
        f'<span class="pcp-bar-nm">{esc(nm_b)}</span>'
        f'<span class="pcp-bar-vals"><b style="color:#fff;">{fmt(d_b["realizado"])}</b><span style="color:#64748b;">/</span><span style="color:#38bdf8;">{fmt(d_b["meta"])} t</span><span>•</span>{falta_tag}</span>'
        f'</div>'
        f'<div class="pcp-bar-row">'
        f'<div class="pcp-bar-rail"><div class="pcp-bar-fill" style="width:{pct_bar:.1f}%;background:{cor_a};box-shadow:0 0 6px {cor_a};"></div></div>'
        f'<span class="tnum" style="font-size:.6rem;font-weight:800;color:{cor_a};text-align:right;">{pct_b:.0f}%</span>'
        f'</div></div>'
    )
if not pcp_bars_html:
    pcp_bars_html = '<div style="margin:auto;color:#64748b;font-size:.72rem;text-align:center;">Sem destinos ativos no balanço ZLE.</div>'

pane_mes_inner = (
    f'<div style="display:flex;flex-direction:column;justify-content:space-between;flex:1;min-height:0;gap:7px;">'
    f'<div style="display:flex;flex-direction:column;gap:7px;">'
    f'<div class="mes-bar-row" style="padding:8px 10px;">'
    f'<div class="mes-bar-top" style="font-size:.72rem;"><span style="color:#00D672;">🏭 Produção ({lbl_mes_atual})</span><b class="tnum" style="color:#fff;font-size:.82rem;">{fmt(m_prod_cur)} t</b></div>'
    f'<div class="bar" style="--c:#00D672;height:7px;margin-top:3px;"><div style="width:{m_prod_cur/m_max_cur*100:.1f}%"></div></div>'
    f'</div>'
    f'<div class="mes-bar-row" style="padding:8px 10px;">'
    f'<div class="mes-bar-top" style="font-size:.72rem;"><span style="color:#38bdf8;">🚚 Expedição ({lbl_mes_atual})</span><b class="tnum" style="color:#fff;font-size:.82rem;">{fmt(m_exp_cur)} t</b></div>'
    f'<div class="bar" style="--c:#38bdf8;height:7px;margin-top:3px;"><div style="width:{m_exp_cur/m_max_cur*100:.1f}%"></div></div>'
    f'</div></div>'
    f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;">'
    f'<div class="pcp-foot-box" style="--c:{m_cor_dif};padding:6px 8px;"><span>Saldo Mês (Exp−Prod)</span><b>{m_sinal_dif}{fmt(abs(m_dif_cur))} t</b></div>'
    f'<div class="pcp-foot-box" style="--c:#00FF7F;padding:6px 8px;"><span>Aderência Turnos</span><b>{ader_turnos_mes:.1f}%</b></div>'
    f'</div>'
    f'<a href="#md-mes" style="display:flex;align-items:center;justify-content:center;gap:6px;padding:6px 10px;border-radius:8px;background:rgba(56,189,248,0.12);border:1px solid rgba(56,189,248,0.42);color:#7dd3fc;text-decoration:none;font-size:.68rem;font-weight:800;letter-spacing:.3px;">📈 Abrir Detalhamento por Turno ({lbl_mes_atual}) ↗</a>'
    f'</div>'
)

plano_hoje_card = (
    f'<div class="pn" style="border-color:rgba(0,214,114,0.28);">'
    f'<div class="pcp-wrap">'
    f'<input type="radio" name="plan_hoje_grp" id="sw_plan_1" checked>'
    f'<input type="radio" name="plan_hoje_grp" id="sw_plan_2">'
    f'<input type="radio" name="plan_hoje_grp" id="sw_plan_3">'
    f'<div class="pcp-hd">'
    f'<div class="pcp-hd-t"><span>⚖️</span>Plano vs Carr. Hoje</div>'
    f'<div style="display:flex;align-items:center;gap:5px;flex-shrink:0;">'
    f'<div class="pcp-sw"><label for="sw_plan_1">PCP</label><label for="sw_plan_2">PCE</label><label for="sw_plan_3">MÊS</label></div>'
    f'<a href="#md-exp" style="color:#64748b;text-decoration:none;font-size:.76rem;line-height:1;" title="Abrir Expedição">⤢</a>'
    f'</div></div>'
    f'<div class="pcp-pane pane-plan-1" style="gap:0;">'
    f'<div class="pcp-foot">'
    f'<div class="pcp-foot-box" style="--c:#38bdf8;"><span>Plano Total</span><b>{fmt(total_exp_meta)} t</b></div>'
    f'<div class="pcp-foot-box" style="--c:#00FF7F;"><span>Carregado</span><b>{fmt(total_exp_real)} t</b></div>'
    f'<div class="pcp-foot-box" style="--c:#FFD600;"><span>Pendente</span><b>{fmt(total_exp_falta)} t</b></div>'
    f'</div>'
    f'<div class="pcp-bars-wrap">{pcp_bars_html}</div>'
    f'</div>'
    f'<div class="pcp-pane pane-plan-2">'
    f'<div class="pce-dev-box">'
    f'<div style="font-size:1.55rem;line-height:1;">🚧</div>'
    f'<div class="pce-dev-badge">🚧 EM DESENVOLVIMENTO</div>'
    f'<div style="color:#cbd5e1;font-size:.7rem;font-weight:600;max-width:250px;line-height:1.4;">'
    f'Programação de Expedição (<b style="color:#38bdf8;">PCE</b>) em integração com o SERVIDOR.'
    f'</div></div></div>'
    f'<div class="pcp-pane pane-plan-3">{pane_mes_inner}</div>'
    f'</div></div>'
)

# ---------- FILEIRA 2, DIREITA (100% ALTURA): PERFIL DE FROTA MÊS (GRADE BAIXA + N/I VS SIDER) + #md-carretas-mes ----------
tot_base_frota_mes = max(tot_carr_mes, tot_sider_mes + tot_gran_mes + tot_ni_mes)
grade_baixa_final = int(round(tot_gran_mes + tot_ni_mes))
sider_final = max(0, tot_base_frota_mes - grade_baixa_final)
den_frota_final = max(grade_baixa_final + sider_final, 1)
pct_gb_final = (grade_baixa_final / den_frota_final) * 100.0
pct_sd_final = (sider_final / den_frota_final) * 100.0

n_dias_op_mes = max(1, len(carretas_por_dia))
n_turnos_op_mes = max(1, sum(1 for t in turnos_mes_atual if t["carretas"] > 0 or t["real"] > 0))
veic_por_dia = tot_base_frota_mes / n_dias_op_mes
veic_por_hora = tot_base_frota_mes / (n_turnos_op_mes * 8.0)

donut_frota_mes = svg_donut(
    [(pct_gb_final, "#00D672"), (pct_sd_final, "#FFD600")],
    f"{tot_base_frota_mes}", "carretas", size=122, stroke=15, top_color="#ffffff"
)
frota_mes_corpo = (
    f'<div style="display:flex;flex-direction:column;justify-content:space-between;flex:1;min-height:0;gap:6px;">'
    f'<div style="display:flex;align-items:center;justify-content:center;flex:1;min-height:0;filter:drop-shadow(0 4px 14px rgba(0,214,114,0.26));">{donut_frota_mes}</div>'
    f'<div class="frota-tot-box">'
    f'<div class="donut-leg-item" style="font-size:clamp(0.62rem,0.82vw,0.72rem);"><span><i class="dot" style="background:#00D672;width:7px;height:7px;"></i>Grade Baixa <small style="color:#64748b;">(+N/I)</small></span><b style="color:#00FF7F;">{grade_baixa_final} <small style="color:#94a3b8;font-weight:600;">({pct_gb_final:.0f}%)</small></b></div>'
    f'<div class="bar" style="--c:#00D672;height:5px;margin:0 0 3px 0;"><div style="width:{pct_gb_final:.1f}%"></div></div>'
    f'<div class="donut-leg-item" style="font-size:clamp(0.62rem,0.82vw,0.72rem);"><span><i class="dot" style="background:#FFD600;width:7px;height:7px;"></i>Sider</span><b style="color:#FFD600;">{sider_final} <small style="color:#94a3b8;font-weight:600;">({pct_sd_final:.0f}%)</small></b></div>'
    f'<div class="bar" style="--c:#FFD600;height:5px;margin:0;"><div style="width:{pct_sd_final:.1f}%"></div></div>'
    f'</div>'
    f'<div class="frota-foot-grid">'
    f'<div class="frota-foot-pill" style="--c:#00FF7F;"><span>📊 Média / Dia</span><b class="tnum" style="color:#00FF7F;font-size:clamp(0.84rem,1.25vh,0.98rem);">{fmt(veic_por_dia, 1)}</b></div>'
    f'<div class="frota-foot-pill" style="--c:#38bdf8;"><span>⏱️ Média / Hora</span><b class="tnum" style="color:#38bdf8;font-size:clamp(0.84rem,1.25vh,0.98rem);">{fmt(veic_por_hora, 1)}</b></div>'
    f'</div></div>'
)
frota_mes_tile = tile("md-carretas-mes", "Perfil de Frota (Mês)", "🚛", frota_mes_corpo, "rgba(0, 214, 114, 0.28)", extra_hd=f'<small style="margin-left:auto;color:#94a3b8;">{lbl_mes_atual}</small>')

linhas_carretas_dia = ""
barras_carretas_dia = ""
for d_c in reversed(carretas_por_dia):
    tot_d = max(d_c["total"], d_c["sider"] + d_c["graneleiro"] + d_c["ni"])
    gb_d = int(round(d_c["graneleiro"] + d_c["ni"]))
    sd_d = max(0, tot_d - gb_d)
    den_d = max(gb_d + sd_d, 1)
    pgb_d = (gb_d / den_d) * 100.0 if tot_d > 0 else 0.0
    psd_d = (sd_d / den_d) * 100.0 if tot_d > 0 else 0.0
    linhas_carretas_dia += (
        f'<tr>'
        f'<td class="mono"><b>{esc(d_c["data"])}</b></td>'
        f'<td style="color:#fff;font-weight:800;">{tot_d}</td>'
        f'<td style="color:#00D672;font-weight:700;">{gb_d} <small style="color:#94a3b8;">({pgb_d:.1f}%)</small></td>'
        f'<td style="color:#FFD600;font-weight:700;">{sd_d} <small style="color:#94a3b8;">({psd_d:.1f}%)</small></td>'
        f'<td style="color:#38bdf8;font-weight:700;">{fmt(d_c["real"])} t</td>'
        f'</tr>'
    )
    barras_carretas_dia += (
        f'<div class="ano-m-row" style="grid-template-columns:76px minmax(0,1fr) 74px;">'
        f'<div class="ano-m-lbl">{esc(d_c["data"][:5])}</div>'
        f'<div style="height:10px;border-radius:999px;background:#101b2e;overflow:hidden;display:flex;">'
        f'<div style="width:{pgb_d:.1f}%;background:#00D672;height:100%;" title="Grade Baixa: {pgb_d:.1f}%"></div>'
        f'<div style="width:{psd_d:.1f}%;background:#FFD600;height:100%;" title="Sider: {psd_d:.1f}%"></div>'
        f'</div>'
        f'<div class="ano-m-num" style="color:#e2e8f0;">{tot_d} carr.</div>'
        f'</div>'
    )
if not linhas_carretas_dia:
    linhas_carretas_dia = '<tr><td colspan="5" style="color:#64748b;text-align:center;">Sem registros de carretas em Consolidado_Turnos...</td></tr>'
    barras_carretas_dia = '<div class="dest-empty-bar"><span>Sem dados diários de carretas no mês atual.</span></div>'

carretas_mes_modal_html = (
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini"><div class="a">Total Carretas ({lbl_mes_atual})</div><div class="b">{fmt(tot_base_frota_mes)}</div><div style="font-size:.6rem;color:#94a3b8;">N/I ({tot_ni_mes}) somado em Grade Baixa</div></div>'
    f'<div class="mini" style="border-color:rgba(0,214,114,0.45);"><div class="a" style="color:#00D672;">Grade Baixa (+N/I)</div><div class="b" style="color:#00FF7F;">{pct_gb_final:.1f}% <small style="font-size:.66rem;color:#94a3b8;">({grade_baixa_final})</small></div></div>'
    f'<div class="mini" style="border-color:rgba(255,214,0,0.45);"><div class="a" style="color:#FFD600;">Sider</div><div class="b" style="color:#FFD600;">{pct_sd_final:.1f}% <small style="font-size:.66rem;color:#94a3b8;">({sider_final})</small></div></div>'
    f'<div class="mini" style="border-color:rgba(56,189,248,0.40);"><div class="a" style="color:#38bdf8;">Média Operacional</div><div class="b" style="color:#38bdf8;font-size:1rem;">{fmt(veic_por_dia,1)}/dia</div><div style="font-size:.6rem;color:#94a3b8;">{fmt(veic_por_hora,1)} veíc/hora</div></div>'
    f'</div>'
    f'<div class="ano-card" style="margin-bottom:10px;">'
    f'<div class="sec-lbl" style="border-color:#00D672;margin-top:0;"><span>📊 Proporção Diária (Grade Baixa vs Sider)</span>'
    f'<span class="ewm-leg"><span><i class="dot" style="background:#00D672;"></i>Grade Baixa</span><span><i class="dot" style="background:#FFD600;"></i>Sider</span></span></div>'
    f'<div class="ano-bar-list">{barras_carretas_dia}</div>'
    f'</div>'
    f'<div class="sec-lbl" style="border-color:#38bdf8;"><span>📅 Detalhamento Dia a Dia ({lbl_mes_atual})</span><span style="color:#94a3b8;font-size:.64rem;">{len(carretas_por_dia)} dias</span></div>'
    f'<div class="scroll" style="max-height:34vh;"><table class="tb"><tr><th>Data</th><th>Total Carretas</th><th>Grade Baixa (+N/I)</th><th>Sider</th><th>Expedido (t)</th></tr>{linhas_carretas_dia}</table></div>'
)

# Modal #md-mes (Detalhamento por Turno — Consolidado_Turnos)
por_letra = {lt: {"meta": 0, "real": 0, "carretas": 0, "qtd": 0} for lt in ["A", "B", "C", "D"]}
por_janela = {"00h - 08h": {"meta": 0, "real": 0, "qtd": 0}, "08h - 16h": {"meta": 0, "real": 0, "qtd": 0}, "16h - 00h": {"meta": 0, "real": 0, "qtd": 0}}
for t in turnos_mes_atual:
    if t["letra"] in por_letra:
        por_letra[t["letra"]]["meta"] += t["meta"]
        por_letra[t["letra"]]["real"] += t["real"]
        por_letra[t["letra"]]["carretas"] += t["carretas"]
        por_letra[t["letra"]]["qtd"] += 1
    jn = t["janela"]
    j_key = "00h - 08h" if "00" in jn[:4] else ("08h - 16h" if "08" in jn[:4] else "16h - 00h")
    por_janela[j_key]["meta"] += t["meta"]
    por_janela[j_key]["real"] += t["real"]
    por_janela[j_key]["qtd"] += 1

cards_letra_mes = ""
for lt in ["A", "B", "C", "D"]:
    d_l = por_letra[lt]
    ad_l = (d_l["real"] / d_l["meta"] * 100.0) if d_l["meta"] > 0 else 0.0
    c_l = "#00D672" if ad_l >= 95 else ("#FFD600" if ad_l >= 75 else ("#E74C3C" if d_l["meta"] > 0 else "#64748b"))
    cards_letra_mes += (
        f'<div class="mini" style="text-align:left;border-top:2px solid {c_l};">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;">'
        f'<span class="a" style="color:#fff;">TURNO {lt}</span>'
        f'<span class="tnum" style="color:{c_l};font-weight:800;font-size:.78rem;">{ad_l:.1f}%</span></div>'
        f'<div class="b tnum" style="font-size:1.08rem;">{fmt(d_l["real"])} <small style="font-size:.66rem;color:#94a3b8;">/ {fmt(d_l["meta"])} t</small></div>'
        f'<div class="bar" style="--c:{c_l};height:4px;margin:4px 0;"><div style="width:{min(100, ad_l):.0f}%"></div></div>'
        f'<div style="font-size:.61rem;color:#94a3b8;display:flex;justify-content:space-between;"><span>{d_l["qtd"]} turnos</span><span>🚛 {d_l["carretas"]} carr.</span></div>'
        f'</div>'
    )

cards_jan_mes = ""
for jn, dj in por_janela.items():
    ad_j = (dj["real"] / dj["meta"] * 100.0) if dj["meta"] > 0 else 0.0
    c_j = "#00D672" if ad_j >= 95 else ("#FFD600" if ad_j >= 75 else "#38bdf8")
    cards_jan_mes += (
        f'<div class="mini" style="text-align:left;border-left:3px solid {c_j};">'
        f'<div style="display:flex;justify-content:space-between;"><span class="a">{jn}</span><b class="tnum" style="color:{c_j};font-size:.75rem;">{ad_j:.1f}%</b></div>'
        f'<div class="b tnum" style="font-size:1rem;">{fmt(dj["real"])} <small style="font-size:.64rem;color:#94a3b8;">/ {fmt(dj["meta"])} t</small></div>'
        f'</div>'
    )

linhas_hist_turnos = "".join(
    f'<tr>'
    f'<td class="mono">{esc(t["data"])}</td>'
    f'<td><b style="color:#00FF7F;">Turno {esc(t["letra"])}</b></td>'
    f'<td class="mono" style="color:#94a3b8;font-size:.7rem;">{esc(t["janela"])}</td>'
    f'<td style="color:#38bdf8;">{fmt(t["meta"])} t</td>'
    f'<td style="color:#fff;font-weight:800;">{fmt(t["real"])} t</td>'
    f'<td style="color:{"#00D672" if t["aderencia"]>=95 else ("#FFD600" if t["aderencia"]>=75 else "#E74C3C")};font-weight:800;">{t["aderencia"]:.1f}%</td>'
    f'<td>{t["carretas"]}</td>'
    f'<td style="text-align:left;font-size:.68rem;color:#cbd5e1;max-width:210px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{esc(t["causa"])}</td>'
    f'</tr>'
    for t in reversed(turnos_mes_atual)
) or '<tr><td colspan="8" style="color:#64748b;text-align:center;">Aguardando registros em Consolidado_Turnos...</td></tr>'

mes_modal_html = (
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini"><div class="a">Meta Turnos ({lbl_mes_atual})</div><div class="b">{fmt(meta_turnos_mes)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(56,189,248,0.4);"><div class="a" style="color:#38bdf8;">Realizado Turnos</div><div class="b" style="color:#38bdf8;">{fmt(real_turnos_mes)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(0,214,114,0.4);"><div class="a" style="color:#00D672;">Aderência Média</div><div class="b" style="color:#00D672;">{ader_turnos_mes:.1f}%</div></div>'
    f'<div class="mini" style="border-color:{m_cor_dif};"><div class="a" style="color:{m_cor_dif};">Saldo Mês (Exp−Prod)</div><div class="b" style="color:{m_cor_dif};">{m_sinal_dif}{fmt(abs(m_dif_cur))} t</div></div>'
    f'</div>'
    f'<div class="sec-lbl" style="border-color:#00D672;margin-top:2px;"><span>👥 Desempenho por Letra de Turno (A / B / C / D)</span><a href="#md-ano" style="color:#38bdf8;font-size:.66rem;text-decoration:none;font-weight:800;">📈 Abrir Relatório Anual ↗</a></div>'
    f'<div class="cols" style="margin-bottom:9px;">{cards_letra_mes}</div>'
    f'<div class="sec-lbl" style="border-color:#38bdf8;"><span>🕒 Consolidado por Janela Operacional</span></div>'
    f'<div class="cols" style="margin-bottom:9px;">{cards_jan_mes}</div>'
    f'<div class="sec-lbl" style="border-color:#FFD600;"><span>📋 Registro de Turnos ({lbl_mes_atual})</span><span style="color:#94a3b8;font-size:.64rem;">{len(turnos_mes_atual)} turnos</span></div>'
    f'<div class="scroll" style="max-height:30vh;"><table class="tb"><tr><th>Data</th><th>Turno</th><th>Janela</th><th>Meta</th><th>Realizado</th><th>Ader.</th><th>Carr.</th><th style="text-align:left;">Causa Raiz / Status</th></tr>{linhas_hist_turnos}</table></div>'
)

# ---------- CARD E MODAL PREVENTIVA & INSPEÇÃO (#md-prev — MANUTENÇÃO) ----------
top_crit_prev = sorted(
    [e for e in lista_preventiva_inspecao if e["sev"] <= 3],
    key=lambda e: (e["sev"], 0 if e["ordem_tipo"] == 0 else 1, e["ordem_tipo"], e["foco_saldo"], e["tag"])
)[:4]

linhas_card_prev = (
    '<div class="spread-rows">' + "".join(
        f'<div class="prev-row"><span class="prev-tag">{esc(e["tag"])}</span>'
        f'<span class="prev-hm">{esc(e["horim"])} / {esc(e["foco_meta"])}</span>'
        f'<span class="prev-badge" style="color:{e["foco_cor"]};background:{e["foco_bg"]};">{esc(e["foco_tipo"])} {esc(e["foco_st"])}</span></div>'
        for e in top_crit_prev
    ) + '</div>'
) if top_crit_prev else '<div style="color:#64748b;font-size:.74rem;margin:auto 0;">Sem leituras de preventiva/inspeção.</div>'

prev_card_corpo = (
    f'<div class="prev-kpi-strip">'
    f'<div class="prev-kpi-box" style="--c:#E74C3C;"><span>Crít.</span><b class="prev-cnt">{qtd_prev_crit}</b></div>'
    f'<div class="prev-kpi-box" style="--c:#FFD600;"><span>Atenç.</span><b class="prev-cnt">{qtd_prev_atenc}</b></div>'
    f'<div class="prev-kpi-box" style="--c:#00D672;"><span>Em Dia</span><b class="prev-cnt">{qtd_prev_emdia}</b></div>'
    f'</div>{linhas_card_prev}'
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
            f'<tr style="{row_bg}"><td><b class="mono">{esc(e["tag"])}</b></td>'
            f'<td style="color:#94a3b8;font-size:.72rem;">{esc(e["tipo"])}</td>'
            f'<td class="mono" style="color:#38bdf8;">{esc(e["horim"])}</td>'
            f'<td class="mono" style="color:#cbd5e1;">{esc(meta_v)}</td>'
            f'<td style="color:{cor_v};font-weight:700;">{esc(alerta_v)}</td>'
            f'<td><span class="prev-badge" style="color:{cor_v};background:{bg_v};">{esc(st_v)}</span></td></tr>'
        )
    return f'<div class="scroll" style="max-height:50vh;"><table class="tb"><tr><th>TAG</th><th>Tipo</th><th>Horím. Atual</th><th>{h_meta}</th><th>Alerta</th><th>Status</th></tr>{linhas}</table></div>'


ord_prev_tab = sorted(lista_preventiva_inspecao, key=lambda e: (e["sev_prev"], 0 if e["ordem_tipo"] == 0 else 1, e["ordem_tipo"], e["saldo_prev_num"], e["tag"]))
ord_insp_tab = sorted(lista_preventiva_inspecao, key=lambda e: (e["sev_insp"], 0 if e["ordem_tipo"] == 0 else 1, e["ordem_tipo"], e["saldo_insp_num"], e["tag"]))
qtd_alertas_prev_tab = sum(1 for e in lista_preventiva_inspecao if e["sev_prev"] <= 2)
qtd_alertas_insp_tab = sum(1 for e in lista_preventiva_inspecao if e["sev_insp"] <= 2)

prev_modal_html = (
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini" style="border-color:rgba(231,76,60,0.45);"><div class="a" style="color:#E74C3C;">Vencidos / Críticos</div><div class="b" style="color:#E74C3C;">{qtd_prev_crit}</div></div>'
    f'<div class="mini" style="border-color:rgba(255,214,0,0.45);"><div class="a" style="color:#FFD600;">Próximos / Atenção</div><div class="b" style="color:#FFD600;">{qtd_prev_atenc}</div></div>'
    f'<div class="mini" style="border-color:rgba(0,214,114,0.45);"><div class="a" style="color:#00D672;">Em Dia</div><div class="b" style="color:#00D672;">{qtd_prev_emdia}</div></div>'
    f'<div class="mini"><div class="a">Monitorados</div><div class="b">{len(lista_preventiva_inspecao)}</div></div>'
    f'</div>'
    f'<div class="css-tabs"><input type="radio" name="tab_prev_grp" id="tab_prev_1" checked><input type="radio" name="tab_prev_grp" id="tab_prev_2">'
    f'<div class="tab-bar"><label class="tab-btn" for="tab_prev_1">🛠️ Preventiva ({qtd_alertas_prev_tab} alertas)</label>'
    f'<label class="tab-btn" for="tab_prev_2">📋 Inspeção ({qtd_alertas_insp_tab} alertas)</label></div>'
    f'<div class="tab-panes"><div class="tab-pane pane-1">{_tabela_manut_modal(ord_prev_tab, "prev")}</div>'
    f'<div class="tab-pane pane-2">{_tabela_manut_modal(ord_insp_tab, "insp")}</div></div></div>'
)

# ---------- CARD E MODAL CONSUMO DE GLP (#md-glp — MANUTENÇÃO / PADRÃO EXECUTIVO MOBILE) ----------
g_t00, g_t08, g_t16 = glp_atual["t00"], glp_atual["t08"], glp_atual["t16"]
g_tot_t = max(g_t00 + g_t08 + g_t16, 1.0)

glp_card_corpo = (
    f'<div class="big tnum">{fmt(glp_atual["kg"], 1)} <span>kg • {fmt(glp_atual["litros"], 0)} L</span></div>'
    f'<div style="font-size:.6rem;color:#94a3b8;font-weight:600;margin-bottom:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">🚜 {len(maqs_glp)} emp. • {tot_abast_glp} abast. ({esc(glp_atual["mes"])})</div>'
    f'<div class="spread-rows">'
    f'<div class="row"><span>🌙 00h-08h</span><b style="color:#38bdf8;">{fmt(g_t00, 1)} kg <small style="color:#94a3b8;font-weight:600;">({g_t00/g_tot_t*100:.0f}%)</small></b></div>'
    f'<div class="row"><span>☀️ 08h-16h</span><b style="color:#00D672;">{fmt(g_t08, 1)} kg <small style="color:#94a3b8;font-weight:600;">({g_t08/g_tot_t*100:.0f}%)</small></b></div>'
    f'<div class="row"><span>🌆 16h-00h</span><b style="color:#FF9F1C;">{fmt(g_t16, 1)} kg <small style="color:#94a3b8;font-weight:600;">({g_t16/g_tot_t*100:.0f}%)</small></b></div>'
    f'</div>'
)

# Modal #md-glp (2 colunas lado a lado: Esquerda Seletor Mês + Donut Turnos + Comparativo c/ Filtros | Direita Ranking Por Máquina)
meses_glp_show = meses_glp[:6] if meses_glp else [glp_atual]
idx_glp_default = next((i for i, m in enumerate(meses_glp_show) if m.get("is_atual")), len(meses_glp_show) - 1)

glp_m_radios, glp_m_labels, glp_m_panes = "", "", ""
for i_m, mg in enumerate(meses_glp_show):
    chk = " checked" if i_m == idx_glp_default else ""
    is_at = mg.get("is_atual", False)
    st_lbl = "● EM ANDAMENTO" if is_at else "🔒 CONSOLIDADO"
    st_cor = "#00FF7F" if is_at else "#FF9F1C"
    st_bg = "rgba(0,214,114,0.16)" if is_at else "rgba(255,159,28,0.15)"
    glp_m_radios += f'<input type="radio" name="glp_mes_sel" id="glp_m_{i_m}"{chk}>'
    glp_m_labels += (
        f'<label class="glp-sel-btn" for="glp_m_{i_m}">'
        f'<span class="mono">{esc(mg["mes"])}</span>'
        f'<span class="glp-sel-st" style="color:{st_cor};background:{st_bg};">{st_lbl}</span></label>'
    )
    mt_tot = max(mg["t00"] + mg["t08"] + mg["t16"], 1.0)
    p00, p08, p16 = mg["t00"] / mt_tot * 100.0, mg["t08"] / mt_tot * 100.0, mg["t16"] / mt_tot * 100.0
    donut_mg = svg_donut(
        [(p00, "#38bdf8"), (p08, "#00D672"), (p16, "#FF9F1C")],
        f'{fmt(mg["kg"], 0)}', "kg total", size=122, stroke=14, top_color="#ffffff"
    )
    glp_m_panes += (
        f'<div class="glp-mpane glp-mpane-{i_m}">'
        f'<div style="display:flex;align-items:center;gap:14px;background:#08101c;border:1px solid rgba(148,163,184,0.16);border-radius:10px;padding:10px 12px;">'
        f'{donut_mg}'
        f'<div style="flex:1;min-width:0;display:flex;flex-direction:column;gap:6px;">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid rgba(148,163,184,0.12);padding-bottom:4px;">'
        f'<span style="font-size:.7rem;font-weight:800;color:#e2e8f0;">{esc(mg["mes"])} • {fmt(mg["litros"], 1)} L</span>'
        f'<span class="glp-sel-st" style="color:{st_cor};background:{st_bg};">{st_lbl}</span></div>'
        f'<div class="donut-leg-item"><span><i class="dot" style="background:#38bdf8;"></i>00h às 08h</span><b style="color:#38bdf8;">{fmt(mg["t00"], 1)} kg <small style="color:#94a3b8;">({p00:.1f}%)</small></b></div>'
        f'<div class="donut-leg-item"><span><i class="dot" style="background:#00D672;"></i>08h às 16h</span><b style="color:#00FF7F;">{fmt(mg["t08"], 1)} kg <small style="color:#94a3b8;">({p08:.1f}%)</small></b></div>'
        f'<div class="donut-leg-item"><span><i class="dot" style="background:#FF9F1C;"></i>16h às 00h</span><b style="color:#FF9F1C;">{fmt(mg["t16"], 1)} kg <small style="color:#94a3b8;">({p16:.1f}%)</small></b></div>'
        f'</div></div></div>'
    )

def _glp_comp_bars(chave_campo: str, cor_bar: str):
    mx = max([m.get(chave_campo, 0.0) for m in meses_glp_show] + [1.0])
    out_b = ""
    for m in meses_glp_show:
        v = m.get(chave_campo, 0.0)
        pct_v = min(100.0, (v / mx) * 100.0)
        st_tag = '<span class="ano-now-tag">ATUAL</span>' if m.get("is_atual") else ""
        out_b += (
            f'<div class="ano-m-row{" is-now" if m.get("is_atual") else ""}" style="grid-template-columns:92px minmax(0,1fr);">'
            f'<div class="ano-m-lbl"><span>{esc(m["mes"])}</span>{st_tag}</div>'
            f'<div class="ano-m-track" style="grid-template-columns:minmax(0,1fr) 74px;">'
            f'<div class="ano-m-rail" style="height:8px;"><div class="ano-m-fill" style="width:{pct_v:.1f}%;background:{cor_bar};"></div></div>'
            f'<span class="ano-m-num" style="color:{cor_bar};">{fmt(v, 1)} kg</span>'
            f'</div></div>'
        )
    return out_b

tot_kg_maqs = max(sum(m["kg"] for m in maqs_glp), 1.0)
max_glp_maq = max([m["kg"] for m in maqs_glp] + [1.0])
cards_rank_glp = ""
for idx_q, m in enumerate(maqs_glp, 1):
    tag_full = m["tag"] if m["tag"].startswith("90-") else f'90-{m["tag"]}'
    pct_part = (m["kg"] / tot_kg_maqs) * 100.0
    pct_rel = min(100.0, (m["kg"] / max_glp_maq) * 100.0)
    cards_rank_glp += (
        f'<div class="glp-maq-card">'
        f'<div style="display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;">'
        f'<div style="display:flex;align-items:center;gap:6px;">'
        f'<span class="mono" style="color:#94a3b8;font-size:.66rem;font-weight:800;">#{idx_q}</span>'
        f'<b class="mono" style="color:#fff;font-size:.78rem;">{esc(tag_full)}</b>'
        f'<span class="glp-abast-badge">⛽ {m["abast"]} abast. no mês</span>'
        f'</div>'
        f'<div class="tnum" style="display:flex;align-items:baseline;gap:6px;">'
        f'<b style="color:#FF9F1C;font-size:.82rem;">{fmt(m["kg"], 1)} kg</b>'
        f'<span style="color:#38bdf8;font-size:.68rem;font-weight:700;">{fmt(m["litros"], 1)} L</span>'
        f'</div></div>'
        f'<div class="bar" style="--c:#FF9F1C;height:5px;margin:1px 0;"><div style="width:{pct_rel:.1f}%"></div></div>'
        f'<div style="display:flex;justify-content:space-between;align-items:center;font-size:.64rem;color:#94a3b8;font-family:JetBrains Mono,monospace;">'
        f'<span>Média: <b style="color:#00D672;">{fmt(m["media"], 1)} kg/ciclo</b></span>'
        f'<span>Participação: <b style="color:#FFD600;">{pct_part:.1f}%</b></span>'
        f'</div></div>'
    )
if not cards_rank_glp:
    cards_rank_glp = '<div class="dest-empty-bar"><span>Aguardando ranking de máquinas em Consolidado_GLP...</span></div>'

glp_modal_html = (
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini" style="border-color:rgba(255,159,28,0.45);"><div class="a" style="color:#FF9F1C;">Consumo Mês (KG)</div><div class="b" style="color:#FF9F1C;">{fmt(glp_atual["kg"], 1)} kg</div></div>'
    f'<div class="mini" style="border-color:rgba(56,189,248,0.45);"><div class="a" style="color:#38bdf8;">Consumo Mês (Litros)</div><div class="b" style="color:#38bdf8;">{fmt(glp_atual["litros"], 1)} L</div></div>'
    f'<div class="mini" style="border-color:rgba(255,214,0,0.45);"><div class="a" style="color:#FFD600;">Abastecimentos (Mês)</div><div class="b" style="color:#FFD600;">{tot_abast_glp}</div></div>'
    f'<div class="mini" style="border-color:rgba(0,214,114,0.45);"><div class="a" style="color:#00D672;">Média / Ciclo</div><div class="b" style="color:#00D672;">{fmt(media_geral_glp, 1)} kg</div></div>'
    f'</div>'
    f'<div class="glp-split">'
    f'<div class="ano-card">'
    f'<div class="sec-lbl" style="border-color:#FF9F1C;margin-top:0;"><span>📅 Seleção de Mês &amp; Quebra por Turno</span></div>'
    f'<div class="glp-scope">{glp_m_radios}<div class="glp-sel-bar">{glp_m_labels}</div><div class="glp-mpanes">{glp_m_panes}</div></div>'
    f'<div class="sec-lbl" style="border-color:#38bdf8;margin-top:10px;"><span>📊 Comparativo Mês a Mês</span></div>'
    f'<div class="glp-f-scope">'
    f'<input type="radio" name="glp_filt_grp" id="glp_f_0" checked>'
    f'<input type="radio" name="glp_filt_grp" id="glp_f_1">'
    f'<input type="radio" name="glp_filt_grp" id="glp_f_2">'
    f'<input type="radio" name="glp_filt_grp" id="glp_f_3">'
    f'<div class="glp-f-bar"><label for="glp_f_0">Total Mês</label><label for="glp_f_1">00h-08h</label><label for="glp_f_2">08h-16h</label><label for="glp_f_3">16h-00h</label></div>'
    f'<div class="glp-f-panes">'
    f'<div class="glp-f-pane glp-fp-0"><div class="ano-bar-list">{_glp_comp_bars("kg", "#FF9F1C")}</div></div>'
    f'<div class="glp-f-pane glp-fp-1"><div class="ano-bar-list">{_glp_comp_bars("t00", "#38bdf8")}</div></div>'
    f'<div class="glp-f-pane glp-fp-2"><div class="ano-bar-list">{_glp_comp_bars("t08", "#00D672")}</div></div>'
    f'<div class="glp-f-pane glp-fp-3"><div class="ano-bar-list">{_glp_comp_bars("t16", "#FFD600")}</div></div>'
    f'</div></div></div>'
    f'<div class="ano-card">'
    f'<div class="sec-lbl" style="border-color:#00D672;margin-top:0;"><span>🚜 Ranking por Máquina ({len(maqs_glp)})</span><span style="color:#94a3b8;font-size:.63rem;">{esc(glp_atual["mes"])}</span></div>'
    f'<div class="scroll" style="max-height:54vh;padding-right:3px;">{cards_rank_glp}</div>'
    f'</div></div>'
)

# ---------- MODAL PÁTIO DA FÁBRICA (REDESIGN LIMPO 2 COLUNAS + ABA COBERTURA VS PLANO) ----------
max_etapa_veic = max([dados_patio[chv]["veiculos"] for _, chv, _, _, _, _ in mapa_status_colunas] + [1])
patio_funil_html = ""
for tit, chv, _, _, cor, ico in mapa_status_colunas:
    d_et = dados_patio[chv]
    pct_et = min(100.0, (d_et["veiculos"] / max_etapa_veic) * 100.0) if d_et["veiculos"] > 0 else 0.0
    patio_funil_html += (
        f'<div class="pat-funnel-row" style="--c:{cor};">'
        f'<div class="pat-funnel-top">'
        f'<span style="color:#f1f5f9;font-weight:800;font-size:.76rem;">{ico} {tit}</span>'
        f'<span class="tnum" style="display:flex;align-items:baseline;gap:6px;">'
        f'<b style="color:{cor};font-size:1.05rem;">{d_et["veiculos"]}</b>'
        f'<small style="color:#94a3b8;font-size:.66rem;font-weight:700;">veíc. • {fmt(d_et["peso"])} t</small></span></div>'
        f'<div class="bar" style="--c:{cor};height:6px;margin:0;"><div style="width:{pct_et:.1f}%"></div></div>'
        f'</div>'
    )

# Resumo consolidado por destino no pátio (00+01+FC físico + PR programado)
dest_cons_patio = sorted(
    [v for v in patio_por_dest.values() if v["disp_ton"] > 0 or v["pr_ton"] > 0 or v["disp_veic"] > 0 or v["pr_veic"] > 0],
    key=lambda x: -(x["disp_ton"] + x["pr_ton"])
)
rows_dest_patio = ""
for dp in dest_cons_patio:
    tot_dp_t = dp["disp_ton"] + dp["pr_ton"]
    tot_dp_v = dp["disp_veic"] + dp["pr_veic"]
    rows_dest_patio += (
        f'<tr>'
        f'<td><b>{esc(dp["nome"])}</b></td>'
        f'<td style="color:#00FF7F;font-weight:800;">{dp["disp_veic"]}v <small style="color:#94a3b8;">({fmt(dp["disp_ton"])} t)</small></td>'
        f'<td style="color:#38a9ff;font-weight:700;">{dp["pr_veic"]}v <small style="color:#94a3b8;">({fmt(dp["pr_ton"])} t)</small></td>'
        f'<td style="color:#fff;font-weight:800;">{tot_dp_v}v • {fmt(tot_dp_t)} t</td>'
        f'</tr>'
    )
if not rows_dest_patio:
    rows_dest_patio = '<tr><td colspan="4" style="text-align:center;color:#64748b;padding:12px;">Sem destinos ativos no pátio.</td></tr>'

patio_etapas_html = (
    f'<div class="pat-split-2">'
    f'<div class="ano-card">'
    f'<div class="sec-lbl" style="border-color:#38a9ff;margin-top:0;"><span>🏗️ Funil Visual do Pátio (5 Etapas)</span></div>'
    f'{patio_funil_html}'
    f'</div>'
    f'<div class="ano-card">'
    f'<div class="sec-lbl" style="border-color:#00D672;margin-top:0;"><span>📍 Resumo Consolidado por Destino</span><span style="color:#94a3b8;font-size:.63rem;">{len(dest_cons_patio)} destinos</span></div>'
    f'<div class="scroll" style="max-height:48vh;"><table class="tb">'
    f'<tr><th>Destino</th><th>Físico (00+01+FC)</th><th>Prog. (PR)</th><th>Total</th></tr>'
    f'{rows_dest_patio}</table></div>'
    f'</div></div>'
)

# Aba 2: Cobertura de Carretas vs Plano (movida para #md-patio)
max_cob_v = max([max(c["plano"], c["disp"] + c["prog"]) for c in cobertura_destinos] + [100])
n_deficits = sum(1 for c in cobertura_destinos if c["plano"] > 0 and c["deficit"] > 0)
tot_disp_cob = sum(c["disp"] for c in cobertura_destinos)
tot_prog_cob = sum(c["prog"] for c in cobertura_destinos)
cob_rows_html = ""
for c in cobertura_destinos:
    p_disp = min(100.0, (c["disp"] / max_cob_v) * 100.0)
    p_prog = min(100.0 - p_disp, (c["prog"] / max_cob_v) * 100.0)
    p_meta = min(100.0, (c["plano"] / max_cob_v) * 100.0) if c["plano"] > 0 else 0.0
    if c["plano"] <= 0:
        st_b = '<span class="cob-badge" style="color:#94a3b8;">EXTRA</span>'
    elif c["deficit"] > 0:
        st_b = f'<span class="cob-badge" style="color:#E74C3C;background:rgba(231,76,60,0.16);">⚠️ DÉFICIT -{fmt(c["deficit"])} t</span>'
    else:
        st_b = '<span class="cob-badge" style="color:#00FF7F;background:rgba(0,214,114,0.14);">✅ COBERTO</span>'
    pin_h = f'<div class="cob-meta-pin" style="left:{p_meta:.1f}%;" title="Meta Plano Hoje: {fmt(c["plano"])} t"></div>' if p_meta > 0 else ""
    cob_rows_html += (
        f'<div class="cob-row">'
        f'<div class="cob-top"><span class="cob-nm">{esc(c["nome"])}</span>'
        f'<span class="cob-nums">'
        f'<span style="color:#00D672;">Disp: {fmt(c["disp"])} t ({c["disp_veic"]}v)</span>'
        f'<span>+</span>'
        f'<span style="color:#38a9ff;">Prog: {fmt(c["prog"])} t ({c["prog_veic"]}v)</span>'
        f'<span style="color:#FFD600;">/ 🎯 Meta: {fmt(c["plano"])} t</span>'
        f'{st_b}</span></div>'
        f'<div class="cob-bar-wrap"><div class="cob-bar-in">'
        f'<div class="cob-seg-g" style="width:{p_disp:.1f}%"></div>'
        f'<div class="cob-seg-b" style="width:{p_prog:.1f}%"></div>'
        f'</div>{pin_h}</div></div>'
    )
if not cob_rows_html:
    cob_rows_html = '<div class="dest-empty-bar"><span>Sem destinos ativos para cruzar Cobertura vs Plano.</span></div>'

patio_cobertura_html = (
    f'<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:8px;font-size:.66rem;color:#cbd5e1;font-weight:700;">'
    f'<div style="display:flex;gap:12px;flex-wrap:wrap;"><span><i class="dot" style="background:#00D672;width:7px;height:7px;"></i> Disp. Fábrica (00/01/FC)</span>'
    f'<span><i class="dot" style="background:#38a9ff;width:7px;height:7px;"></i> Prog. / Chegando (PR)</span>'
    f'<span><i class="dot" style="background:#FFD600;width:7px;height:7px;"></i> Meta Plano Hoje ({fmt(total_exp_meta)} t)</span></div>'
    f'<span style="color:{"#E74C3C" if n_deficits else "#00FF7F"};font-weight:800;">{n_deficits} destino(s) c/ déficit</span></div>'
    f'<div class="scroll" style="max-height:50vh;padding-right:3px;">{cob_rows_html}</div>'
)

txt_pat = f"Base {hora_att_patio.split(' ')[1][:5]}" if hora_att_patio and " " in hora_att_patio else ""
patio_resumo = (
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini" style="border-color:rgba(0,214,114,0.40);"><div class="a" style="color:#00D672;">🚛 Veículos Físicos na Fábrica</div><div class="b tnum">{total_veiculos_fisicos} <small style="font-size:.68rem;color:#94a3b8;">veíc.</small></div></div>'
    f'<div class="mini" style="border-color:rgba(56,189,248,0.40);"><div class="a" style="color:#38bdf8;">⚖️ Carga Disponível (00+01+FC)</div><div class="b tnum" style="color:#38bdf8;">{fmt(vol_patio_disponivel)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(255,159,28,0.40);"><div class="a" style="color:#FF9F1C;">🚙 Programados / Chegando (PR)</div><div class="b tnum" style="color:#FF9F1C;">{dados_patio["PR"]["veiculos"]} <small style="font-size:.68rem;color:#94a3b8;">veíc. • {fmt(dados_patio["PR"]["peso"])} t</small></div></div>'
    f'</div>'
)
patio_html = (
    f'<div class="css-tabs"><input type="radio" name="tab_pat_grp" id="tab_pat_1" checked><input type="radio" name="tab_pat_grp" id="tab_pat_2">'
    f'<div class="tab-bar"><label class="tab-btn" for="tab_pat_1">🏗️ Visão por Etapa do Pátio</label>'
    f'<label class="tab-btn" for="tab_pat_2">🚛 Cobertura vs Plano Hoje ({len(cobertura_destinos)})</label></div>'
    f'<div class="tab-panes"><div class="tab-pane pane-1">{patio_etapas_html}</div>'
    f'<div class="tab-pane pane-2">{patio_cobertura_html}</div></div></div>'
)


# ---------- MODAL PRODUÇÃO DE CELULOSE (+ ABA PLANO DE PRODUÇÃO OCR) ----------
def info_conformidade_lab(cor_hex):
    if cor_hex == "#00D672": return "CONFORME", "rgba(0, 214, 114, 0.16)", "#00FF7F", 100
    if cor_hex == "#FFD600": return "ATENÇÃO", "rgba(255, 214, 0, 0.16)", "#FFD600", 65
    if cor_hex == "#E74C3C": return "DESVIO", "rgba(231, 76, 60, 0.18)", "#ff8080", 35
    return "S/ LEITURA", "rgba(148, 163, 184, 0.14)", "#94a3b8", 0


def lab_card_html(rotulo, valor_fmt, cor_k, faixa_txt):
    st_lbl, st_bg, st_fg, pct_b = info_conformidade_lab(cor_k)
    return (
        f'<div class="lab-box" style="border-top:2px solid {cor_k};"><div class="lab-top"><span class="lab-nm">{rotulo}</span>'
        f'<span class="lab-st" style="background:{st_bg};color:{st_fg};">{st_lbl}</span></div>'
        f'<div class="lab-val" style="color:{cor_k};">{valor_fmt}</div>'
        f'<div class="bar" style="--c:{cor_k};height:3px;margin-top:2px;"><div style="width:{pct_b}%"></div></div>'
        f'<div class="lab-ref">{faixa_txt}</div></div>'
    )


def pill_linha_modal(letra_id: str, ton_val: float):
    info_l = status_linhas[letra_id]
    ton_show = ton_val if ton_val > 0 else info_l["ton"]
    return f'<span class="maq-line-pill" style="border-color:{info_l["cor"]};"><span class="dot" style="background:{info_l["cor"]};width:7px;height:7px;"></span><b>Linha {letra_id}</b><span style="color:{info_l["cor"]};font-weight:800;font-size:.63rem;">{info_l["status"]}</span><b class="tnum" style="color:#38bdf8;">{fmt(ton_show)} t</b></span>'


prod_resumo = f'<div class="prod-top-bar"><div class="prod-stat"><span class="ps-l">🏭 Produção Total</span><span class="ps-v">{fmt(prod_hoje_calc)} t <small style="font-size:.72rem;color:#38bdf8;font-weight:700;">({pct_prod:.0f}%)</small></span></div><div class="prod-stat"><span class="ps-l">🎯 Prev. Fechamento</span><span class="ps-v" style="color:#FFD600;">{fmt(prev_prod)} t</span></div></div>'

prod_atual_html = ""
for maq in ["MS1", "MS2"]:
    q = dados_maquinas.get(maq, {})
    l1_id, l2_id = ("A", "B") if maq == "MS1" else ("C", "D")
    if not q:
        prod_atual_html += f'<div class="maq-card"><div class="maq-hd"><b style="color:#fff;">⚙️ {maq}</b><div class="maq-lines">{pill_linha_modal(l1_id, 0)}{pill_linha_modal(l2_id, 0)}</div></div><div style="color:#94a3b8;font-size:.76rem;">Aguardando leituras laboratoriais da {maq}...</div></div>'
        continue
    t = q["qualidade_tipo"]
    cor_m = "#E74C3C" if t in ["OS", "BQ"] else ("#FFD600" if t == "SQ" else "#00D672")
    iv = viradas_info.get(maq, {})
    prod_atual_html += (
        f'<div class="maq-card" style="border-left:4px solid {cor_m};"><div class="maq-hd">'
        f'<div style="display:flex;align-items:center;gap:8px;"><b style="color:#fff;font-size:.96rem;">⚙️ {maq}</b>'
        f'<span style="background:rgba(255,159,28,0.14);border:1px solid rgba(255,159,28,0.4);color:#FF9F1C;font-weight:800;font-size:.72rem;padding:2px 8px;border-radius:6px;">📦 MAT: {esc(q["material"])}</span>'
        f'{pill(t, cor_m)}<span class="maq-line-pill" style="border-color:rgba(0,214,114,0.35);">Total: <b class="tnum" style="color:#00D672;">{fmt(q["producao"])} t</b></span></div>'
        f'<div class="maq-lines">{pill_linha_modal(l1_id, q["l1"])}{pill_linha_modal(l2_id, q["l2"])}</div></div>'
        f'<div class="lab-grid">'
        + lab_card_html("ALVURA", f'{fmt(q["alvura"], 2)}%', classificar_kpi(q["alvura"], "alvura"), "Faixa ideal: ≥ 88,70%")
        + lab_card_html("SUJIDADE", fmt(q["sujidade"], 2), classificar_kpi(q["sujidade"], "sujidade"), "Faixa ideal: ≤ 2,00")
        + lab_card_html("VISCOSIDADE", fmt(q["viscosidade"]), classificar_kpi(q["viscosidade"], "viscosidade"), "Faixa ideal: ≥ 680")
        + lab_card_html("pH", fmt(q["ph"], 1), classificar_kpi(q["ph"], "ph"), "Faixa ideal: 6,0 – 8,0")
        + f'</div><div class="maq-ft"><span>🔄 Próx. Mat: <b style="color:#f1f5f9;">{esc(iv.get("prox_mat", "--"))}</b></span>'
        f'<span>⏱️ Prev. Virada: <b style="color:#cbd5e1;">{esc(iv.get("prev_virada", "--"))}</b></span></div></div>'
    )


def _render_prog_maq(lista_p, cor_m):
    if not lista_p:
        return '<div class="dest-empty-bar"><span>Sem programação carregada para esta máquina.</span></div>'
    out_p = ""
    for it in lista_p:
        em_curso = False
        try:
            d_i = datetime.strptime(f'{it["dt_ini"]} {it["hr_ini"]}', "%d/%m/%Y %H:%M")
            d_f = datetime.strptime(f'{it["dt_fim"]} {it["hr_fim"]}', "%d/%m/%Y %H:%M")
            em_curso = (d_i <= agora_br <= d_f)
        except Exception:
            pass
        badge_live = '<span class="badge-live">● EM CURSO</span>' if em_curso else ""
        cor_card = "#00D672" if em_curso else cor_m
        out_p += (
            f'<div class="prog-card{" is-live" if em_curso else ""}" style="--c:{cor_card};">'
            f'<div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">'
            f'<div style="display:flex;align-items:center;gap:6px;">'
            f'<span style="background:rgba(255,159,28,0.16);border:1px solid rgba(255,159,28,0.45);color:#FF9F1C;font-weight:800;font-size:.7rem;padding:1px 7px;border-radius:5px;">MAT {esc(it["material"])}</span>'
            f'{badge_live}</div>'
            f'<span class="tnum" style="font-size:.74rem;font-weight:800;color:#fff;">Meta: {fmt(it["meta"])} t <small style="color:#38bdf8;font-weight:700;">• Saldo: {fmt(it["saldo"])} t</small></span>'
            f'</div>'
            f'<div style="display:flex;align-items:center;justify-content:space-between;gap:6px;font-size:.66rem;color:#94a3b8;font-family:JetBrains Mono,monospace;">'
            f'<span>▶ Início: <b style="color:#e2e8f0;">{esc(it["dt_ini"][:5])} {esc(it["hr_ini"])}</b></span>'
            f'<span>⏹ Fim: <b style="color:#e2e8f0;">{esc(it["dt_fim"][:5])} {esc(it["hr_fim"])}</b></span>'
            f'</div></div>'
        )
    return out_p


orient_banner_prod = (
    f'<div class="pv-banner" style="border-left-color:#FFD600;border-color:rgba(255,214,0,0.34);">'
    f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:3px;gap:8px;flex-wrap:wrap;">'
    f'<b style="color:#FFD600;text-transform:uppercase;font-size:.66rem;">📌 Orientação da Programação (PCP)</b>'
    f'<span style="color:#94a3b8;font-size:.62rem;">E-mail: {esc(prog_prod_email or "--")} • Atualizado: {esc(prog_prod_att or "--")}</span></div>'
    f'<div>{esc(prog_prod_orient)}</div></div>'
) if prog_prod_orient else ""

prod_plano_html = (
    f'{orient_banner_prod}'
    f'<div class="prog-split">'
    f'<div class="ano-card"><div class="sec-lbl" style="border-color:#38bdf8;margin-top:0;"><span>⚙️ Máquina MS1 — Sequência Cronológica</span><span style="color:#94a3b8;font-size:.63rem;">{len(prog_prod_ms1)} lotes</span></div>'
    f'<div class="scroll" style="max-height:46vh;padding-right:3px;">{_render_prog_maq(prog_prod_ms1, "#38bdf8")}</div></div>'
    f'<div class="ano-card"><div class="sec-lbl" style="border-color:#00D672;margin-top:0;"><span>⚙️ Máquina MS2 — Sequência Cronológica</span><span style="color:#94a3b8;font-size:.63rem;">{len(prog_prod_ms2)} lotes</span></div>'
    f'<div class="scroll" style="max-height:46vh;padding-right:3px;">{_render_prog_maq(prog_prod_ms2, "#00D672")}</div></div>'
    f'</div>'
)

prod_html = (
    f'<div class="css-tabs"><input type="radio" name="tab_prod_grp" id="tab_prod_1" checked><input type="radio" name="tab_prod_grp" id="tab_prod_2">'
    f'<div class="tab-bar"><label class="tab-btn" for="tab_prod_1">🏭 Qualidade &amp; Produção Atual</label>'
    f'<label class="tab-btn" for="tab_prod_2">🗓️ Plano de Produção (Próximos Dias) ({len(prog_prod_ms1)+len(prog_prod_ms2)})</label></div>'
    f'<div class="tab-panes"><div class="tab-pane pane-1">{prod_atual_html}</div>'
    f'<div class="tab-pane pane-2">{prod_plano_html}</div></div></div>'
)


# ---------- MODAL EXPEDIÇÃO REALIZADA (+ PLANO OFICIAL ZLE + ABA PLANO VIGENTE DIA A DIA) ----------
def cards_turno(tns, ativo=False):
    if not tns:
        return '<div class="dest-empty-bar"><span>Sem leituras de turno disponíveis.</span></div>'
    n_op = max(1, sum(1 for x in tns if x["s"] != "EM FOLGA"))
    soma_tns = sum(x["v"] for x in tns)
    base_turno = ((total_exp_meta / n_op) if total_exp_meta > 0 else ((prev_carr / n_op) if prev_carr > 0 else max(soma_tns, 1.0))) if ativo else max(soma_tns, vol_ontem, 1.0)
    h = ""
    for i, t in enumerate(tns):
        atv = ativo and ((agora_br.hour < 8 and i == 0) or (8 <= agora_br.hour < 16 and i == 1) or (agora_br.hour >= 16 and i == 2))
        if t["s"] == "EM FOLGA":
            pct_t, cor_bar, cor_val, rot_pct = 0.0, "#334155", "#E74C3C", "Escala em folga"
        else:
            pct_t = min(100.0, max(0.0, (t["v"] / base_turno) * 100.0)) if base_turno > 0 else 0.0
            cor_bar = "#00D672" if atv else ("#38bdf8" if t["v"] > 0 else "#334155")
            cor_val = "#00FF7F" if atv else ("#ffffff" if t["v"] > 0 else "#64748b")
            rot_pct = f"{pct_t:.0f}% da meta turno" if ativo else f"{pct_t:.0f}% do total D-1"
        badge = '<span class="badge-live">● EM ANDAMENTO</span>' if atv else f'<span class="shift-hr">{t["h"]}</span>'
        sub_hr = f'<span class="shift-hr">{t["h"]}</span>' if atv else '<span></span>'
        h += f'<div class="shift-card{" is-live" if atv else ""}"><div class="shift-top"><span class="shift-nm">{t["letra"]}</span>{badge}</div><div class="shift-val" style="color:{cor_val};">{t["s"]}</div><div class="bar" style="--c:{cor_bar};height:4px;margin-top:2px;"><div style="width:{pct_t:.0f}%"></div></div><div class="shift-foot"><span>{rot_pct}</span>{sub_hr}</div></div>'
    return f'<div class="shift-grid">{h}</div>'


if balanco_destinos:
    rows_dest = ""
    for d in sorted(balanco_destinos, key=ordena_dest, reverse=True):
        n = str(d["destino"]).upper()
        nome = "MI / LATAM" if ("MI" in n or "LATAM" in n) else (f"{n.split('-')[0].strip()} - {n.split('-')[1].strip()}" if len(n.split('-')) >= 2 else n)
        sd = ("0", "#00D672") if d["saldo"] <= 0 and d["realizado"] > 0 else (fmt(d["saldo"]), "#FFD600")
        ca = "#00D672" if d["atingimento"] >= 100 else ("#38bdf8" if d["atingimento"] > 0 else "#64748b")
        st_txt = d.get("status") or ("CONCLUÍDO" if d["atingimento"] >= 100 else ("EXTRA PLANO" if d["meta"] == 0 else f'FALTA {fmt(d["saldo"])} t'))
        st_cor = "#00FF7F" if "CONCLU" in norm_txt(st_txt) else ("#94a3b8" if "EXTRA" in norm_txt(st_txt) else "#FFD600")
        rows_dest += (
            f'<tr><td><b>{esc(nome)}</b></td><td style="color:#38bdf8;">{fmt(d["meta"])} t</td>'
            f'<td style="color:#00D672;font-weight:700;">{fmt(d["realizado"])} t</td><td style="color:{sd[1]};">{sd[0]} t</td>'
            f'<td style="min-width:95px;"><div style="display:flex;align-items:center;gap:6px;justify-content:center;">'
            f'<div class="bar" style="--c:{ca};width:44px;height:4px;margin:0;"><div style="width:{min(100,max(0,d["atingimento"])):.0f}%"></div></div>'
            f'<span style="color:{ca};font-weight:700;">{d["atingimento"]:.1f}%</span></div></td>'
            f'<td><span class="prev-badge" style="color:{st_cor};background:rgba(148,163,184,0.10);">{esc(st_txt)}</span></td></tr>'
        )
    rows_dest += (
        f'<tr class="pv-tot-tr"><td>TOTAL EXPEDIÇÃO</td><td style="color:#38bdf8;">{fmt(total_exp_meta)} t</td>'
        f'<td style="color:#00FF7F;">{fmt(total_exp_real)} t</td><td style="color:#FFD600;">{fmt(total_exp_falta)} t</td>'
        f'<td style="color:#00FF7F;">{pct_plano_hoje_real:.1f}%</td><td>EM ANDAMENTO</td></tr>'
    )
    tab_plano_zle_html = f'<div class="scroll" style="max-height:46vh;"><table class="tb"><tr><th>Destino</th><th>Meta Dia</th><th>Expedido ZLE</th><th>Saldo</th><th>Ating.</th><th>Status</th></tr>{rows_dest}</table></div>'
else:
    tab_plano_zle_html = '<div class="dest-empty-bar"><span>📋 Nenhum destino ativo no balanço ZLE no momento.</span></div>'

# Aba 3: Plano Vigente (Dia a Dia — Plano_Expedicao_Vigente)
if plano_vig_datas and plano_vig_itens:
    ths_pv = "<th>Destino</th>" + "".join(
        f'<th class="{"pv-hoje-th" if dt_c == hoje_str_br else ""}">{esc(dt_c[:5])}{"<br><small>HOJE</small>" if dt_c == hoje_str_br else ""}</th>'
        for dt_c in plano_vig_datas
    )
    trs_pv = ""
    for item_pv in plano_vig_itens:
        cls_tr = ' class="pv-tot-tr"' if item_pv["is_total"] else ""
        tds_v = ""
        for idx_d, val_d in enumerate(item_pv["valores"]):
            is_h = (idx_d < len(plano_vig_datas) and plano_vig_datas[idx_d] == hoje_str_br)
            cls_td = ' class="pv-hoje-td"' if is_h else ""
            txt_v = f"{fmt(val_d)}" if val_d > 0 else '<span style="color:#475569;">–</span>'
            tds_v += f"<td{cls_td}>{txt_v}</td>"
        trs_pv += f'<tr{cls_tr}><td><b>{esc(item_pv["destino"])}</b></td>{tds_v}</tr>'
    assunto_pv = plano_vig_meta.get("ASSUNTO_EMAIL_ORIGEM", "").replace("**", "").strip()
    prior_pv = plano_vig_meta.get("ORIENTACOES_PRIORIDADES", "")
    consid_pv = plano_vig_meta.get("CONSIDERACAO_PRODUCAO", "")
    dt_email_pv = plano_vig_meta.get("DATA_HORA_EMAIL_ORIGEM", "")
    top_pv_banner = (
        f'<div class="pv-banner">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:3px;">'
        f'<b style="color:#38bdf8;">📧 {esc(assunto_pv or "Plano de Expedição Vigente")}</b>'
        f'<span style="color:#94a3b8;font-size:.63rem;">Origem: {esc(dt_email_pv or "--")}</span></div>'
        + (f'<div style="color:#FFD600;font-weight:700;font-size:.69rem;">🎯 {esc(prior_pv)}</div>' if prior_pv else "")
        + '</div>'
    )
    foot_pv_banner = (
        f'<div class="pv-banner" style="margin-top:8px;margin-bottom:0;border-left-color:#00D672;border-color:rgba(0,214,114,0.32);">'
        f'<b style="color:#00FF7F;">🏭 Consideração Produção × Expedição:</b> {esc(consid_pv)}</div>'
    ) if consid_pv else ""
    aba_exp_vigente = (
        f'{top_pv_banner}'
        f'<div class="scroll" style="max-height:42vh;"><table class="tb"><tr>{ths_pv}</tr>{trs_pv}</table></div>'
        f'{foot_pv_banner}'
    )
else:
    aba_exp_vigente = '<div class="dest-empty-bar"><span>📅 Aba Plano_Expedicao_Vigente sem registros carregados.</span></div>'

aba_exp_turnos = (
    f'<div class="exp-strip"><div class="exp-strip-top">'
    f'<span>Plano Oficial Hoje (ZLE): <b class="tnum" style="color:#00FF7F;">{fmt(total_exp_real if total_exp_real > 0 else vol_hoje)} t</b> de <b class="tnum" style="color:#38bdf8;">{fmt(total_exp_meta)} t</b> <b style="color:#00D672;">({pct_plano_hoje_real:.1f}%)</b> • Saldo: <b class="tnum" style="color:#FFD600;">{fmt(total_exp_falta)} t</b></span>'
    f'<span>Prev. 24h: <b class="tnum" style="color:#94a3b8;">{fmt(prev_carr)} t</b> • D-1: <b class="tnum" style="color:#38bdf8;">{fmt(vol_ontem)} t</b></span></div>'
    f'<div class="bar" style="--c:#00D672;height:6px;margin:0;"><div style="width:{pct_plano_hoje:.0f}%"></div></div></div>'
    f'<div class="sec-lbl" style="border-color:#00D672;margin-top:4px;"><span>Turnos Hoje</span><span style="color:#00FF7F;font-size:.64rem;">Turno em Operação: {turno_op_letra}</span></div>'
    f'{cards_turno(tns_hoje, True)}'
    f'<div class="sec-lbl" style="border-color:#38bdf8;"><span>Turnos Ontem (D-1)</span><span class="tnum" style="color:#94a3b8;font-size:.65rem;">Total: {fmt(vol_ontem)} t</span></div>'
    f'{cards_turno(tns_ontem, False)}'
)
aba_exp_plano = (
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini"><div class="a">Plano Oficial Dia</div><div class="b" style="color:#38bdf8;">{fmt(total_exp_meta)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(0,214,114,0.45);"><div class="a" style="color:#00D672;">Expedido Hoje (ZLE)</div><div class="b" style="color:#00FF7F;">{fmt(total_exp_real)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(255,159,28,0.45);"><div class="a" style="color:#FF9F1C;">Saldo a Expedir</div><div class="b" style="color:#FFD600;">{fmt(total_exp_falta)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(0,214,114,0.35);"><div class="a">Atingimento</div><div class="b" style="color:#00FF7F;">{pct_plano_hoje_real:.1f}%</div></div></div>'
    f'{tab_plano_zle_html}'
)
exp_html = (
    f'<div class="css-tabs"><input type="radio" name="tab_exp_grp" id="tab_exp_1" checked><input type="radio" name="tab_exp_grp" id="tab_exp_2"><input type="radio" name="tab_exp_grp" id="tab_exp_3">'
    f'<div class="tab-bar tab-bar-3"><label class="tab-btn" for="tab_exp_1">📊 Visão Geral &amp; Turnos</label>'
    f'<label class="tab-btn" for="tab_exp_2">📋 Plano vs Expedido ({len(balanco_destinos)})</label>'
    f'<label class="tab-btn" for="tab_exp_3">📅 Plano Vigente (Dia a Dia)</label></div>'
    f'<div class="tab-panes"><div class="tab-pane pane-1">{aba_exp_turnos}</div><div class="tab-pane pane-2">{aba_exp_plano}</div><div class="tab-pane pane-3">{aba_exp_vigente}</div></div></div>'
)


# ---------- MODAL ANÁLISE DE PEDIDOS ZLE087 ----------
def tab_pedidos(lst):
    if not lst:
        return '<div style="color:#64748b;text-align:center;padding:14px;font-size:.78rem;">Nenhum pedido ativo neste fluxo.</div>'
    h = '<table class="tb"><tr><th>Destino / Ordem</th><th>Material</th><th>Saldo</th><th>Meta</th><th>Atend.</th><th>Próximo</th></tr>'
    for i in lst:
        m = i["material"].upper()
        cm = "#FF2E2E" if "OS" in m else ("#FF8C00" if "BQ" in m else ("#FFD600" if "SQ" in m else "#00FF7F"))
        pct = min(100.0, max(0.0, (i["qtd_ini"] - i["saldo"]) / i["qtd_ini"] * 100.0)) if i["qtd_ini"] > 0 else 0
        fim = ' <span class="pill" style="background:rgba(255,46,46,.22);color:#ff8080;font-size:.58rem;padding:1px 6px;">FIM</span>' if i["is_fim"] else ""
        h += f'<tr style="{"background:rgba(255,46,46,.07);" if i["is_fim"] else ""}"><td><b>{esc(i["destino"])}</b>{fim}<br><small style="color:#64748b;font-size:.66rem;">{esc(i["pedido"])}</small></td><td style="color:{cm};font-weight:800;">{esc(i["material"])}</td><td style="color:{"#FF2E2E" if i["is_fim"] else "#38bdf8"};font-weight:800;">{fmt(i["saldo"])}</td><td>{fmt(i["qtd_ini"])}</td><td style="color:#00FF7F;font-weight:700;">{pct:.0f}%</td><td style="font-size:.68rem;color:#94a3b8;">{esc(i["prox"])}</td></tr>'
    return h + '</table>'


txt_ped = f"Base {hora_att_ped.split(' ')[1][:5]}" if hora_att_ped and " " in hora_att_ped else (f"Base {hora_att_ped[:5]}" if hora_att_ped and hora_att_ped != "--:--" else "")
ped_html = (
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini"><div class="a">Total Pendente</div><div class="b">{fmt(tot_saldo_geral)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(0,132,255,0.45);"><div class="a" style="color:#38bdf8;">🚛 Transf. ({len(pedidos_transf)})</div><div class="b">{fmt(tot_saldo_transf)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(0,214,114,0.45);"><div class="a" style="color:#00D672;">🏢 MI/LATAM ({len(pedidos_mi)})</div><div class="b">{fmt(tot_saldo_mi)} t</div></div></div>'
    f'<div class="css-tabs"><input type="radio" name="tab_ped_grp" id="tab_ped_1" checked><input type="radio" name="tab_ped_grp" id="tab_ped_2">'
    f'<div class="tab-bar"><label class="tab-btn" for="tab_ped_1">🚛 Transferência ({len(pedidos_transf)})</label><label class="tab-btn" for="tab_ped_2">🏢 MI / LATAM ({len(pedidos_mi)})</label></div>'
    f'<div class="tab-panes"><div class="tab-pane pane-1"><div class="scroll" style="max-height:46vh;">{tab_pedidos(pedidos_transf)}</div></div>'
    f'<div class="tab-pane pane-2"><div class="scroll" style="max-height:46vh;">{tab_pedidos(pedidos_mi)}</div></div></div></div>'
)


# ---------- MODAL ESTOQUE FÍSICO + PLANTA BAIXA DO ARMAZÉM (EWM) ----------
def _estilo_status_ewm(status_raw: str):
    st_u = norm_txt(status_raw)
    if "OCUP" in st_u: return "OCUPADA", "#FF2E2E", "rgba(255, 46, 46, 0.16)"
    if "CARREG" in st_u: return "CARREGANDO", "#FFD600", "rgba(255, 214, 0, 0.16)"
    if "ARMAZ" in st_u: return "ARMAZENANDO", "#38bdf8", "rgba(56, 189, 248, 0.16)"
    if "RECEB" in st_u: return "RECEBIMENTO", "#38bdf8", "rgba(56, 189, 248, 0.14)"
    return "DISPONÍVEL", "#00FF7F", "rgba(0, 255, 127, 0.07)"


def _render_baia_ewm(chave: str, rotulo_padrao: str, grid_style: str = "", extra_sub: str = ""):
    reg = ewm_posicoes.get(norm_txt(chave)) or ewm_posicoes.get(norm_txt(rotulo_padrao.split("/")[0].strip())) or {}
    nome_show = reg.get("nome") or rotulo_padrao
    st_lbl, cor_b, bg_b = _estilo_status_ewm(reg.get("status", "DISPONÍVEL"))
    mat_show, ton_show = reg.get("material", "--"), int(reg.get("ton", 0) or 0)
    if ton_show > 0:
        mat_txt = esc(mat_show) if mat_show not in ["", "--"] else (esc(extra_sub) if extra_sub else "CARGA")
        load_html = f'<div class="ewm-bay-load"><span class="ewm-bay-mat">{mat_txt}</span><span class="ewm-bay-ton tnum">{fmt(ton_show)} t</span></div>'
    elif extra_sub:
        load_html = f'<div class="ewm-bay-load"><span style="color:#64748b;font-size:.58rem;">{esc(extra_sub)}</span><span></span></div>'
    else:
        load_html = ""
    st_attr = f'{grid_style};--bc:{cor_b};--bg:{bg_b};' if grid_style else f'--bc:{cor_b};--bg:{bg_b};'
    return f'<div class="ewm-bay" style="{st_attr}"><div class="ewm-bay-top"><span class="ewm-bay-code">{esc(nome_show)}</span><span class="ewm-bay-st">{esc(st_lbl)}</span></div>{load_html}</div>'


planta_armazem_html = (
    '<div class="ewm-blueprint"><div class="ewm-grid">'
    '<div class="ewm-side-tag ewm-portao">🚪 PORTÃO</div>'
    '<div class="ewm-side-tag ewm-linprod">⚙️ LINHA DE PRODUÇÃO</div>'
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
    + '<div class="ewm-c34-wrap">' + _render_baia_ewm("C03", "C03") + _render_baia_ewm("C04", "C04") + '</div>'
    + _render_baia_ewm("D01", "D01", "grid-column:4;grid-row:6")
    + _render_baia_ewm("D02", "D02", "grid-column:4;grid-row:7")
    + _render_baia_ewm("D03", "D03", "grid-column:4;grid-row:8")
    + _render_baia_ewm("D04", "D04 / AVA", "grid-column:4;grid-row:9")
    + '</div><div class="ewm-footer">'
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

leg_ewm_html = '<span class="ewm-leg"><span><i class="dot" style="background:#FF2E2E;width:7px;height:7px;"></i>Ocupada</span><span><i class="dot" style="background:#FFD600;width:7px;height:7px;"></i>Carregando</span><span><i class="dot" style="background:#38bdf8;width:7px;height:7px;"></i>Armazenando</span><span><i class="dot" style="background:#00FF7F;width:7px;height:7px;"></i>Disponível</span></span>'

est_html = (
    f'<div class="exp-strip" style="border-color:rgba(0,255,127,0.25);margin-bottom:8px;">'
    f'<div class="exp-strip-top"><span>Ocupação do Armazém: <b class="tnum" style="color:#fff;">{fmt(estoque_total)} t</b> de <b class="tnum" style="color:#fff;">{fmt(CAPACIDADE_MAX_ARMAZEM)} t</b></span><b class="tnum" style="color:#00FF7F;">{pct_ocup:.1f}%</b></div>'
    f'<div class="bar" style="--c:#00FF7F;height:6px;margin:0;"><div style="width:{pct_ocup:.1f}%"></div></div></div>'
    f'<div class="cols" style="margin-bottom:8px;">'
    f'<div class="mini" style="border-color:rgba(0,255,127,0.4);"><div class="a" style="color:#00FF7F;">On-Grade (EQ)</div><div class="b">{fmt(tot_on)} t <small style="font-size:.66rem;color:#94a3b8;">({pct_on:.0f}%)</small></div></div>'
    f'<div class="mini" style="border-color:rgba(255,140,0,0.4);"><div class="a" style="color:#FF8C00;">Off-Grade</div><div class="b">{fmt(tot_off)} t <small style="font-size:.66rem;color:#94a3b8;">({pct_off:.0f}%)</small></div></div>'
    f'<div class="mini" style="border-color:rgba(56,189,248,0.4);"><div class="a" style="color:#38bdf8;">GR-ZONE (Receb.)</div><div class="b" style="color:#38bdf8;">{fmt(gr_zone_ton)} t</div></div>'
    f'<div class="mini" style="border-color:rgba(255,214,0,0.4);"><div class="a" style="color:#FFD600;">Áreas de Ajuste</div><div class="b" style="color:#FFD600;">{fmt(ajuste_total_ton)} t</div><div style="font-size:.58rem;color:#94a3b8;margin-top:1px;" class="tnum">AJ1: {fmt(ajus1_ton)}t • AJ2: {fmt(ajus2_ton)}t</div></div></div>'
    f'<div style="display:flex;height:5px;border-radius:999px;overflow:hidden;background:#132036;margin-bottom:10px;"><div style="width:{pct_on:.1f}%;background:#00FF7F;"></div><div style="width:{pct_off:.1f}%;background:linear-gradient(90deg,#FFD600,#FF8C00,#FF2E2E);"></div></div>'
    f'<div class="est-split"><div class="est-panel"><div class="sec-lbl" style="border-color:#00FF7F;margin-top:0;"><span>📦 Materiais Segregados ({len(itens_estoque)})</span><span class="tnum" style="color:#94a3b8;font-size:.64rem;">{fmt(estoque_total)} t</span></div>'
    f'<div class="scroll" style="max-height:54vh;"><table class="tb"><tr><th>Material</th><th>Classe</th><th style="text-align:right;">Volume</th></tr>{linhas_est}</table></div></div>'
    f'<div class="est-panel"><div class="sec-lbl" style="border-color:#38bdf8;margin-top:0;flex-wrap:wrap;gap:6px;"><span>🗺️ Mapa Esquemático (EWM)</span>{leg_ewm_html}</div>{planta_armazem_html}</div></div>'
)

# ---------- MODAL DISPONIBILIDADE DE EQUIPAMENTOS (#md-frota — MENU LATERAL 210px + FILTROS CLICÁVEIS) ----------
grupos_equip = {}
for eq in frota:
    grupos_equip.setdefault(eq["cls_id"], []).append(eq)

abas_equip_ativas = [(cid, ic, nm, grupos_equip[cid]) for cid, ic, nm in CLASSES_EQUIP_ORDEM if grupos_equip.get(cid)]
if grupos_equip.get("outros"):
    abas_equip_ativas.append(("outros", "⚙️", "Outros", grupos_equip["outros"]))


def _render_cards_equip(lista_eq, titulo_sec="", cor_sec="#00D672"):
    if not lista_eq:
        return '<div class="dest-empty-bar"><span>Nenhum equipamento neste filtro no momento.</span></div>'
    cards = '<div class="eq-badge-grid">' + "".join(
        f'<div class="eq-badge{" is-off" if e["off"] else ""}">'
        f'<div class="eq-tag"><span>{"🔴" if e["off"] else "🟢"} {esc(e["tag"])}</span>'
        f'<span style="color:{"#ff8080" if e["off"] else "#00FF7F"};font-size:.58rem;">{"INDISP." if e["off"] else "ONLINE"}</span></div>'
        f'<div class="eq-meta"><span style="color:{"#FCA5A5" if e["off"] else "#cbd5e1"};">{esc(e["st_label"])}</span><span class="eq-hm">{esc(e["horim"])}</span></div>'
        f'</div>'
        for e in lista_eq
    ) + '</div>'
    return (f'<div class="sec-lbl" style="border-color:{cor_sec};margin-top:2px;"><span>{titulo_sec} ({len(lista_eq)})</span></div>' if titulo_sec else "") + cards


radios_eq = '<input type="radio" name="tab_eq_grp" id="tab_eq_all_ok"><input type="radio" name="tab_eq_grp" id="tab_eq_all_off">'
side_eq_labels, panes_eq = "", ""
for idx_e, (cls_id, ico_c, nome_c, lista_c) in enumerate(abas_equip_ativas):
    chk = " checked" if idx_e == 0 else ""
    radios_eq += f'<input type="radio" name="tab_eq_grp" id="tab_eq_{idx_e}"{chk}>'
    side_eq_labels += f'<label for="tab_eq_{idx_e}"><span>{ico_c} {esc(nome_c)}</span><span class="eq-cnt">{len(lista_c)}</span></label>'
    indisp_c = [x for x in lista_c if x["off"]]
    disp_c = [x for x in lista_c if not x["off"]]
    bloco_c = ""
    if indisp_c:
        bloco_c += _render_cards_equip(indisp_c, "🔴 Indisponíveis / Manutenção", "#E74C3C")
    bloco_c += _render_cards_equip(disp_c, "🟢 Disponíveis / Em Operação", "#00D672")
    panes_eq += f'<div class="eq-pane eq-pane-{idx_e}">{bloco_c}</div>'

panes_eq += f'<div class="eq-pane eq-pane-ok">{_render_cards_equip(equip_disponiveis, "🟢 Todos os Equipamentos Disponíveis", "#00D672")}</div>'
panes_eq += f'<div class="eq-pane eq-pane-off">{_render_cards_equip(equip_indisponiveis, "🔴 Todos os Equipamentos Indisponíveis / Manutenção", "#E74C3C")}</div>'

txt_prev = f"Base {hora_base_equip.split(' ')[1][:5]}" if hora_base_equip and " " in hora_base_equip else ""
fr_html = (
    f'<div class="eq-scope">{radios_eq}'
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini" style="border-color:rgba(255,159,28,0.45);"><div class="a" style="color:#FF9F1C;">Disponib. Empilhadeiras</div><div class="b" style="color:#FF9F1C;">{disp_frota:.0f}%</div><div style="font-size:.58rem;color:#94a3b8;">{total_emp_on}/{total_emp} emp. ativas</div></div>'
    f'<label for="tab_eq_all_ok" class="mini mini-click" style="border-color:rgba(0,214,114,0.45);"><div class="a" style="color:#00D672;">🟢 Disponíveis (Filtrar)</div><div class="b" style="color:#00D672;">{total_online}</div><div style="font-size:.58rem;color:#94a3b8;">Clique p/ listar todos</div></label>'
    f'<label for="tab_eq_all_off" class="mini mini-click" style="border-color:rgba(231,76,60,0.48);"><div class="a" style="color:#E74C3C;">🔴 Indisponíveis (Filtrar)</div><div class="b" style="color:#E74C3C;">{total_offline}</div><div style="font-size:.58rem;color:#94a3b8;">Clique p/ listar todos</div></label>'
    f'<div class="mini" style="border-color:rgba(255,214,0,0.4);"><div class="a" style="color:#FFD600;">Prev. Críticas</div><div class="b" style="color:#FFD600;">{qtd_criticos}</div><div style="font-size:.58rem;color:#94a3b8;">Preventiva / 125h</div></div>'
    f'</div>'
    f'<div class="eq-layout">'
    f'<div class="eq-side">{side_eq_labels or "<div style=color:#64748b;font-size:.72rem;padding:8px;>Sem classes</div>"}</div>'
    f'<div class="eq-panes scroll" style="max-height:55vh;">{panes_eq}</div>'
    f'</div></div>'
)


# ---------- MODAL PESSOAL + BAFÔMETRO (#md-baf — APROVADOS POR FUNÇÃO) ----------
def lista_baf(lst, cor, agrupar_funcao=False):
    if not lst:
        return '<div style="color:#64748b;font-size:.72rem;padding:6px 2px;">Nenhum colaborador.</div>'
    if not agrupar_funcao:
        return "".join(
            f'<div class="row" style="font-size:.74rem;padding:5px 0;"><span><b style="color:#f8fafc;">{esc(i["nome"])}</b><br><small style="color:#64748b;font-size:.64rem;">{esc(i["funcao"])}</small></span>'
            f'<span style="color:{cor};font-weight:800;font-size:.7rem;">{esc(i["res"] if i["res"] not in ["", "--", "NAN", "NONE"] else (i["status"] or "--"))}</span></div>'
            for i in sorted(lst, key=lambda x: x["nome"])
        )
    ordem_func = [
        ("Líder", ["LIDER"]),
        ("Assistente", ["ASSIST"]),
        ("Operador", ["OPERAD"]),
        ("Auxiliar", ["AUXIL"]),
        ("Mecânico", ["MECAN", "MANUT"]),
    ]
    grupos = {nm: [] for nm, _ in ordem_func}
    grupos["Outros"] = []
    for i in sorted(lst, key=lambda x: x["nome"]):
        fu = norm_txt(i["funcao"])
        dest_g = "Outros"
        for nm, kws in ordem_func:
            if any(k in fu for k in kws):
                dest_g = nm
                break
        grupos[dest_g].append(i)
    out_h = ""
    for grp_nm in [nm for nm, _ in ordem_func] + ["Outros"]:
        itens_g = grupos[grp_nm]
        if not itens_g:
            continue
        out_h += f'<div class="baf-grp-hd">{grp_nm} ({len(itens_g)})</div>'
        out_h += "".join(
            f'<div class="row" style="font-size:.73rem;padding:4px 0;"><span><b style="color:#f8fafc;">{esc(i["nome"])}</b><br><small style="color:#64748b;font-size:.62rem;">{esc(i["funcao"])}</small></span>'
            f'<span style="color:{cor};font-weight:800;font-size:.68rem;">{esc(i["res"] if i["res"] not in ["", "--", "NAN", "NONE"] else (i["status"] or "--"))}</span></div>'
            for i in itens_g
        )
    return out_h


txt_baf = f"Atualizado {hora_base_baf}" if hora_base_baf else ""
qtd_escalados = total_baf
qtd_faltas = len(lst_pend)
qtd_presentes = max(0, qtd_escalados - qtd_faltas)

# Organograma Hierárquico do Turno Presente (lst_ok)
org_lideres, org_assist, org_oper, org_mecan, org_aux = [], [], [], [], []
for p_ok in sorted(lst_ok, key=lambda x: x["nome"]):
    fu = norm_txt(p_ok["funcao"])
    if any(k in fu for k in ("LIDER", "SUPERVIS", "COORD", "ENCARREG")):
        org_lideres.append(p_ok)
    elif any(k in fu for k in ("MECAN", "ELETROMEC", "MANUT", "ELETRIC")):
        org_mecan.append(p_ok)
    elif any(k in fu for k in ("ASSIST", "ASS.", "FATURAM", "ANALIST", "TECNIC")):
        org_assist.append(p_ok)
    elif any(k in fu for k in ("OPERAD", "EMPILH", "OP.")):
        org_oper.append(p_ok)
    else:
        org_aux.append(p_ok)

def _org_person_rows(lst_p, cor_p):
    if not lst_p:
        return '<div style="color:#64748b;font-size:.66rem;text-align:center;padding:6px 0;">Sem alocados</div>'
    return "".join(
        f'<div class="org-person-pill">'
        f'<div style="min-width:0;"><b style="color:#f8fafc;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{esc(i["nome"])}</b>'
        f'<small style="color:#94a3b8;font-size:.58rem;">{esc(i["funcao"])}</small></div>'
        f'<span style="color:{cor_p};font-weight:800;font-size:.62rem;flex-shrink:0;">✓ OK</span></div>'
        for i in lst_p
    )

org_lvl1_html = (
    "".join(
        f'<div class="org-leader-card">'
        f'<div style="font-size:.56rem;color:#FFD600;font-weight:800;letter-spacing:.7px;text-transform:uppercase;">★ Comando do Turno</div>'
        f'<div style="color:#fff;font-size:.82rem;font-weight:800;margin-top:2px;">{esc(i["nome"])}</div>'
        f'<div style="color:#94a3b8;font-size:.63rem;margin-top:1px;">{esc(i["funcao"])}</div>'
        f'</div>'
        for i in org_lideres
    )
    if org_lideres
    else '<div class="org-leader-card" style="border-color:rgba(148,163,184,0.35);"><div style="font-size:.56rem;color:#94a3b8;font-weight:800;">COMANDO DO TURNO</div><div style="color:#cbd5e1;font-size:.76rem;font-weight:700;margin-top:2px;">Liderança não listada no turno</div></div>'
)

alertas_org_html = ""
if lst_pend:
    alertas_org_html += "".join(
        f'<div style="display:flex;align-items:center;justify-content:space-between;gap:6px;padding:3.5px 7px;border-radius:6px;background:rgba(231,76,60,0.14);border:1px solid rgba(231,76,60,0.45);margin-bottom:4px;font-size:.68rem;">'
        f'<span style="color:#fecaca;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">🚨 {esc(i["nome"])} <small style="color:#fca5a5;">({esc(i["funcao"])})</small></span>'
        f'<span style="color:#E74C3C;font-weight:800;font-size:.6rem;flex-shrink:0;">PENDENTE</span></div>'
        for i in lst_pend
    )
if lst_troca:
    alertas_org_html += "".join(
        f'<div style="display:flex;align-items:center;justify-content:space-between;gap:6px;padding:3.5px 7px;border-radius:6px;background:rgba(56,189,248,0.12);border:1px solid rgba(56,189,248,0.40);margin-bottom:4px;font-size:.68rem;">'
        f'<span style="color:#bae6fd;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">🔄 {esc(i["nome"])} <small style="color:#7dd3fc;">({esc(i["funcao"])})</small></span>'
        f'<span style="color:#38bdf8;font-weight:800;font-size:.6rem;flex-shrink:0;">TROCA</span></div>'
        for i in lst_troca
    )
if not alertas_org_html:
    alertas_org_html = '<div style="color:#00FF7F;font-size:.74rem;font-weight:700;padding:6px 0;">✅ Nenhuma falta, pendência ou troca registrada neste turno.</div>'

baf_html = (
    f'<div class="org-head">'
    f'<div style="background:#060b14;border:1px solid {cor_baf};border-left:4px solid {cor_baf};border-radius:10px;padding:10px 13px;display:flex;flex-direction:column;justify-content:center;gap:6px;">'
    f'<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">'
    f'<span style="color:#fff;font-size:.86rem;font-weight:800;">Turno {letra_v} • {turno_op_janela}</span>'
    f'{pill(f"{conf_baf:.0f}% CONFORMIDADE", cor_baf)}</div>'
    f'<div style="display:flex;align-items:center;gap:14px;font-size:.74rem;color:#cbd5e1;">'
    f'<span>👥 Efetivo Presente: <b class="tnum" style="color:#00FF7F;">{qtd_presentes} / {qtd_escalados}</b></span>'
    f'<span>✅ Aprovados: <b class="tnum" style="color:#00D672;">{len(lst_ok)}</b></span>'
    f'<span>🔄 Trocas: <b class="tnum" style="color:#38bdf8;">{len(lst_troca)}</b></span>'
    f'</div></div>'
    f'<div style="background:#060b14;border:1px solid {"rgba(231,76,60,0.45)" if lst_pend else "rgba(0,214,114,0.35)"};border-top:3px solid {"#E74C3C" if lst_pend else "#00D672"};border-radius:10px;padding:8px 11px;">'
    f'<div style="font-size:.66rem;font-weight:800;color:{"#E74C3C" if lst_pend else "#00D672"};text-transform:uppercase;letter-spacing:.4px;margin-bottom:5px;">🚨 Faltas / Pendentes &amp; Trocas no Turno ({len(lst_pend)} pend. • {len(lst_troca)} trocas)</div>'
    f'<div class="scroll" style="max-height:110px;">{alertas_org_html}</div>'
    f'</div></div>'
    f'<div class="org-tree">'
    f'<div class="org-lvl-lbl">Nível 1 • Comando do Turno ({len(org_lideres)})</div>'
    f'<div class="org-lvl1-row">{org_lvl1_html}</div>'
    f'<div class="org-stem"></div>'
    f'<div class="org-branch-bar"></div>'
    f'<div style="height:10px;"></div>'
    f'<div class="org-lvl2-grid">'
    f'<div class="org-cell" style="--c:#38bdf8;"><div class="org-cell-hd"><span>📋 Assistentes</span><span>{len(org_assist)}</span></div><div class="scroll" style="max-height:170px;">{_org_person_rows(org_assist, "#38bdf8")}</div></div>'
    f'<div class="org-cell" style="--c:#00D672;"><div class="org-cell-hd"><span>🚜 Operadores Empilhadeira</span><span>{len(org_oper)}</span></div><div class="scroll" style="max-height:170px;">{_org_person_rows(org_oper, "#00FF7F")}</div></div>'
    f'<div class="org-cell" style="--c:#FF9F1C;"><div class="org-cell-hd"><span>🔧 Mecânicos</span><span>{len(org_mecan)}</span></div><div class="scroll" style="max-height:170px;">{_org_person_rows(org_mecan, "#FF9F1C")}</div></div>'
    f'</div>'
    f'<div class="org-stem"></div>'
    f'<div class="org-lvl3-box">'
    f'<div class="org-cell-hd" style="--c:#00D672;margin-bottom:0;"><span>📦 Nível 3 • Base Operacional — Auxiliares de Expedição</span><span>{len(org_aux)} aprovados</span></div>'
    f'<div class="org-aux-grid">{_org_person_rows(org_aux, "#00D672")}</div>'
    f'</div></div>'
)

# ---------- MODAL COMPARATIVO ANUAL (#md-ano — 2 COLUNAS PURAS: 2.4fr GRÁFICO FULL-HEIGHT + 1.1fr CARDS LATERAIS) ----------
txt_ano = f"Base {data_ref_ano}" if data_ref_ano else ""
if meses_fechamento:
    max_mes_vol = max([max(m["prod"], m["exp"]) for m in meses_fechamento] + [1.0])
    barras_mes_html = ""
    for m in meses_fechamento:
        lbl_m = f'{MESES_PT[m["mm"] - 1]}/{str(m["yy"])[-2:]}'
        is_now = (m["mm"] == hoje_date.month and m["yy"] == hoje_date.year)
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
    grafico_mes_ano_html = f'<div class="ano-bar-list-tall">{barras_mes_html}</div>'
else:
    grafico_mes_ano_html = '<div class="dest-empty-bar"><span>Aguardando leitura da aba Fechamento_Mes...</span></div>'

leg_ano_html = '<span class="ewm-leg"><span><i class="dot" style="background:#00D672;width:7px;height:7px;"></i>Produção</span><span><i class="dot" style="background:#38bdf8;width:7px;height:7px;"></i>Expedição</span></span>'
sinal_saldo_ano = "+" if exp_supera else "-"
sub_saldo_ano = "Expedição Superando" if exp_supera else "Produção Superando"
est_excedente_ano = forcar_par(max(0.0, estoque_total - meta_est_ano))
cor_exc_ano = "#FF9F1C" if est_excedente_ano > 0 else "#00D672"

ano_html = (
    f'<div class="ano-split-meta">'
    f'<div class="ano-card" style="justify-content:space-between;">'
    f'<div class="sec-lbl" style="border-color:#00D672;margin-top:0;margin-bottom:8px;"><span>📊 Comparativo Mês a Mês ({hoje_date.year})</span>{leg_ano_html}</div>'
    f'{grafico_mes_ano_html}</div>'
    f'<div style="display:flex;flex-direction:column;justify-content:space-between;gap:8px;min-width:0;">'
    f'<div class="ano-kpi-2x2">'
    f'<div class="ano-kpi" style="--c:#38bdf8;"><div class="ak-l" style="color:#38bdf8;">🚚 Expedição Anual</div><div class="ak-v tnum">{fmt(ca_at)} t</div><div class="ak-s">Proj: {fmt(pcf)} t</div></div>'
    f'<div class="ano-kpi" style="--c:#00D672;"><div class="ak-l" style="color:#00D672;">🏭 Produção Anual</div><div class="ak-v tnum">{fmt(pa_at)} t</div><div class="ak-s">Proj: {fmt(ppf)} t</div></div>'
    f'<div class="ano-kpi" style="--c:#a78bfa;"><div class="ak-l" style="color:#a78bfa;">📦 Estoque Meta (31/12)</div><div class="ak-v tnum" style="color:#a78bfa;">{fmt(meta_est_ano)} t</div><div class="ak-s">Atual: {fmt(estoque_total)} t</div></div>'
    f'<div class="ano-kpi" style="--c:#FFD600;"><div class="ak-l" style="color:#FFD600;">📅 Dias Faltantes</div><div class="ak-v tnum" style="color:#FFD600;">{d_res} dias</div><div class="ak-s">Até 31/12/{hoje_date.year}</div></div>'
    f'</div>'
    f'<div class="ano-kpi" style="--c:{cv};padding:9px 11px;">'
    f'<div class="ak-l" style="color:{cv};">⚖️ Saldo / Variação Acumulada</div>'
    f'<div style="display:flex;align-items:baseline;justify-content:space-between;gap:6px;margin-top:2px;">'
    f'<div class="ak-v tnum" style="color:{cv};font-size:1.25rem;">{sinal_saldo_ano}{fmt(df_pc)} t</div>'
    f'<span style="font-size:.66rem;font-weight:700;color:{cv};">{sub_saldo_ano}</span></div></div>'
    f'<div class="meta-hero">'
    f'<div class="mh-lbl">🎯 Meta Diária Necessária (Ter–Sáb)</div>'
    f'<div class="mh-val tnum">{fmt(meta_ter_sab)} <span style="font-size:.95rem;color:#FFD600;">t/dia</span></div>'
    f'<div class="mh-sub">Ritmo operacional em <b class="tnum" style="color:#fff;">{n_ter_sab} dias</b> úteis</div>'
    f'</div>'
    f'<div class="mini" style="border-color:{cor_exc_ano};background:#060b14;padding:10px 12px;text-align:center;">'
    f'<div class="a" style="color:{cor_exc_ano};">📉 Estoque Excedente a Reduzir</div>'
    f'<div class="b tnum" style="color:{cor_exc_ano};font-size:1.4rem;margin:3px 0;">{fmt(est_excedente_ano)} <small style="font-size:.78rem;color:#94a3b8;">t</small></div>'
    f'<div style="font-size:.63rem;color:#94a3b8;">Atual <b class="tnum" style="color:#e2e8f0;">{fmt(estoque_total)} t</b> → Meta <b class="tnum" style="color:#a78bfa;">{fmt(meta_est_ano)} t</b></div>'
    f'</div></div></div>'
)

# ==============================================================================
# 🖥️ MONTAGEM DO LAYOUT PRINCIPAL (SIDEBAR + TOPBAR + 15 CARDS + MODAIS)
# ==============================================================================
menu_oper = [
    ("sec-topo", "🏠", "Início", True),
    ("md-prod", "🏭", "Produção Hoje", False),
    ("md-est", "📦", "Estoque Físico", False),
    ("md-exp", "🚚", "Expedição Hoje", False),
    ("md-ped", "📑", "Pedidos ZLE087", False),
    ("md-patio", "🏗️", "Pátio Atual", False),
    ("md-ano", "🎯", "Meta Anual", False),
    ("md-mes", "📈", "Plano Mês / Turnos", False),
    ("md-carretas-mes", "🚛", "Perfil de Frota", False),
    ("md-baf", "🩺", "Faltas & Bafômetro", False),
    ("md-pessoas", "👥", "Pessoas (CC 35135)", False),
]
menu_manut = [
    ("md-frota", "🚜", "Disponib. Equipamentos"),
    ("md-prev", "🔧", "Preventiva & Inspeção"),
    ("md-glp", "⛽", "Consumo de GLP"),
]
links_c = (
    "".join(f'<a href="#{i}" class="{"on" if on else ""}"><span class="nav-ico">{ic}</span><span>{nm}</span></a>' for i, ic, nm, on in menu_oper)
    + '<div class="sb-sep">MANUTENÇÃO</div>'
    + "".join(f'<a href="#{i}" class="nav-manut"><span class="nav-ico">{ic}</span><span>{nm}</span></a>' for i, ic, nm in menu_manut)
)

sidebar_c = f"""
<aside class="sb">
  <div class="sb-logo">
    <div class="sb-eldorado"><img src="{LOGO_ELDORADO_URL}" alt="Eldorado Brasil"></div>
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

@st.cache_data(ttl=1800)
def obter_clima_web_tl():
    try:
        url_w = (
            "https://api.open-meteo.com/v1/forecast?"
            "latitude=-20.7849&longitude=-51.7007"
            "&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,is_day"
            "&hourly=temperature_2m,precipitation_probability,weather_code,is_day"
            "&daily=weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset"
            "&timezone=America%2FCampo_Grande&forecast_days=5"
        )
        r = requests.get(url_w, timeout=4).json()
        cur = r.get("current", {})
        temp_v = int(round(float(cur.get("temperature_2m", 0))))
        umid_v = int(round(float(cur.get("relative_humidity_2m", 0))))
        vento_v = int(round(float(cur.get("wind_speed_10m", 0))))
        cod_v = int(cur.get("weather_code", 0))
        ico_v = "☀️" if cod_v == 0 else ("🌧️" if cod_v in [51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99] else "☁️")
        desc_v = "Chuva / Pancadas" if ico_v == "🌧️" else ("Céu Limpo" if ico_v == "☀️" else "Nublado")
        return {"temp": f"{temp_v}°C", "ico": ico_v, "desc": desc_v, "umid": f"{umid_v}%", "vento": f"{vento_v} km/h"}
    except Exception:
        return {"temp": "--°C", "ico": "☁️", "desc": "Indisponível", "umid": "--%", "vento": "-- km/h"}


clima_web_tl = obter_clima_web_tl()
clima_modal_html = (
    f'<div class="cols" style="margin-bottom:10px;">'
    f'<div class="mini"><div class="a">Três Lagoas - MS</div><div class="b" style="color:#00D672;">{esc(clima_web_tl["ico"])} {esc(clima_web_tl["temp"])}</div><div style="font-size:.66rem;color:#cbd5e1;">{esc(clima_web_tl["desc"])}</div></div>'
    f'<div class="mini"><div class="a">Umidade</div><div class="b" style="color:#38bdf8;">{esc(clima_web_tl["umid"])}</div></div>'
    f'<div class="mini"><div class="a">Vento</div><div class="b" style="color:#FFD600;">{esc(clima_web_tl["vento"])}</div></div>'
    f'</div>'
    f'<div class="dest-empty-bar"><span>⚠️ Alerta pátio: acompanhar chuva/vento para enlonamento e segurança das cargas.</span></div>'
)

header_c = f"""
<div class="hd">
  <div class="hd-left">
    <a class="hd-clima-btn" href="#md-clima" title="Ver detalhes do clima em Três Lagoas - MS">
      <span>{esc(clima_web_tl["ico"])}</span>
      <span>Três Lagoas</span>
      <b class="tnum" style="color:#00FF7F;">{esc(clima_web_tl["temp"])}</b>
    </a>
  </div>
  <div class="hd-center">
    <div class="hd-tech-badge">
      <span class="hd-beacon"></span>
      <span class="hd-tech-txt"><span>A.L.O.V.E</span> &bull; CENTRO DE CONTROLE</span>
    </div>
  </div>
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

# FILEIRA 1 (TOPO — 6 KPIs: Produção Hoje + 4 Linhas | Estoque Físico | Expedição Hoje | Pedidos ZLE087 | Pátio Atual | Meta Anual)
chips_linhas_kpi = '<div class="kpi-lin-grid">' + "".join(
    f'<span class="lin-chip" style="color:{status_linhas[l]["cor"]};background:{status_linhas[l]["bg"]};" title="Linha {l}: {status_linhas[l]["status"]} ({fmt(status_linhas[l]["ton"])} t)">L{l} ●</span>'
    for l in ["A", "B", "C", "D"]
) + '</div>'

kpi_prod_card = (
    f'<a class="pn kpi tile" href="#md-prod" style="--c:#38bdf8;"><span class="exp">⤢</span>'
    f'<div class="l"><span>🏭</span>Produção Hoje</div>'
    f'<div class="kpi-prod-split">'
    f'<div style="min-width:0;"><div class="v">{fmt(prod_hoje_calc)} <span>t</span></div>'
    f'<div class="s">Prev. 24h: {fmt(prev_prod)} t</div></div>'
    f'{chips_linhas_kpi}'
    f'</div>'
    f'<div class="bar"><div style="width:{pct_prod:.0f}%"></div></div></a>'
)

pct_meta_ano = min(100.0, max(0.0, (ca_at / max(pcf, 1.0) * 100.0)))

kpis_c = (
    kpi_prod_card +
    ktile("md-est", "Estoque Físico", "📦", fmt(estoque_total), "t", f"{pct_ocup:.0f}% de 25k • EQ {pct_on:.0f}%", "#00FF7F", pct_ocup) +
    ktile("md-exp", "Expedição Hoje", "🚚", fmt(vol_hoje), "t", f"Prev. 24h: {fmt(prev_carr)} t", "#00D672", pct_prog) +
    ktile("md-ped", "Pedidos ZLE087", "📑", fmt(tot_saldo_geral), "t", f"Tr:{len(pedidos_transf)} • MI:{len(pedidos_mi)} • {n_fim} fim", "#38a9ff") +
    ktile("md-patio", "Pátio Atual", "🏗️", fmt(vol_patio_disponivel), "t", f"{total_veiculos_fisicos} físicos • {dados_patio['PR']['veiculos']} prog.", "#FF9F1C") +
    ktile("md-ano", "Meta Anual", "🎯", fmt(ca_at), "t", f"Ter–Sáb: {fmt(meta_ter_sab)} t/d • Meta: {fmt(meta_est_ano)} t", "#FFD600", pct_meta_ano)
)

# FILEIRA 2 (MEIO — 3 COLUNAS: Evolução Operacional | Plano vs Carr. Hoje PCP/PCE/MÊS | Perfil de Frota 100% Altura)
evol_slot = '<div class="pn" id="evol-slot" style="border-color:rgba(0,214,114,0.22);padding:0;"></div>'

# FILEIRA 3 (RODAPÉ — 5 COLUNAS: Pessoas (Roxo CC 35135) | [Empilhado] Bafômetro + Faltas | [MANUTENÇÃO] Disponib. | Preventiva | GLP)
pessoas_tile = (
    f'<a class="pn tile pn-pessoas" href="#md-pessoas"><span class="exp" style="color:#c084fc;">⤢</span>'
    f'<div class="pn-t"><span>👥</span><span class="pn-ttl" style="color:#f3e8ff;">Pessoas</span><span class="cc-badge">CC: 35135</span></div>'
    f'<div class="flexfill" style="justify-content:space-between;gap:6px;">'
    f'<div style="display:flex;flex-direction:column;align-items:center;justify-content:center;flex:1;background:rgba(6,11,20,0.52);border:1px solid rgba(168,85,247,0.28);border-radius:9px;padding:6px 8px;">'
    f'<div class="tnum" style="color:#ffffff;font-size:clamp(1.75rem,3.1vh,2.35rem);font-weight:900;line-height:1;letter-spacing:-0.8px;text-shadow:0 0 18px rgba(168,85,247,0.45);">104</div>'
    f'<div style="color:#d8b4fe;font-size:.58rem;font-weight:800;letter-spacing:.9px;text-transform:uppercase;margin-top:3px;">HC TOTAL • PESSOAS</div>'
    f'</div>'
    f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:5px;flex-shrink:0;">'
    f'<div style="background:rgba(6,11,20,0.72);border:1px solid rgba(192,132,252,0.32);border-top:2px solid #c084fc;border-radius:7px;padding:4px 6px;text-align:center;">'
    f'<div style="font-size:.52rem;font-weight:800;color:#c4b5fd;letter-spacing:.4px;">ADM</div>'
    f'<div class="tnum" style="font-size:.92rem;font-weight:800;color:#ffffff;">20</div></div>'
    f'<div style="background:rgba(6,11,20,0.72);border:1px solid rgba(168,85,247,0.40);border-top:2px solid #a855f7;border-radius:7px;padding:4px 6px;text-align:center;">'
    f'<div style="font-size:.52rem;font-weight:800;color:#d8b4fe;letter-spacing:.4px;">OPERAÇÃO</div>'
    f'<div class="tnum" style="font-size:.92rem;font-weight:800;color:#e9d5ff;">94</div></div>'
    f'</div></div></a>'
)

pessoas_modal_html = (
    f'<div class="pce-dev-box" style="padding:28px 20px;border-color:rgba(168,85,247,0.52);background:radial-gradient(circle at 50% 45%, rgba(168,85,247,0.14) 0%, rgba(6,11,20,0.95) 70%);">'
    f'<div style="font-size:2.2rem;line-height:1;">🚧</div>'
    f'<div class="pce-dev-badge" style="background:rgba(168,85,247,0.20);border-color:rgba(192,132,252,0.60);color:#e9d5ff;font-size:.76rem;padding:5px 14px;">🚧 MÓDULO PESSOAS EM DESENVOLVIMENTO</div>'
    f'<div style="color:#e2e8f0;font-size:.82rem;font-weight:600;max-width:440px;line-height:1.5;margin-top:4px;">'
    f'Gestão completa de Headcount (<b style="color:#c084fc;">CC: 35135</b> — HC Total: <b>104</b> • ADM: <b>20</b> • Operação: <b>94</b>) em fase de integração direta com o SERVIDOR.'
    f'</div></div>'
)

baf_card_corpo = (
    f'<div style="display:flex;flex-direction:column;justify-content:space-between;flex:1;min-height:0;gap:3px;">'
    f'<div style="display:flex;align-items:center;justify-content:space-between;gap:5px;">'
    f'<div style="display:flex;align-items:baseline;gap:4px;">'
    f'<div class="big tnum" style="margin:0;color:{cor_baf};">{conf_baf:.0f}%</div>'
    f'<span style="font-size:.58rem;color:#94a3b8;font-weight:700;">conf.</span></div>'
    f'<div style="display:flex;align-items:center;gap:6px;font-size:.63rem;color:#cbd5e1;">'
    f'<span>Aud:<b class="tnum" style="color:#fff;">{total_baf}</b></span>'
    f'<span>P:<b class="tnum" style="color:{"#E74C3C" if lst_pend else "#00D672"};">{len(lst_pend)}</b></span>'
    f'</div></div>'
    f'<div class="bar" style="--c:{cor_baf};height:4.5px;margin:0;"><div style="width:{conf_baf:.0f}%"></div></div>'
    f'</div>'
)
baf_tile = tile("md-baf", "Bafômetro", "🩺", baf_card_corpo, cor_baf, extra_hd=f'<span style="margin-left:auto;">{pill(f"T-{turno_op_letra}", "#00FF7F" if not turno_op_folga else "#FF9F1C")}</span>')

cor_faltas = "#E74C3C" if qtd_faltas > 0 else "#00D672"
badge_faltas_txt = f"{qtd_faltas} {'FALTA' if qtd_faltas == 1 else 'FALTAS'}" if qtd_faltas > 0 else "0 FALTAS"
badge_faltas_bg = "rgba(231,76,60,0.18)" if qtd_faltas > 0 else "rgba(0,214,114,0.16)"
if qtd_faltas > 0:
    def _nome_curto(nm_full: str) -> str:
        pts = [w for w in str(nm_full).strip().split() if w]
        if len(pts) <= 2:
            return " ".join(pts)
        if pts[1].upper() in ("DE", "DA", "DO", "DOS", "DAS", "E") and len(pts) >= 3:
            return f"{pts[0]} {pts[1]} {pts[2]}"
        return f"{pts[0]} {pts[1]}"
    nomes_falt = ", ".join(_nome_curto(p["nome"]) for p in lst_pend[:2])
    if qtd_faltas > 2:
        nomes_falt += f" (+{qtd_faltas - 2})"
    sub_faltas_html = f'<div style="font-size:.6rem;color:#fca5a5;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="{esc(", ".join(p["nome"] for p in lst_pend))}">⚠️ {esc(nomes_falt)}</div>'
else:
    sub_faltas_html = '<div style="font-size:.6rem;color:#6ee7b7;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">✅ Equipe completa</div>'

faltas_card_corpo = (
    f'<div style="display:flex;flex-direction:column;justify-content:space-between;flex:1;min-height:0;gap:3px;">'
    f'<div style="display:flex;align-items:center;justify-content:space-between;gap:5px;">'
    f'<div class="big tnum" style="margin:0;color:#fff;">{qtd_presentes} <span style="color:#94a3b8;font-size:.74rem;">/ {qtd_escalados}</span></div>'
    f'<span class="prev-badge" style="color:{cor_faltas};background:{badge_faltas_bg};font-size:.53rem;padding:1.5px 5px;">{badge_faltas_txt}</span>'
    f'</div>'
    f'{sub_faltas_html}'
    f'</div>'
)
faltas_tile = tile("md-baf", "Faltas no Turno", "👥", faltas_card_corpo, cor_faltas)
col_faltas_baf_stack = f'<div class="stack-2">{faltas_tile}{baf_tile}</div>'

emp_off_tags = ", ".join(e["tag"].replace("90-", "") for e in emp_offline[:2]) if emp_offline else "Todas ok"
frota_card_corpo = (
    f'<div class="big tnum" style="color:#FF9F1C;">{disp_frota:.0f}% <span>emp. ({total_emp_on}/{total_emp})</span></div>'
    f'<div class="bar" style="--c:#FF9F1C;height:4.5px;margin:2px 0 3px 0;"><div style="width:{disp_frota:.0f}%"></div></div>'
    f'<div class="spread-rows">'
    f'<div class="row"><span>🟢 Emp. Online</span><b style="color:#00D672;">{total_emp_on} / {total_emp}</b></div>'
    f'<div class="row"><span>🔴 Indisponíveis</span><b style="color:{"#E74C3C" if total_emp_off else "#00D672"};">{total_emp_off} ({esc(emp_off_tags)})</b></div>'
    f'<div class="row"><span>📦 Frota Total</span><b>{total_online} / {total_frota}</b></div>'
    f'</div>'
)
frota_tile = tile("md-frota", "Disponib. Equip.", "🚜", frota_card_corpo, manut=True)
prev_tile = tile("md-prev", "Preventiva & Insp.", "🔧", prev_card_corpo, manut=True)
glp_tile = tile("md-glp", "Consumo de GLP", "⛽", glp_card_corpo, manut=True)

bloco_equipe_r4 = (
    f'<div class="r4-domain" style="--dc:rgba(168, 85, 247, 0.55);">'
    f'<div class="r4-domain-hd" style="color:#d8b4fe;"><span>👥 EQUIPE &amp; TURNO</span></div>'
    f'<div class="r4-grp-eq">{col_faltas_baf_stack}{pessoas_tile}</div>'
    f'</div>'
)
bloco_operacao_top = (
    f'<div class="r4-domain" style="--dc:rgba(0, 214, 114, 0.48);">'
    f'<div class="r4-domain-hd" style="color:#00FF7F;"><span>🏭 OPERAÇÃO</span></div>'
    f'<div class="op-domain-grid">'
    f'<section class="r2">{kpis_c}</section>'
    f'<section class="r3">{evol_slot}{plano_hoje_card}{frota_mes_tile}</section>'
    f'</div></div>'
)
bloco_manut_r4 = (
    f'<div class="r4-domain" style="--dc:rgba(255, 214, 0, 0.58);">'
    f'<div class="r4-domain-hd" style="color:#FFD600;"><span>🔧 MANUTENÇÃO</span></div>'
    f'<div class="r4-grp-mn">{frota_tile}{prev_tile}{glp_tile}</div>'
    f'</div>'
)

# MODAIS EXECUTIVOS
modais = (
    modal("md-prod", "Produção de Celulose", "🏭", prod_resumo + prod_html, "rgba(255, 214, 0, 0.38)", sec_id="sec-prod", box_cls="md-wide-std") +
    modal("md-est", "Estoque Físico no Armazém", "📦", est_html, "rgba(0, 255, 127, 0.38)", txt_est, sec_id="sec-est", box_cls="md-wide-est") +
    modal("md-exp", "Expedição Realizada & Plano", "🚚", exp_html, "rgba(0, 214, 114, 0.42)", sec_id="sec-exp", box_cls="md-wide-std") +
    modal("md-ped", "Análise de Pedidos (ZLE087)", "📑", ped_html, "rgba(0, 132, 255, 0.42)", txt_ped) +
    modal("md-patio", "Pátio da Fábrica & Cobertura", "🏭", patio_resumo + patio_html, "rgba(56, 169, 255, 0.40)", txt_pat, sec_id="sec-patio", box_cls="md-wide-std") +
    modal("md-mes", f"Plano vs Carregado Mês ({lbl_mes_atual})", "📈", mes_modal_html, "rgba(0, 214, 114, 0.42)", sec_id="sec-mes", box_cls="md-wide-std") +
    modal("md-carretas-mes", f"Perfil de Frota — Carretas ({lbl_mes_atual})", "🚛", carretas_mes_modal_html, "rgba(0, 214, 114, 0.42)", sec_id="sec-carretas", box_cls="md-wide-std") +
    modal("md-pessoas", "Gestão de Pessoas — CC: 35135", "👥", pessoas_modal_html, "rgba(168, 85, 247, 0.55)", "HC: 104", sec_id="sec-pessoas") +
    modal("md-baf", "Organograma do Turno — Bafômetro & Faltas (H&S)", "🩺", baf_html, cor_baf, txt_baf, sec_id="sec-baf", box_cls="md-wide-ano") +
    modal("md-frota", "Disponibilidade de Equipamentos", "🚜", fr_html, "rgba(255, 214, 0, 0.55)", txt_prev, sec_id="sec-frota", box_cls="md-wide-std", manut=True) +
    modal("md-prev", "Gestão de Preventiva & Inspeção", "🔧", prev_modal_html, "rgba(255, 214, 0, 0.55)", txt_base_prev, sec_id="sec-prev", manut=True) +
    modal("md-glp", "Consumo de GLP — Frota", "⛽", glp_modal_html, "rgba(255, 214, 0, 0.55)", esc(glp_atual["mes"]), sec_id="sec-glp", box_cls="md-wide-ano", manut=True) +
    modal("md-ano", "Meta Anual — Produção vs Expedição", "🎯", ano_html, "rgba(56, 189, 248, 0.40)", txt_ano, sec_id="sec-ano", box_cls="md-wide-ano") +
    modal("md-clima", "Clima • Três Lagoas - MS", clima_web_tl["ico"], clima_modal_html, "rgba(0, 214, 114, 0.42)", sec_id="sec-clima")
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
    {bloco_operacao_top}
    <section class="r4">{bloco_equipe_r4}{bloco_manut_r4}</section>
  </main>
</div>
{modais}
{splash_c}
<div class="st-badge-shield" aria-hidden="true"></div>
""")

components.html(EVOL_WIDGET_HTML, height=340, scrolling=False)
