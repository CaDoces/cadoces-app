from flask import Blueprint, render_template_string, request, redirect, url_for, jsonify, Response, send_file, session
import pandas as pd
import os
import datetime
import calendar
import json
import urllib.parse
import html
import requests
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from io import BytesIO
from PIL import Image as PILImage

encomendas_bp = Blueprint('encomendas_bp', __name__)

TABELA_ORCAMENTOS = 'orcamentos'
TABELA_ENCOMENDAS = 'encomendas'
TABELA_RECEITAS = 'receitas'
TABELA_INGREDIENTES = 'ingredientes'
TABELA_MAO_OBRA = 'mao_de_obra'
TABELA_CLIENTES = 'clientes'

# --- AS TUAS FRASES PERSONALIZADAS PARA O WHATSAPP ---
FRASE_WHATSAPP_ADMIN = "Olá {cliente}! Segue em anexo a proposta de orçamento para '{nome}' . Agradeço desde já a sua preferência!"
FRASE_WHATSAPP_ALUNO = "Olá {cliente}! (Simulação Pedagógica) Proposta de orçamento para '{nome}'. Agradeço a sua preferência"

COLUNAS_ORCAMENTOS = [
    'ID', 'Nome', 'Cliente', 'Contacto', 'Notas', 'Estado', 'Total',
    'Receita', 'Material', 'MaoObra', 'DespesaExtra', 'DataEntrega',
    'Itens', 'NotasAlergenios', 'NumPessoas', 'user_key', 'user_email'
]

COLUNAS_ENCOMENDAS = [
    'ID', 'Cliente', 'DataEntrega', 'Estado', 'Valor', 'Notas',
    'Receita', 'Material', 'MaoObra', 'DespesaExtra', 'Itens',
    'Nome', 'SinalPago', 'RestantePago', 'NotasAlergenios', 'NumPessoas',
    'user_key', 'user_email'
]


def _get_supabase_config():
    url = (
        os.environ.get('SUPABASE_URL')
        or session.get('supabase_url')
        or ''
    ).strip().rstrip('/')
    key = (
        os.environ.get('SUPABASE_SERVICE_KEY')
        or os.environ.get('SUPABASE_KEY')
        or os.environ.get('SUPABASE_ANON_KEY')
        or session.get('supabase_key')
        or ''
    ).strip()
    return url, key


def _get_user_identity():
    email = (session.get('user_email') or 'cadoces023@gmail.com').strip().lower()
    user_key = (session.get('user_key') or email).strip()
    return user_key, email


def _supabase_headers(key, prefer=None):
    headers = {
        'apikey': key,
        'Authorization': f'Bearer {key}',
        'Content-Type': 'application/json',
    }
    if prefer:
        headers['Prefer'] = prefer
    return headers


def _sb_select(tabela, colunas_padrao):
    url, key = _get_supabase_config()
    user_key, _ = _get_user_identity()
    if not url or not key:
        return pd.DataFrame(columns=colunas_padrao)

    endpoint = f"{url}/rest/v1/{tabela}"
    params = {
        'select': '*',
        'user_key': f'eq.{user_key}',
    }
    try:
        resp = requests.get(endpoint, headers=_supabase_headers(key), params=params, timeout=15)
        if resp.status_code == 400 and 'user_key' in resp.text:
            # Fallback caso a tabela não tenha coluna user_key
            resp = requests.get(endpoint, headers=_supabase_headers(key), params={'select': '*'}, timeout=15)
        resp.raise_for_status()
        dados = resp.json()
        if not isinstance(dados, list) or len(dados) == 0:
            return pd.DataFrame(columns=colunas_padrao)

        df = pd.DataFrame(dados)
        # Normaliza id para ID se existir apenas id minúsculo
        if 'ID' not in df.columns and 'id' in df.columns:
            df['ID'] = df['id']

        for col in colunas_padrao:
            if col not in df.columns:
                df[col] = pd.NA

        for col in [
            'DataEntrega', 'Notas', 'Estado', 'Cliente', 'Nome', 'Receita',
            'Material', 'MaoObra', 'Itens', 'SinalPago', 'RestantePago',
            'NotasAlergenios', 'NumPessoas', 'Contacto'
        ]:
            if col in df.columns:
                df[col] = df[col].astype(object)
        return df
    except Exception as e:
        print(f"[Supabase SELECT erro em {tabela}]: {e}")
        return pd.DataFrame(columns=colunas_padrao)


def _sb_insert(tabela, payload):
    url, key = _get_supabase_config()
    user_key, email = _get_user_identity()
    if not url or not key:
        return False

    registo = dict(payload)
    registo.setdefault('user_key', user_key)
    registo.setdefault('user_email', email)

    endpoint = f"{url}/rest/v1/{tabela}"
    try:
        resp = requests.post(
            endpoint,
            headers=_supabase_headers(key, prefer='return=representation'),
            json=registo,
            timeout=15
        )
        if resp.status_code >= 400:
            print(f"[Supabase INSERT erro em {tabela}] ({resp.status_code}): {resp.text}")
            return False
        return True
    except Exception as e:
        print(f"[Supabase INSERT exceção em {tabela}]: {e}")
        return False


def _sb_update_by_id(tabela, id_valor, updates):
    url, key = _get_supabase_config()
    user_key, _ = _get_user_identity()
    if not url or not key:
        return False

    endpoint = f"{url}/rest/v1/{tabela}"
    params = {
        'ID': f'eq.{id_valor}',
        'user_key': f'eq.{user_key}',
    }
    try:
        resp = requests.patch(
            endpoint,
            headers=_supabase_headers(key, prefer='return=representation'),
            params=params,
            json=updates,
            timeout=15
        )
        if resp.status_code == 400 and ('ID' in resp.text or 'user_key' in resp.text):
            params_alt = {'id': f'eq.{id_valor}'}
            resp = requests.patch(
                endpoint,
                headers=_supabase_headers(key, prefer='return=representation'),
                params=params_alt,
                json=updates,
                timeout=15
            )
        if resp.status_code >= 400:
            print(f"[Supabase UPDATE erro em {tabela}] ({resp.status_code}): {resp.text}")
            return False
        return True
    except Exception as e:
        print(f"[Supabase UPDATE exceção em {tabela}]: {e}")
        return False


def _sb_delete_by_id(tabela, id_valor):
    url, key = _get_supabase_config()
    user_key, _ = _get_user_identity()
    if not url or not key:
        return False

    endpoint = f"{url}/rest/v1/{tabela}"
    params = {
        'ID': f'eq.{id_valor}',
        'user_key': f'eq.{user_key}',
    }
    try:
        resp = requests.delete(
            endpoint,
            headers=_supabase_headers(key),
            params=params,
            timeout=15
        )
        if resp.status_code == 400 and ('ID' in resp.text or 'user_key' in resp.text):
            params_alt = {'id': f'eq.{id_valor}'}
            resp = requests.delete(
                endpoint,
                headers=_supabase_headers(key),
                params=params_alt,
                timeout=15
            )
        if resp.status_code >= 400:
            print(f"[Supabase DELETE erro em {tabela}] ({resp.status_code}): {resp.text}")
            return False
        return True
    except Exception as e:
        print(f"[Supabase DELETE exceção em {tabela}]: {e}")
        return False


def carregar_dados(tabela_ou_ficheiro, colunas_padrao):
    mapa_tabelas = {
        'orcamentos.xlsx': TABELA_ORCAMENTOS,
        'encomendas.xlsx': TABELA_ENCOMENDAS,
        'receitas.xlsx': TABELA_RECEITAS,
        'ingredientes.xlsx': TABELA_INGREDIENTES,
        'mao_de_obra.xlsx': TABELA_MAO_OBRA,
        'clientes.xlsx': TABELA_CLIENTES,
    }
    tabela = mapa_tabelas.get(tabela_ou_ficheiro, tabela_ou_ficheiro)
    return _sb_select(tabela, colunas_padrao)


def obter_primeiro_valor_valido(row, colunas_possiveis):
    for col in colunas_possiveis:
        if col in row and pd.notna(row[col]) and str(row[col]).strip() != '':
            return str(row[col]).strip()
    for val in row.values:
        if pd.notna(val) and str(val).strip() != '':
            return str(val).strip()
    return "Sem Nome"


def _parse_float_seguro(val, default=0.0):
    if val is None or (isinstance(val, float) and pd.isna(val)) or pd.isna(val):
        return default
    s = str(val).strip().replace('€', '').replace(' ', '').replace(',', '.')
    if not s:
        return default
    try:
        return float(s)
    except ValueError:
        return default


def _parse_itens_json(raw_val):
    if raw_val is None or pd.isna(raw_val):
        return []
    if isinstance(raw_val, list):
        return raw_val
    s = str(raw_val).strip()
    if not s or s.lower() == 'nan' or s.lower() == 'none':
        return []
    try:
        parsed = json.loads(s)
        if isinstance(parsed, list):
            return parsed
        return []
    except Exception:
        return []


def _gerar_tarefas_cronograma(df_orc, df_enc):
    tarefas = []

    def adicionar_de_df(df_fonte, origem):
        if df_fonte.empty:
            return
        for _, r in df_fonte.iterrows():
            estado = str(r.get('Estado', '') or '').strip().lower()
            if estado == 'cancelado':
                continue

            d_str = str(r.get('DataEntrega', '') or '').strip()
            if not d_str or d_str.lower() in ('nan', 'none', 'nat'):
                continue

            try:
                data_entrega = datetime.datetime.strptime(d_str[:10], '%Y-%m-%d').date()
            except Exception:
                continue

            nome_original = str(r.get('Nome', '') or '').strip()
            if not nome_original or nome_original.lower() in ('nan', 'none'):
                nome_original = 'Encomenda' if origem == 'enc' else 'Orçamento'

            cliente = str(r.get('Cliente', '') or '').strip()
            if not cliente or cliente.lower() in ('nan', 'none'):
                cliente = 'Cliente'

            nome_item = nome_original.lower()
            if any(k in nome_item for k in ['levedada', 'babka', 'panettone', 'coroa', 'massa']):
                d_inicio = data_entrega - datetime.timedelta(days=2)
                tarefas.append({
                    'data': d_inicio.strftime('%Y-%m-%d'),
                    'tipo': 'Fermentação / Massa Levedada',
                    'descricao': f'Iniciar fermentação longa e preparações para: <strong>{html.escape(nome_original)}</strong> ({html.escape(cliente)})'
                })
                tarefas.append({
                    'data': data_entrega.strftime('%Y-%m-%d'),
                    'tipo': 'Cozer e Expedir',
                    'descricao': f'Cozer e expedir <strong>{html.escape(nome_original)}</strong> para o cliente <strong>{html.escape(cliente)}</strong>'
                })
            elif any(k in nome_item for k in ['decorado', 'aniversario', 'aniversário', 'casamento', 'batizado', 'infantil', 'andar']):
                d_3d = data_entrega - datetime.timedelta(days=3)
                d_1d = data_entrega - datetime.timedelta(days=1)
                tarefas.append({
                    'data': d_3d.strftime('%Y-%m-%d'),
                    'tipo': 'Preparação & Decoração (3 dias)',
                    'descricao': f'Início de preparações, massas e decorações para bolo decorado: <strong>{html.escape(nome_original)}</strong> ({html.escape(cliente)})'
                })
                tarefas.append({
                    'data': d_1d.strftime('%Y-%m-%d'),
                    'tipo': 'Recheio e Montagem',
                    'descricao': f'Recheio, montagem e estrutura do bolo: <strong>{html.escape(nome_original)}</strong> ({html.escape(cliente)})'
                })
                tarefas.append({
                    'data': data_entrega.strftime('%Y-%m-%d'),
                    'tipo': 'Entrega Final',
                    'descricao': f'🎂 Entrega final de <strong>{html.escape(nome_original)}</strong> ao cliente <strong>{html.escape(cliente)}</strong>'
                })
            else:
                tarefas.append({
                    'data': data_entrega.strftime('%Y-%m-%d'),
                    'tipo': 'Produção e Entrega (No próprio dia)',
                    'descricao': f'Preparar, cozer e expedir (Bolo caseirinho/Muffins): <strong>{html.escape(nome_original)}</strong> para <strong>{html.escape(cliente)}</strong>'
                })

    adicionar_de_df(df_orc, 'orc')
    adicionar_de_df(df_enc, 'enc')
    return sorted(tarefas, key=lambda x: x['data'])


@encomendas_bp.route("/api/item/detalhes")
def api_item_detalhes():
    tipo = request.args.get('tipo', '')
    nome = request.args.get('nome', '')

    custo = 0.0
    mao_obra_custo = 0.0

    if tipo == 'receita':
        df_rec = carregar_dados(TABELA_RECEITAS, ['ID', 'Nome da Receita', 'Custo Ingredientes', 'Custo Total', 'Tempo'])
        if not df_rec.empty:
            col = next((c for c in ['Nome da Receita', 'Nome', 'Receita', 'Título', 'nome'] if c in df_rec.columns), df_rec.columns[0])
            res = df_rec[df_rec[col].astype(str).str.strip() == str(nome).strip()]
            if not res.empty:
                r = res.iloc[0]
                custo_raw = r.get('Custo Ingredientes', r.get('Custo Total', r.get('custo_total', 5.00)))
                custo = _parse_float_seguro(custo_raw, 5.00)
                tempo_raw = r.get('Tempo', r.get('Tempo (min)', r.get('tempo', 30)))
                tempo_min = _parse_float_seguro(tempo_raw, 30.0)
                mao_obra_custo = (tempo_min / 60.0) * 8.00

    elif tipo == 'material':
        df_ing = carregar_dados(TABELA_INGREDIENTES, ['ID', 'Nome', 'Custo Unitario', 'Preço'])
        if not df_ing.empty:
            col = next((c for c in ['Nome', 'Ingrediente', 'Designação', 'Material', 'nome'] if c in df_ing.columns), df_ing.columns[0])
            res = df_ing[df_ing[col].astype(str).str.strip() == str(nome).strip()]
            if not res.empty:
                r = res.iloc[0]
                custo_raw = r.get('Custo Unitario', r.get('Preço', r.get('preco', 1.00)))
                custo = _parse_float_seguro(custo_raw, 1.00)

    elif tipo == 'mao_obra':
        df_mob = carregar_dados(TABELA_MAO_OBRA, ['ID', 'Descricao', 'Valor'])
        if not df_mob.empty:
            col = next((c for c in ['Descricao', 'Descrição', 'Funcao', 'Função', 'Nome', 'Tipo'] if c in df_mob.columns), df_mob.columns[0])
            res = df_mob[df_mob[col].astype(str).str.strip() == str(nome).strip()]
            if not res.empty:
                r = res.iloc[0]
                custo = _parse_float_seguro(r.get('Valor', r.get('valor', 8.00)), 8.00)

    return jsonify({'sucesso': True, 'custo': custo, 'mao_obra': mao_obra_custo})


@encomendas_bp.route("/encomendas/folha_cozinha")
def folha_cozinha():
    df_enc = carregar_dados(TABELA_ENCOMENDAS, COLUNAS_ENCOMENDAS)
    df_cli = carregar_dados(TABELA_CLIENTES, ['ID', 'Nome', 'Telefone', 'Contacto'])

    if not df_enc.empty and not df_cli.empty:
        df_enc['Cliente_lower'] = df_enc['Cliente'].astype(str).str.strip().str.lower()
        df_cli['Nome_lower'] = df_cli['Nome'].astype(str).str.strip().str.lower()
        df_cli_slim = df_cli[['Nome_lower', 'Telefone']].drop_duplicates(subset=['Nome_lower']).rename(columns={'Telefone': 'TelefoneCli'})
        df_enc = pd.merge(df_enc, df_cli_slim, left_on='Cliente_lower', right_on='Nome_lower', how='left')

    if not df_enc.empty:
        df_enc = df_enc[~df_enc['Estado'].astype(str).str.lower().isin(['cancelado'])]
        df_enc = df_enc.sort_values(by='DataEntrega', na_position='last')

    linhas_folha = ""
    if not df_enc.empty:
        for _, row in df_enc.iterrows():
            cliente = html.escape(str(row.get('Cliente', 'Cliente') or 'Cliente'))
            nome_bolo = html.escape(str(row.get('Nome', 'Encomenda') or 'Encomenda'))
            data_raw = str(row.get('DataEntrega', '-') or '-')
            data_entrega = html.escape(data_raw[:10] if data_raw and data_raw.lower() not in ('nan', 'none') else '-')
            estado = html.escape(str(row.get('Estado', 'Aceite') or 'Aceite'))

            notas_raw = row.get('NotasAlergenios', '')
            notas_str = str(notas_raw).strip() if pd.notna(notas_raw) else ''
            notas_html = html.escape(notas_str) if notas_str and notas_str.lower() != 'nan' else 'Nenhuma'

            num_pessoas_raw = row.get('NumPessoas', '')
            num_pessoas_str = str(num_pessoas_raw).strip() if pd.notna(num_pessoas_raw) else ''
            if not num_pessoas_str or num_pessoas_str.lower() in ('nan', 'none'):
                num_pessoas = 'A definir'
            else:
                num_pessoas = html.escape(f"{num_pessoas_str} pessoas")

            telefone_raw = row.get('TelefoneCli', '')
            telefone_str = str(telefone_raw).strip() if pd.notna(telefone_raw) else ''
            if not telefone_str or telefone_str.lower() in ('nan', 'none'):
                telefone = 'Não registado'
            else:
                telefone = html.escape(telefone_str)

            itens_lista = _parse_itens_json(row.get('Itens', '[]'))
            lista_rec = [str(item.get('nome')) for item in itens_lista if isinstance(item, dict) and item.get('tipo') == 'receita' and item.get('nome')]
            lista_mat = [str(item.get('nome')) for item in itens_lista if isinstance(item, dict) and item.get('tipo') == 'material' and item.get('nome')]

            receitas_str = html.escape(", ".join(lista_rec)) if lista_rec else "A definir / Personalizada"
            materiais_str = html.escape(", ".join(lista_mat)) if lista_mat else "Caixa padrão / Base MDF"

            linhas_folha += f"""
            <tr>
                <td data-label="Data & Hora" style="font-weight: bold; text-align: center;">
                    {data_entrega}
                    <div style="font-size: 11px; color: #b85d19; margin-top: 2px;">🕒 A definir</div>
                </td>
                <td data-label="Cliente & Contacto"><strong>{cliente}</strong><br><span style="font-size: 12px; color: #555;">📞 {telefone}</span></td>
                <td data-label="Detalhes & Receita">
                    <strong>{nome_bolo}</strong><br>
                    <span style="font-size: 12px; color: #444;">
                        🍰 <b>Receita / Massa:</b> {receitas_str}<br>
                        👥 <b>Fatias / Pessoas:</b> {num_pessoas}
                    </span>
                </td>
                <td data-label="Embalagem & Conservação">
                    <span style="font-size: 12px; color: #333; display: block; margin-bottom: 2px;">📦 {materiais_str}</span>
                    <span style="font-size: 12px; color: #c0392b; display: block;">🌡️ Cuidado / Frio</span>
                </td>
                <td data-label="Estado"><span style="padding: 3px 8px; background: #f3e5d0; border-radius: 4px; font-weight: bold; font-size: 12px;">{estado}</span></td>
                <td data-label="Alergénios / Notas" style="font-size: 12px;">⚠️ {notas_html}</td>
                <td data-label="Progresso" style="text-align: center; font-size: 13px; white-space: nowrap;">
                    <span style="display: block; margin-bottom: 3px;">☐ Massa</span>
                    <span style="display: block; margin-bottom: 3px;">☐ Recheio</span>
                    <span style="display: block;">☐ Embalado</span>
                </td>
            </tr>
            """
    else:
        linhas_folha = '<tr><td colspan="7" style="text-align: center; color: #888; padding: 30px;">Sem encomendas ativas para produzir.</td></tr>'

    html_folha = f"""
    <!DOCTYPE html>
    <html lang="pt">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Folha de Cozinha - CáDoces</title>
        <style>
            body {{ font-family: Arial, sans-serif; background-color: #fff; margin: 0; padding: 25px; color: #333; }}
            .container {{ max-width: 1150px; margin: auto; }}
            .no-print {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 25px; }}
            .btn-voltar {{ text-decoration: none; color: #b85d19; background: #f9f0e6; padding: 8px 16px; border-radius: 8px; font-weight: bold; border: 1px solid #f3e5d0; }}
            .btn-imprimir {{ background: #dfa673; color: white; border: none; padding: 10px 20px; border-radius: 8px; font-weight: bold; cursor: pointer; font-size: 14px; }}
            h1 {{ color: #8c4410; margin-bottom: 5px; }}
            p.sub {{ color: #666; margin-top: 0; margin-bottom: 20px; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 10px; }}
            th, td {{ border: 1px solid #ddd; padding: 10px; font-size: 12.5px; text-align: left; vertical-align: top; }}
            th {{ background-color: #f9f0e6; color: #8c4410; }}
            @media screen and (max-width: 768px) {{
                body {{ padding: 15px; }}
                .no-print {{ flex-direction: column; gap: 10px; align-items: stretch; text-align: center; }}
                table, thead, tbody, th, td, tr {{ display: block; }}
                thead tr {{ position: absolute; top: -9999px; left: -9999px; }}
                tr {{ background: #fff; border: 2px solid #f3e5d0; border-radius: 12px; margin-bottom: 15px; padding: 15px; }}
                td {{ border: none !important; position: relative; padding-left: 50% !important; text-align: right; padding-top: 8px; padding-bottom: 8px; }}
                td::before {{ position: absolute; left: 15px; width: 45%; padding-right: 10px; white-space: nowrap; text-align: left; font-weight: bold; color: #888; content: attr(data-label); }}
            }}
            @media print {{
                .no-print {{ display: none; }}
                body {{ padding: 0; }}
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="no-print">
                <a href="/encomendas?tab=encomendas" class="btn-voltar">&#8592; Voltar às Encomendas</a>
                <button onclick="window.print()" class="btn-imprimir">🖨️ Imprimir Folha de Cozinha</button>
            </div>

            <h1>🧁 CáDoces - Folha de Produção para a Cozinha</h1>
            <p class="sub">Plano detalhado de fabrico, receitas, embalagens do orçamento e progresso.</p>

            <table>
                <thead>
                    <tr>
                        <th>Data & Hora</th>
                        <th>Cliente & Contacto</th>
                        <th>Detalhes & Receita</th>
                        <th>Embalagem & Conservação</th>
                        <th>Estado</th>
                        <th>Alergénios / Notas</th>
                        <th style="text-align: center;">Progresso</th>
                    </tr>
                </thead>
                <tbody>
                    {linhas_folha}
                </tbody>
            </table>
        </div>
    </body>
    </html>
    """
    return render_template_string(html_folha)


@encomendas_bp.route("/encomendas/adicionar_calendario/<int:id_orcamento>")
def adicionar_calendario_ics(id_orcamento):
    df_orc = carregar_dados(TABELA_ORCAMENTOS, COLUNAS_ORCAMENTOS)
    orcamento = df_orc[df_orc['ID'].astype(str) == str(id_orcamento)]

    if orcamento.empty:
        return "Orçamento não encontrado.", 404

    row = orcamento.iloc[0]
    cliente = str(row.get('Cliente', 'Cliente CáDoces') or 'Cliente CáDoces')
    nome_bolo = str(row.get('Nome', 'Encomenda CáDoces') or 'Encomenda CáDoces')
    valor = _parse_float_seguro(row.get('Total', 0), 0.0)

    data_str = str(row.get('DataEntrega', '') or '').strip()[:10]
    if not data_str or data_str.lower() in ('nan', 'none'):
        data_formatada = datetime.datetime.now().strftime('%Y%m%d')
    else:
        data_formatada = data_str.replace('-', '')

    ics_conteudo = f"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//CáDoces//Gestão de Encomendas//PT
BEGIN:VEVENT
SUMMARY:🎂 Encomenda CáDoces - {cliente} ({nome_bolo})
DESCRIPTION:Encomenda para {cliente}. Valor total: €{valor:.2f}
DTSTART;VALUE=DATE:{data_formatada}
DTEND;VALUE=DATE:{data_formatada}
END:VEVENT
END:VCALENDAR"""

    response = Response(ics_conteudo, mimetype="text/calendar")
    response.headers["Content-Disposition"] = f"attachment; filename=encomenda_{id_orcamento}.ics"
    return response


@encomendas_bp.route("/encomendas/aprovar_orcamento/<int:id_orcamento>")
def aprovar_orcamento(id_orcamento):
    df_orc = carregar_dados(TABELA_ORCAMENTOS, COLUNAS_ORCAMENTOS)
    orcamento = df_orc[df_orc['ID'].astype(str) == str(id_orcamento)]

    if not orcamento.empty:
        row = orcamento.iloc[0]
        df_enc = carregar_dados(TABELA_ENCOMENDAS, COLUNAS_ENCOMENDAS)
        ids_num = pd.to_numeric(df_enc['ID'], errors='coerce') if 'ID' in df_enc.columns and not df_enc.empty else pd.Series(dtype=float)
        novo_id_enc = int(ids_num.max() + 1) if not ids_num.empty and pd.notna(ids_num.max()) else 1

        itens_raw = row.get('Itens', '[]')
        itens_limpos = json.dumps(_parse_itens_json(itens_raw), ensure_ascii=False)
        _, email = _get_user_identity()

        nova_encomenda = {
            'ID': novo_id_enc,
            'Cliente': str(row.get('Cliente', 'Cliente') or 'Cliente'),
            'DataEntrega': str(row.get('DataEntrega', '') or ''),
            'Estado': 'Aceite',
            'Valor': _parse_float_seguro(row.get('Total', 0), 0.0),
            'Nome': str(row.get('Nome', 'Encomenda') or 'Encomenda'),
            'Itens': itens_limpos,
            'SinalPago': 'Pendente',
            'RestantePago': 'Pendente',
            'NotasAlergenios': str(row.get('NotasAlergenios', '') or ''),
            'NumPessoas': str(row.get('NumPessoas', '') or ''),
            'user_email': email,
        }
        if _sb_insert(TABELA_ENCOMENDAS, nova_encomenda):
            _sb_delete_by_id(TABELA_ORCAMENTOS, id_orcamento)

    return redirect(url_for('encomendas_bp.gerir_encomendas', tab='encomendas'))


@encomendas_bp.route("/encomendas/duplicar/<int:id_encomenda>")
def duplicar_encomenda(id_encomenda):
    df_enc = carregar_dados(TABELA_ENCOMENDAS, COLUNAS_ENCOMENDAS)
    encomenda = df_enc[df_enc['ID'].astype(str) == str(id_encomenda)]

    if encomenda.empty:
        return "Encomenda não encontrada.", 404

    row = encomenda.iloc[0]
    ids_num = pd.to_numeric(df_enc['ID'], errors='coerce') if 'ID' in df_enc.columns and not df_enc.empty else pd.Series(dtype=float)
    novo_id_enc = int(ids_num.max() + 1) if not ids_num.empty and pd.notna(ids_num.max()) else 1

    itens_limpos = json.dumps(_parse_itens_json(row.get('Itens', '[]')), ensure_ascii=False)
    _, email = _get_user_identity()

    nova_encomenda = {
        'ID': novo_id_enc,
        'Cliente': str(row.get('Cliente', 'Cliente') or 'Cliente'),
        'DataEntrega': datetime.date.today().strftime('%Y-%m-%d'),
        'Estado': 'Aceite',
        'Valor': _parse_float_seguro(row.get('Valor', 0), 0.0),
        'Nome': f"Repetição: {row.get('Nome', 'Encomenda')}",
        'Itens': itens_limpos,
        'SinalPago': 'Pendente',
        'RestantePago': 'Pendente',
        'NotasAlergenios': str(row.get('NotasAlergenios', '') or ''),
        'NumPessoas': str(row.get('NumPessoas', '') or ''),
        'user_email': email,
    }
    _sb_insert(TABELA_ENCOMENDAS, nova_encomenda)

    return redirect(url_for('encomendas_bp.gerir_encomendas', tab='encomendas'))


@encomendas_bp.route("/encomendas/atualizar_estado/<int:id_encomenda>", methods=['POST'])
def atualizar_estado_encomenda(id_encomenda):
    novo_estado = request.form.get('estado')
    if novo_estado:
        _sb_update_by_id(TABELA_ENCOMENDAS, id_encomenda, {'Estado': novo_estado})
    return redirect(url_for('encomendas_bp.gerir_encomendas', tab='encomendas'))


@encomendas_bp.route("/encomendas/atualizar_pagamento/<int:id_encomenda>", methods=['POST'])
def atualizar_pagamento_encomenda(id_encomenda):
    sinal = request.form.get('sinal_pago')
    restante = request.form.get('restante_pago')

    updates = {}
    if sinal:
        updates['SinalPago'] = sinal
    if restante:
        updates['RestantePago'] = restante
    if updates:
        _sb_update_by_id(TABELA_ENCOMENDAS, id_encomenda, updates)
    return redirect(url_for('encomendas_bp.gerir_encomendas', tab='encomendas'))


@encomendas_bp.route("/encomendas/editar_encomenda/<int:id_encomenda>", methods=['POST'])
def editar_encomenda(id_encomenda):
    novo_nome = request.form.get('nome')
    novo_cliente = request.form.get('cliente')
    nova_data = request.form.get('data_entrega')
    novo_valor = request.form.get('total')
    novas_notas = request.form.get('notas_alergenios')

    updates = {}
    if novo_nome:
        updates['Nome'] = novo_nome
    if novo_cliente:
        updates['Cliente'] = novo_cliente
    if nova_data:
        updates['DataEntrega'] = nova_data
    if novo_valor is not None and str(novo_valor).strip() != '':
        updates['Valor'] = _parse_float_seguro(novo_valor, 0.0)
    if novas_notas is not None:
        updates['NotasAlergenios'] = novas_notas

    if updates:
        _sb_update_by_id(TABELA_ENCOMENDAS, id_encomenda, updates)
    return redirect(url_for('encomendas_bp.gerir_encomendas', tab='encomendas'))


@encomendas_bp.route("/encomendas/apagar/<int:id_encomenda>")
def apagar_encomenda(id_encomenda):
    _sb_delete_by_id(TABELA_ENCOMENDAS, id_encomenda)
    return redirect(url_for('encomendas_bp.gerir_encomendas', tab='encomendas'))


@encomendas_bp.route("/encomendas/apagar_orcamento/<int:id_orcamento>")
def apagar_orcamento(id_orcamento):
    _sb_delete_by_id(TABELA_ORCAMENTOS, id_orcamento)
    return redirect(url_for('encomendas_bp.gerir_encomendas', tab='orcamentos'))


@encomendas_bp.route("/encomendas/pdf/<int:id_orcamento>")
def exportar_orcamento_pdf(id_orcamento):
    df_orc = carregar_dados(TABELA_ORCAMENTOS, COLUNAS_ORCAMENTOS)
    orcamento = df_orc[df_orc['ID'].astype(str) == str(id_orcamento)]

    if orcamento.empty:
        return "Orçamento não encontrado.", 404

    row = orcamento.iloc[0]
    cliente = str(row.get('Cliente', 'Cliente CáDoces') or 'Cliente CáDoces')
    nome_orcamento = str(row.get('Nome', 'Proposta CáDoces') or 'Proposta CáDoces')
    data_entrega = str(row.get('DataEntrega', '-') or '-')
    total = _parse_float_seguro(row.get('Total', 0), 0.0)
    num_pessoas = row.get('NumPessoas', '-')

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    elementos = []

    styles = getSampleStyleSheet()

    estilo_sub = ParagraphStyle(
        'SubDoc',
        parent=styles['Normal'],
        fontSize=13,
        textColor=colors.HexColor('#8c4410'),
        spaceAfter=12,
        fontName='Helvetica-Bold'
    )

    estilo_seccao = ParagraphStyle(
        'SecaoDoc',
        parent=styles['Heading2'],
        fontSize=11,
        textColor=colors.HexColor('#8c4410'),
        spaceBefore=10,
        spaceAfter=4,
        fontName='Helvetica-Bold'
    )

    estilo_texto = ParagraphStyle(
        'TextoNormal',
        parent=styles['Normal'],
        fontSize=8.5,
        textColor=colors.HexColor('#333333'),
        spaceAfter=3,
        leading=11.5
    )

    estilo_rodape = ParagraphStyle(
        'RodapeDoc',
        parent=styles['Normal'],
        fontSize=8,
        textColor=colors.HexColor('#777777'),
        alignment=1,
        leading=11
    )

    caminho_logo = None
    for ext in ['jpg', 'jpeg', 'png']:
        path_teste = os.path.join('static', f'logo.{ext}')
        if os.path.exists(path_teste):
            caminho_logo = path_teste
            break

    if caminho_logo:
        try:
            pil_img = PILImage.open(caminho_logo)
            img_w, img_h = pil_img.size
            altura_max = 55
            largura_proporcional = (img_w / img_h) * altura_max
            if largura_proporcional > 80:
                largura_proporcional = 80
                altura_max = (img_h / img_w) * largura_proporcional
        except Exception:
            largura_proporcional = 55
            altura_max = 55

        logo_img = Image(caminho_logo, width=largura_proporcional, height=altura_max)
        logo_img.hAlign = 'CENTER'

        tabela_moldura_logo = Table([[logo_img]], colWidths=[95], rowHeights=[65])
        tabela_moldura_logo.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#ffffff')),
            ('BOX', (0, 0), (-1, -1), 1.5, colors.HexColor('#dfa673')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ]))

        titulo_doc = Paragraph("Proposta de Orçamento / Encomenda Personalizada", estilo_sub)
        tabela_topo = Table([[tabela_moldura_logo, titulo_doc]], colWidths=[95, 439])
        tabela_topo.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ]))
        elementos.append(tabela_topo)
    else:
        elementos.append(Paragraph("Proposta de Orçamento / Encomenda Personalizada", estilo_sub))

    elementos.append(Spacer(1, 4))

    num_pessoas_texto = html.escape(str(num_pessoas)) if pd.notna(num_pessoas) and str(num_pessoas).strip() != '' else 'Não especificado'

    dados_cliente = [
        [Paragraph("<b>Nome do(a) Cliente:</b>", estilo_texto), Paragraph(html.escape(cliente), estilo_texto)],
        [Paragraph("<b>Data do Evento / Entrega:</b>", estilo_texto), Paragraph(html.escape(data_entrega), estilo_texto)],
        [Paragraph("<b>Tema / Projeto:</b>", estilo_texto), Paragraph(html.escape(nome_orcamento), estilo_texto)],
        [Paragraph("<b>Número de Pessoas / Fatias:</b>", estilo_texto), Paragraph(num_pessoas_texto, estilo_texto)],
        [Paragraph("<b>Data do Pedido:</b>", estilo_texto), Paragraph(datetime.date.today().strftime('%Y-%m-%d'), estilo_texto)],
    ]

    tabela_cliente = Table(dados_cliente, colWidths=[140, 394])
    tabela_cliente.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#fffdf9')),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor('#f3e5d0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
    ]))

    elementos.append(tabela_cliente)
    elementos.append(Spacer(1, 6))

    elementos.append(Paragraph("Detalhes da Escolha do Cliente", estilo_seccao))

    pessoas_detalhe = html.escape(str(num_pessoas)) if pd.notna(num_pessoas) and str(num_pessoas).strip() != '' else 'A definir'

    detalhes_escolha = (
        f"<b>Projeto / Tema:</b> {html.escape(nome_orcamento)}<br/>"
        f"<b>Para quantas pessoas:</b> {pessoas_detalhe}<br/>"
        "<b>Massa:</b> A definir / Personalizada<br/>"
        "<b>Recheio:</b> A definir / Personalizado<br/>"
        "<b>Cobertura:</b> Buttercream liso / Decoração temática"
    )

    notas_alergenios_val = row.get('NotasAlergenios', '')
    if pd.notna(notas_alergenios_val) and str(notas_alergenios_val).strip() != '':
        detalhes_escolha += f"<br/><b>Notas e Alergénios:</b> {html.escape(str(notas_alergenios_val))}"

    dados_valores = [
        [
            Paragraph(detalhes_escolha, estilo_texto),
            Paragraph(f"<b>Total<br/><font size=13 color='#b85d19'>€{total:.2f}</font></b>", ParagraphStyle('Val', parent=estilo_texto, alignment=1))
        ]
    ]

    tabela_valores = Table(dados_valores, colWidths=[404, 130])
    tabela_valores.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#fffdf9')),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor('#f3e5d0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))

    elementos.append(tabela_valores)
    elementos.append(Spacer(1, 6))

    elementos.append(Paragraph("Normas, Condições e Cuidados", estilo_seccao))

    texto_intro = "Cada bolo é confeccionado artesanalmente, com dedicação e atenção ao detalhe, para tornar cada momento ainda mais especial. Para garantir a melhor experiência, agradeço a leitura das seguintes condições."
    elementos.append(Paragraph(texto_intro, estilo_texto))

    texto_normas = (
        "<b>Encomendas e prazos</b><br/>"
        "As encomendas devem ser feitas com pelo menos 7 dias de antecedência, estando sujeitas à disponibilidade da agenda. Os orçamentos têm validade limitada, indicada no momento do envio.<br/><br/>"
        "<b>Pagamentos</b><br/>"
        "A confirmação da encomenda requer o pagamento de um sinal de 50% do valor total. O valor restante é pago no momento do levantamento ou da entrega, através de MB Way ou dinheiro. A data só fica reservada após a confirmação do pagamento do sinal.<br/><br/>"
        "<b>Levantamento e transporte</b><br/>"
        "As encomendas destinam-se, por norma, a levantamento no local, sendo a morada indicada após a confirmação. As entregas podem ser combinadas pontualmente, mediante disponibilidade e aplicação de uma taxa adicional.<br/>"
        "Após o levantamento, o transporte do bolo é da responsabilidade do cliente. Para evitar danos:<br/>"
        "&bull; Transporte o bolo numa superfície plana, estável e nivelada, preferencialmente no chão do veículo ou numa bagageira plana.<br/>"
        "&bull; Mantenha o veículo fresco e evite a exposição solar direta, travagens bruscas e curvas acentuadas.<br/>"
        "&bull; Não transporte o bolo ao colo nem coloque a caixa inclinada.<br/>"
        "&bull; Evite movimentar ou abrir a caixa durante o transporte.<br/><br/>"
        "<b>Conservação e armazenamento</b><br/>"
        "Para preservar a qualidade, o sabor e a decoração do bolo, é importante seguir os cuidados de conservação indicados no momento do levantamento.<br/>"
        "&bull; Quando necessário, conserve o bolo no frigorífico, especialmente se contiver natas, queijo-creme, fruta fresca ou outros recheios perecíveis.<br/>"
        "&bull; Mantenha-o dentro da caixa, protegido de odores fortes e de possíveis contaminações.<br/>"
        "&bull; Evite a exposição ao calor, à luz solar direta e a mudanças bruscas de temperatura.<br/>"
        "&bull; Não deixe o bolo à temperatura ambiente durante períodos prolongados, sobretudo nos dias mais quentes.<br/>"
        "&bull; Siga as indicações fornecidas pela CáDoces quanto à conservação e ao momento ideal para servir.<br/>"
        "<b>Atenção:</b> o calor, a humidade e o manuseamento inadequado podem comprometer a estabilidade e o aspeto da decoração. A CáDoces não se responsabiliza por danos resultantes de transporte, armazenamento ou conservação inadequados após o levantamento.<br/><br/>"
        "<b>Cancelamentos</b><br/>"
        "Em caso de cancelamento com menos de 48 horas de antecedência, o sinal não será devolvido, nos termos aplicáveis. Caso o cancelamento se deva a um imprevisto da responsabilidade da CáDoces, o valor pago será integralmente devolvido.<br/><br/>"
        "<b>Personalização</b><br/>"
        "Todos os bolos são personalizados e confecionados artesanalmente. Podem ocorrer ligeiras diferenças em relação às referências apresentadas, devido à natureza do trabalho manual, à disponibilidade dos materiais ou às condições climatéricas. Cada criação é única e feita especialmente para si.<br/><br/>"
        "<b>Embalagem</b><br/>"
        "Todos os bolos altos/decorados incluem base de MDF reforçada e caixa alta, adequadas ao seu acondicionamento e transporte. Ainda assim, é essencial manuseá-los com cuidado.<br/><br/>"
        "<b>Alergénios</b><br/>"
        "Os produtos podem conter alergénios, nomeadamente glúten, leite, ovos e frutos de casca rija, ou estar sujeitos a contaminação cruzada, dependendo dos ingredientes e das condições de preparação. Informe sempre sobre quaisquer alergias ou intolerâncias antes de efetuar a encomenda.<br/><br/>"
        "Obrigada por escolher a CáDoces e por confiar numa criação feita com dedicação para os seus momentos especiais.<br/><br/>"
        "<b>Doces que contam histórias. </b>"
    )
    elementos.append(Paragraph(texto_normas, estilo_texto))

    elementos.append(Spacer(1, 10))
    texto_rodape_final = (
        "CáDoces – Cake Design (Braga) &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; Instagram: @cadoces_23<br/>"
        "Email: cadoces023@gmail.com &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; Telemóvel: +351 910 313 162"
    )

    tabela_rodape = Table([[Paragraph(texto_rodape_final, estilo_rodape)]], colWidths=[534])
    tabela_rodape.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#fffdf9')),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor('#f3e5d0')),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
    ]))
    elementos.append(tabela_rodape)

    doc.build(elementos)
    buffer.seek(0)

    return send_file(
        buffer,
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f"orcamento_cadoces_{id_orcamento}.pdf"
    )


@encomendas_bp.route("/encomendas/cronograma")
def cronograma_cozinha():
    df_orc = carregar_dados(TABELA_ORCAMENTOS, COLUNAS_ORCAMENTOS)
    df_enc = carregar_dados(TABELA_ENCOMENDAS, COLUNAS_ENCOMENDAS)

    tarefas = _gerar_tarefas_cronograma(df_orc, df_enc)

    linhas_cronograma = ""
    for t in tarefas:
        badge_cor = "#b85d19"
        if 'Fermentação' in t['tipo'] or 'Preparação' in t['tipo']:
            badge_cor = "#2980b9"
        elif 'Montagem' in t['tipo'] or 'Recheio' in t['tipo']:
            badge_cor = "#d35400"
        elif 'Entrega' in t['tipo'] or 'Cozer' in t['tipo']:
            badge_cor = "#27ae60"

        linhas_cronograma += f"""
        <tr>
            <td data-label="Data" style="font-weight: bold; width: 130px;">{html.escape(t['data'])}</td>
            <td data-label="Fase de Trabalho" style="width: 220px;"><span style="background: {badge_cor}; color: white; padding: 4px 10px; border-radius: 6px; font-size: 12px; font-weight: bold;">{html.escape(t['tipo'])}</span></td>
            <td data-label="Tarefa / Descrição">{t['descricao']}</td>
        </tr>
        """

    if not linhas_cronograma:
        linhas_cronograma = '<tr><td colspan="3" style="text-align: center; color: #888; padding: 30px;">Sem tarefas agendadas no cronograma.</td></tr>'

    html_cronograma = f"""
    <!DOCTYPE html>
    <html lang="pt">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Cronograma de Cozinha - CáDoces</title>
        <style>
            body {{ font-family: Arial, sans-serif; background-color: #fdfbf7; margin: 0; padding: 30px; color: #333; }}
            .container {{ max-width: 1000px; margin: auto; }}
            .header-bar {{ display: flex; justify-content: space-between; align-items: center; background: #fffdf9; padding: 20px 30px; border: 2px solid #f3e5d0; border-radius: 12px; margin-bottom: 25px; gap: 15px; flex-wrap: wrap; }}
            .back-btn {{ text-decoration: none; color: #b85d19; font-size: 16px; font-weight: bold; background: #f9f0e6; padding: 8px 16px; border-radius: 8px; border: 1px solid #f3e5d0; }}
            .content-box {{ background: #fffdf9; border: 2px solid #f3e5d0; border-radius: 12px; padding: 25px; box-shadow: 0 4px 6px rgba(0,0,0,0.02); }}
            table.table-custom {{ width: 100%; border-collapse: collapse; }}
            table.table-custom th {{ background-color: #f9f0e6; color: #8c4410; padding: 14px; text-align: left; border-bottom: 2px solid #f3e5d0; font-size: 14px; }}
            table.table-custom td {{ padding: 14px; border-bottom: 1px solid #f3e5d0; color: #444; font-size: 14px; }}

            @media screen and (max-width: 768px) {{
                body {{ padding: 15px; }}
                .header-bar {{ flex-direction: column; text-align: center; }}
                table.table-custom, table.table-custom thead, table.table-custom tbody, table.table-custom th, table.table-custom td, table.table-custom tr {{
                    display: block;
                }}
                table.table-custom thead tr {{
                    position: absolute;
                    top: -9999px;
                    left: -9999px;
                }}
                table.table-custom tr {{
                    background: #fff;
                    border: 2px solid #f3e5d0;
                    border-radius: 12px;
                    margin-bottom: 15px;
                    padding: 15px;
                }}
                table.table-custom td {{
                    border: none !important;
                    position: relative;
                    padding-left: 50% !important;
                    text-align: right;
                    padding-top: 8px;
                    padding-bottom: 8px;
                }}
                table.table-custom td::before {{
                    position: absolute;
                    left: 15px;
                    width: 45%;
                    padding-right: 10px;
                    white-space: nowrap;
                    text-align: left;
                    font-weight: bold;
                    color: #888;
                    content: attr(data-label);
                }}
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header-bar">
                <a href="/encomendas?tab=orcamentos" class="back-btn">&#8592; Voltar às Encomendas</a>
                <span style="font-size: 18px; font-weight: bold; color: #111;">📋 Cronograma Inteligente de Cozinha</span>
            </div>

            <div class="content-box">
                <p style="margin-top: 0; color: #666; font-size: 14px; margin-bottom: 20px;">Plano adaptado automaticamente: <strong>3 dias antes</strong> para bolos decorados, <strong>fermentação prévia</strong> para massas levedadas, e produção no <strong>próprio dia</strong> para caseirinhos.</p>
                <table class="table-custom">
                    <thead>
                        <tr>
                            <th>Data</th>
                            <th>Fase de Trabalho</th>
                            <th>Tarefa / Descrição</th>
                        </tr>
                    </thead>
                    <tbody>
                        {linhas_cronograma}
                    </tbody>
                </table>
            </div>
        </div>
    </body>
    </html>
    """
    return render_template_string(html_cronograma)


@encomendas_bp.route("/encomendas/calendario")
def vista_calendario():
    ano = int(request.args.get('ano', datetime.datetime.now().year))
    mes = int(request.args.get('mes', datetime.datetime.now().month))

    df_orc = carregar_dados(TABELA_ORCAMENTOS, COLUNAS_ORCAMENTOS)
    df_enc = carregar_dados(TABELA_ENCOMENDAS, COLUNAS_ENCOMENDAS)

    todas_encomendas = []
    for _, r in df_orc.iterrows():
        if str(r.get('Estado', '') or '').strip().lower() == 'cancelado':
            continue
        d = str(r.get('DataEntrega', '') or '').strip()
        if d and d.lower() not in ('nan', 'none', 'nat'):
            todas_encomendas.append({
                'data': d[:10],
                'titulo': str(r.get('Nome', 'Orçamento') or 'Orçamento'),
                'cliente': str(r.get('Cliente', '') or '')
            })

    for _, r in df_enc.iterrows():
        if str(r.get('Estado', '') or '').strip().lower() == 'cancelado':
            continue
        d = str(r.get('DataEntrega', '') or '').strip()
        if d and d.lower() not in ('nan', 'none', 'nat'):
            todas_encomendas.append({
                'data': d[:10],
                'titulo': str(r.get('Nome', 'Encomenda') or 'Encomenda'),
                'cliente': str(r.get('Cliente', '') or '')
            })

    contagem_dias = {}
    for item in todas_encomendas:
        data_key = item['data']
        contagem_dias[data_key] = contagem_dias.get(data_key, 0) + 1

    cal = calendar.Calendar(firstweekday=0)
    dias_mes = cal.monthdayscalendar(ano, mes)
    meses_pt = ["", "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]

    mes_anterior = mes - 1 if mes > 1 else 12
    ano_anterior = ano if mes > 1 else ano - 1
    mes_seguinte = mes + 1 if mes < 12 else 1
    ano_seguinte = ano if mes < 12 else ano + 1

    html_cal = f"""
    <!DOCTYPE html>
    <html lang="pt">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Calendário de Encomendas - CáDoces</title>
        <style>
            body {{ font-family: Arial, sans-serif; background-color: #fdfbf7; margin: 0; padding: 30px; color: #333; }}
            .container {{ max-width: 1100px; margin: auto; }}
            .header-bar {{ display: flex; justify-content: space-between; align-items: center; background: #fffdf9; padding: 20px 30px; border: 2px solid #f3e5d0; border-radius: 12px; margin-bottom: 25px; gap: 15px; flex-wrap: wrap; }}
            .back-btn {{ text-decoration: none; color: #b85d19; font-size: 16px; font-weight: bold; background: #f9f0e6; padding: 8px 16px; border-radius: 8px; border: 1px solid #f3e5d0; }}
            .nav-mes {{ display: flex; align-items: center; gap: 20px; font-size: 20px; font-weight: bold; color: #8c4410; flex-wrap: wrap; justify-content: center; }}
            .nav-mes a {{ text-decoration: none; color: #b85d19; background: #f9f0e6; padding: 6px 14px; border-radius: 8px; font-size: 16px; }}
            .legenda {{ display: flex; gap: 25px; background: #fffdf9; padding: 15px 25px; border-radius: 10px; border: 2px solid #f3e5d0; margin-bottom: 20px; font-size: 14px; align-items: center; flex-wrap: wrap; }}
            .legenda-item {{ display: flex; align-items: center; gap: 8px; font-weight: bold; }}
            .bola {{ width: 16px; height: 16px; border-radius: 50%; display: inline-block; }}
            table.calendario-table {{ width: 100%; border-collapse: collapse; background: #fffdf9; border: 2px solid #f3e5d0; border-radius: 12px; overflow: hidden; box-shadow: 0 4px 6px rgba(0,0,0,0.02); }}
            table.calendario-table th {{ background-color: #f9f0e6; color: #8c4410; padding: 15px; text-align: center; font-size: 15px; border-bottom: 2px solid #f3e5d0; }}
            table.calendario-table td {{ width: 14.28%; height: 110px; vertical-align: top; border: 1px solid #f3e5d0; padding: 8px; position: relative; background: #fffdf9; }}
            table.calendario-table td.outro-mes {{ background: #f9f6f0; color: #bbb; }}
            .dia-numero {{ font-weight: bold; font-size: 14px; color: #444; margin-bottom: 6px; display: block; }}
            .badge-encomendas {{ display: block; padding: 6px 8px; border-radius: 8px; font-size: 12px; font-weight: bold; text-align: center; margin-top: 4px; color: white; }}

            @media screen and (max-width: 768px) {{
                body {{ padding: 15px; }}
                .header-bar {{ flex-direction: column; text-align: center; }}
                table.calendario-table td {{ height: 80px; padding: 4px; font-size: 11px; }}
                .badge-encomendas {{ font-size: 9px; padding: 3px 4px; }}
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header-bar">
                <a href="/encomendas?tab=orcamentos" class="back-btn">&#8592; Voltar às Encomendas</a>
                <div class="nav-mes">
                    <a href="/encomendas/calendario?ano={ano_anterior}&mes={mes_anterior}">&#9664; Mês Anterior</a>
                    <span>{meses_pt[mes]} de {ano}</span>
                    <a href="/encomendas/calendario?ano={ano_seguinte}&mes={mes_seguinte}">Mês Seguinte &#9654;</a>
                </div>
            </div>

            <div class="legenda">
                <span><strong>Capacidade diária (Máximo: 5 encomendas):</strong></span>
                <div class="legenda-item"><span class="bola" style="background: #27ae60;"></span> 1 a 3 (Folgado - Verde)</div>
                <div class="legenda-item"><span class="bola" style="background: #e67e22;"></span> 4 (Atenção - Laranja)</div>
                <div class="legenda-item"><span class="bola" style="background: #c0392b;"></span> 5 (Esgotado - Vermelho)</div>
            </div>

            <table class="calendario-table">
                <thead>
                    <tr>
                        <th>Segunda</th><th>Terça</th><th>Quarta</th><th>Quinta</th><th>Sexta</th><th>Sábado</th><th>Domingo</th>
                    </tr>
                </thead>
                <tbody>
    """

    for semana in dias_mes:
        html_cal += "<tr>"
        for dia in semana:
            if dia == 0:
                html_cal += '<td class="outro-mes"></td>'
            else:
                data_str = f"{ano}-{str(mes).zfill(2)}-{str(dia).zfill(2)}"
                qtd = contagem_dias.get(data_str, 0)

                if qtd == 0:
                    badge_html = ""
                elif qtd <= 3:
                    badge_html = f'<span class="badge-encomendas" style="background: #27ae60;">{qtd} encomenda{"s" if qtd > 1 else ""}</span>'
                elif qtd == 4:
                    badge_html = f'<span class="badge-encomendas" style="background: #e67e22;">4 encomendas</span>'
                else:
                    badge_html = f'<span class="badge-encomendas" style="background: #c0392b;">{qtd} (ESGOTADO)</span>'

                html_cal += f"""
                <td>
                    <span class="dia-numero">{dia}</span>
                    {badge_html}
                </td>
                """
        html_cal += "</tr>"

    html_cal += """
                </tbody>
            </table>
        </div>
    </body>
    </html>
    """
    return render_template_string(html_cal)


@encomendas_bp.route("/encomendas", methods=['GET', 'POST'])
def gerir_encomendas():
    if request.method == 'POST':
        id_editar = request.form.get('id_editar', '').strip()
        nome = (request.form.get('nome') or '').strip()
        cliente = (request.form.get('novo_cliente') or request.form.get('cliente') or '').strip()
        contacto = (request.form.get('contacto') or '').strip()
        data_entrega = (request.form.get('data_entrega') or '').strip()
        total_raw = request.form.get('total_0', request.form.get('total', 0))
        total = _parse_float_seguro(total_raw, 0.0)

        notas_alergenios = (request.form.get('notas_alergenios') or '').strip()
        num_pessoas = (request.form.get('num_pessoas') or '').strip()

        itens_raw_form = request.form.get('itens_json', '[]')
        itens_validados = []
        try:
            opcoes_recebidas = json.loads(itens_raw_form) if itens_raw_form else []
            if isinstance(opcoes_recebidas, list) and len(opcoes_recebidas) > 0:
                if isinstance(opcoes_recebidas[0], dict) and 'itens' in opcoes_recebidas[0]:
                    for op in opcoes_recebidas:
                        for it in (op.get('itens') or []):
                            if isinstance(it, dict):
                                itens_validados.append({
                                    'tipo': str(it.get('tipo', 'material')),
                                    'nome': str(it.get('nome', 'Item')),
                                    'custo': _parse_float_seguro(it.get('custo', 0), 0.0),
                                    'maoObra': _parse_float_seguro(it.get('maoObra', 0), 0.0),
                                    'qtd': _parse_float_seguro(it.get('qtd', 1), 1.0)
                                })
                elif isinstance(opcoes_recebidas[0], dict) and 'nome' in opcoes_recebidas[0]:
                    for it in opcoes_recebidas:
                        itens_validados.append({
                            'tipo': str(it.get('tipo', 'material')),
                            'nome': str(it.get('nome', 'Item')),
                            'custo': _parse_float_seguro(it.get('custo', 0), 0.0),
                            'maoObra': _parse_float_seguro(it.get('maoObra', 0), 0.0),
                            'qtd': _parse_float_seguro(it.get('qtd', 1), 1.0)
                        })
        except Exception:
            itens_validados = []

        itens_json_str = json.dumps(itens_validados, ensure_ascii=False)
        df_orc = carregar_dados(TABELA_ORCAMENTOS, COLUNAS_ORCAMENTOS)
        _, email = _get_user_identity()

        if id_editar:
            updates = {
                'Nome': nome,
                'Cliente': cliente,
                'Contacto': contacto,
                'DataEntrega': data_entrega,
                'Total': total,
                'NotasAlergenios': notas_alergenios,
                'NumPessoas': num_pessoas,
            }
            if itens_validados:
                updates['Itens'] = itens_json_str
            _sb_update_by_id(TABELA_ORCAMENTOS, id_editar, updates)
        else:
            ids_num = pd.to_numeric(df_orc['ID'], errors='coerce') if 'ID' in df_orc.columns and not df_orc.empty else pd.Series(dtype=float)
            novo_id = int(ids_num.max() + 1) if not ids_num.empty and pd.notna(ids_num.max()) else 1

            novo_registo = {
                'ID': novo_id,
                'Nome': nome,
                'Cliente': cliente,
                'Contacto': contacto,
                'Notas': '',
                'Estado': 'Pendente',
                'Total': total,
                'Receita': '',
                'Material': '',
                'MaoObra': '',
                'DespesaExtra': '',
                'DataEntrega': data_entrega,
                'Itens': itens_json_str,
                'NotasAlergenios': notas_alergenios,
                'NumPessoas': num_pessoas,
                'user_email': email,
            }
            _sb_insert(TABELA_ORCAMENTOS, novo_registo)

        return redirect(url_for('encomendas_bp.gerir_encomendas', tab='orcamentos'))

    tab = request.args.get('tab', 'orcamentos')
    pesquisa = request.args.get('q', '').strip().lower()
    filtro_estado = request.args.get('estado', 'todos')

    df_orc = carregar_dados(TABELA_ORCAMENTOS, COLUNAS_ORCAMENTOS)
    df_enc = carregar_dados(TABELA_ENCOMENDAS, COLUNAS_ENCOMENDAS)
    df_rec = carregar_dados(TABELA_RECEITAS, ['ID', 'Nome da Receita', 'Tempo'])
    df_ing = carregar_dados(TABELA_INGREDIENTES, ['ID', 'Nome'])
    df_mob = carregar_dados(TABELA_MAO_OBRA, ['ID', 'Descricao', 'Valor'])
    df_cli = carregar_dados(TABELA_CLIENTES, ['ID', 'Nome', 'Contacto', 'Telefone'])

    num_orc = len(df_orc)
    num_enc = len(df_enc)

    df_enc_filtrado = df_enc
    if pesquisa:
        df_enc_filtrado = df_enc_filtrado[df_enc_filtrado['Cliente'].astype(str).str.lower().str.contains(pesquisa, na=False)]
    if filtro_estado != 'todos':
        df_enc_filtrado = df_enc_filtrado[df_enc_filtrado['Estado'].astype(str).str.lower() == filtro_estado.lower()]

    linhas_orc = ""
    if not df_orc.empty:
        for idx, row in df_orc.iterrows():
            id_orc = row.get('ID', idx)
            estado = str(row.get('Estado', 'Pendente') or 'Pendente')

            if estado == "Aprovado":
                cor_Badge = "#27ae60"
                bg_Badge = "#eafaf1"
            elif estado == "Cancelado":
                cor_Badge = "#c0392b"
                bg_Badge = "#fdedec"
            else:
                cor_Badge = "#b85d19"
                bg_Badge = "#fdf3e3"

            r_nome_raw = str(row.get('Nome', '') or '')
            r_cliente_raw = str(row.get('Cliente', '') or '')
            r_data_raw = str(row.get('DataEntrega', '') or '')
            r_data = r_data_raw[:10] if r_data_raw.lower() not in ('nan', 'none') else ''
            r_total = _parse_float_seguro(row.get('Total', 0), 0.0)

            r_notas_val = row.get('NotasAlergenios', '')
            r_notas_raw = str(r_notas_val).strip() if pd.notna(r_notas_val) and str(r_notas_val).strip().lower() != 'nan' else ''

            r_pessoas_val = row.get('NumPessoas', '')
            r_pessoas_raw = str(r_pessoas_val).strip() if pd.notna(r_pessoas_val) and str(r_pessoas_val).strip().lower() != 'nan' else ''

            telemovel_utilizador = str(session.get('user_telemovel', '') or '').strip()
            email_atual = session.get('user_email', 'admin')
            texto_modelo = FRASE_WHATSAPP_ADMIN if email_atual == 'cadoces023@gmail.com' else FRASE_WHATSAPP_ALUNO

            mensagem_final = texto_modelo.format(cliente=r_cliente_raw, nome=r_nome_raw, valor=r_total)
            msg_whatsapp = urllib.parse.quote(mensagem_final)
            link_whatsapp = f"https://wa.me/{telemovel_utilizador}?text={msg_whatsapp}" if telemovel_utilizador else f"https://wa.me/?text={msg_whatsapp}"

            assunto_email = urllib.parse.quote(f"Orçamento CáDoces - {r_nome_raw}")
            corpo_email = urllib.parse.quote(
                f"Olá {r_cliente_raw},\r\n\r\nSegue em anexo a proposta de orçamento para '{r_nome_raw}' no valor de €{r_total:.2f}.\r\n\r\nObrigada,\r\nCáDoces"
            )
            link_email = f"mailto:?subject={assunto_email}&body={corpo_email}"

            saf_nome = json.dumps(r_nome_raw)
            saf_cliente = json.dumps(r_cliente_raw)
            saf_data = json.dumps(r_data)
            saf_notas = json.dumps(r_notas_raw)
            saf_pessoas = json.dumps(r_pessoas_raw)

            linhas_orc += f"""
            <tr>
                <td data-label="Nome do Orçamento"><strong>{html.escape(r_nome_raw or 'Sem Nome')}</strong></td>
                <td data-label="Cliente">{html.escape(r_cliente_raw or 'Sem Cliente')}</td>
                <td data-label="Nº Pessoas">{html.escape(r_pessoas_raw) if r_pessoas_raw else '-'}</td>
                <td data-label="Valor Total"><strong style="color: #b85d19; font-size: 15px;">€{r_total:.2f}</strong></td>
                <td data-label="Estado"><span style="background: {bg_Badge}; color: {cor_Badge}; padding: 4px 10px; border-radius: 6px; font-weight: bold; font-size: 12px;">{html.escape(estado)}</span></td>
                <td data-label="Ações" style="text-align: right;">
                    <div style="display: flex; align-items: center; gap: 10px; justify-content: flex-end;">
                        <button type="button" onclick='abrirModalEditar({json.dumps(str(id_orc))}, {saf_nome}, {saf_cliente}, {saf_data}, {r_total}, {saf_notas}, {saf_pessoas})' style="background: none; border: none; cursor: pointer; font-size: 16px;" title="Editar">✏️</button>
                        <a href="/encomendas/pdf/{id_orc}" style="color: #b85d19; text-decoration: none; font-size: 16px;" title="Descarregar PDF">📄</a>
                        <a href="{link_whatsapp}" target="_blank" style="color: #27ae60; text-decoration: none; font-size: 16px;" title="Enviar por WhatsApp">💬</a>
                        <a href="{link_email}" style="color: #2980b9; text-decoration: none; font-size: 16px;" title="Enviar por Email">✉️</a>
                        <a href="/encomendas/adicionar_calendario/{id_orc}" style="color: #27ae60; text-decoration: none; font-size: 16px;" title="Calendário .ics">📅</a>
                        <a href="/encomendas/aprovar_orcamento/{id_orc}" style="color: #27ae60; text-decoration: none; font-weight: bold; font-size: 12px; background: #eafaf1; padding: 4px 8px; border-radius: 6px;">✅ Encomenda</a>
                        <a href="/encomendas/apagar_orcamento/{id_orc}" onclick="return confirm('Tem certeza que deseja apagar este orçamento?')" style="color: #c0392b; text-decoration: none; font-size: 16px;" title="Apagar">🗑️</a>
                    </div>
                </td>
            </tr>
            """
    else:
        linhas_orc = '<tr><td colspan="6" style="text-align:center; color:#888; padding: 30px;">Nenhum orçamento registado.</td></tr>'

    linhas_enc = ""
    if not df_enc_filtrado.empty:
        for idx, row in df_enc_filtrado.iterrows():
            id_enc = row.get('ID', idx)
            estado_atual = str(row.get('Estado', 'Aceite') or 'Aceite')
            data_entrega_raw = row.get('DataEntrega', '')
            if pd.isna(data_entrega_raw) or str(data_entrega_raw).strip().lower() in ('nan', 'none', 'nat'):
                data_entrega = ''
            else:
                data_entrega = str(data_entrega_raw).strip()[:10]

            cliente_raw = str(row.get('Cliente', 'Cliente desconhecido') or 'Cliente desconhecido')
            nome_raw = str(row.get('Nome', 'Encomenda') or 'Encomenda')
            valor_val = _parse_float_seguro(row.get('Valor', 0), 0.0)

            notas_raw_val = row.get('NotasAlergenios', '')
            notas_val = str(notas_raw_val).strip() if pd.notna(notas_raw_val) and str(notas_raw_val).strip().lower() != 'nan' else ''

            num_pessoas_raw_val = row.get('NumPessoas', '')
            num_pessoas_val = str(num_pessoas_raw_val).strip() if pd.notna(num_pessoas_raw_val) and str(num_pessoas_raw_val).strip().lower() != 'nan' else ''

            sinal_pago = str(row.get('SinalPago', 'Pendente') or 'Pendente')
            restante_pago = str(row.get('RestantePago', 'Pendente') or 'Pendente')

            bg_sinal = "#27ae60" if sinal_pago == "Pago" else "#e67e22"
            bg_restante = "#27ae60" if restante_pago == "Pago" else "#e67e22"

            bg_select = "#2980b9"
            if estado_atual == "Em Produção":
                bg_select = "#d35400"
            elif estado_atual == "Concluído":
                bg_select = "#27ae60"
            elif estado_atual == "Cancelado":
                bg_select = "#c0392b"

            itens_lista_enc = _parse_itens_json(row.get('Itens', '[]'))
            itens_json_js = json.dumps(itens_lista_enc)

            select_options = "".join([
                f"<option value='{st}' {'selected' if st == estado_atual else ''}>{st}</option>"
                for st in ["Aceite", "Em Produção", "Concluído", "Cancelado"]
            ])

            badge_notas = ""
            if notas_val:
                resumo_notas = html.escape(notas_val[:30] + ('...' if len(notas_val) > 30 else ''))
                badge_notas = (
                    f"<br><span style='font-size: 11px; background: #fdf3e3; color: #b85d19; "
                    f"padding: 2px 6px; border-radius: 4px; display: inline-block; margin-top: 3px;' "
                    f"title='{html.escape(notas_val)}'>⚠️ {resumo_notas}</span>"
                )

            js_cliente = json.dumps(cliente_raw)
            js_nome = json.dumps(nome_raw)
            js_data = json.dumps(data_entrega)
            js_estado = json.dumps(estado_atual)
            js_notas = json.dumps(notas_val)

            linhas_enc += f"""
            <tr>
                <td data-label="Cliente"><strong>{html.escape(cliente_raw)}</strong><br><span style="font-size: 12px; color: #777;">{html.escape(nome_raw)}</span>{badge_notas}</td>
                <td data-label="Data de Entrega">{html.escape(data_entrega)}</td>
                <td data-label="Nº Pessoas">{html.escape(num_pessoas_val) if num_pessoas_val else '-'}</td>
                <td data-label="Estado">
                    <form action="/encomendas/atualizar_estado/{id_enc}" method="POST" style="margin: 0;">
                        <select name="estado" onchange="this.form.submit()" style="background: {bg_select}; color: white; border: none; padding: 6px 12px; border-radius: 8px; font-weight: bold; font-size: 13px; cursor: pointer;">
                            {select_options}
                        </select>
                    </form>
                </td>
                <td data-label="Valor"><strong style="color: #b85d19; font-size: 15px;">€{valor_val:.2f}</strong></td>
                <td data-label="Pagamentos">
                    <form action="/encomendas/atualizar_pagamento/{id_enc}" method="POST" style="display: flex; gap: 6px; margin: 0; justify-content: flex-end;">
                        <select name="sinal_pago" onchange="this.form.submit()" style="background: {bg_sinal}; color: white; border: none; padding: 5px 8px; border-radius: 6px; font-size: 12px; font-weight: bold; cursor: pointer;" title="Sinal 50%">
                            <option value="Pendente" {'selected' if sinal_pago == 'Pendente' else ''}>Sinal: Pendente</option>
                            <option value="Pago" {'selected' if sinal_pago == 'Pago' else ''}>Sinal: Pago</option>
                        </select>
                        <select name="restante_pago" onchange="this.form.submit()" style="background: {bg_restante}; color: white; border: none; padding: 5px 8px; border-radius: 6px; font-size: 12px; font-weight: bold; cursor: pointer;" title="Restante 50%">
                            <option value="Pendente" {'selected' if restante_pago == 'Pendente' else ''}>Restante: Pendente</option>
                            <option value="Pago" {'selected' if restante_pago == 'Pago' else ''}>Restante: Pago</option>
                        </select>
                    </form>
                </td>
                <td data-label="Ações" style="text-align: right;">
                    <div style="display: flex; align-items: center; gap: 14px; justify-content: flex-end;">
                        <button type="button" onclick='abrirModalEditarEncomenda({json.dumps(str(id_enc))}, {js_cliente}, {js_nome}, {js_data}, {valor_val}, {js_notas})' style="background: none; border: none; cursor: pointer; font-size: 16px;" title="Editar">✏️</button>
                        <button type="button" onclick='abrirModalDetalhes({js_cliente}, {js_nome}, {js_data}, {js_estado}, {valor_val}, {itens_json_js}, {js_notas})' style="background: none; border: none; cursor: pointer; font-size: 16px;" title="Ver Detalhes">👁️</button>
                        <a href="/encomendas/duplicar/{id_enc}" style="color: #b85d19; text-decoration: none; font-size: 16px;" title="Repetir / Duplicar Encomenda">🔄</a>
                        <a href="/encomendas/apagar/{id_enc}" onclick="return confirm('Tem certeza que deseja apagar esta encomenda?')" style="color: #c0392b; text-decoration: none; font-size: 16px;" title="Apagar">🗑️</a>
                    </div>
                </td>
            </tr>
            """
    else:
        linhas_enc = '<tr><td colspan="7" style="text-align:center; color:#888; padding: 30px;">Nenhuma encomenda encontrada.</td></tr>'

    opcoes_receitas_html = "<option value=''>Selecione a Receita...</option>"
    if not df_rec.empty:
        for _, r in df_rec.iterrows():
            nome_r = obter_primeiro_valor_valido(r, ['Nome da Receita', 'Nome', 'Receita', 'Título', 'nome'])
            tempo_min = _parse_float_seguro(r.get('Tempo', r.get('Tempo (min)', r.get('tempo', 30))), 30.0)
            custo_mo_calc = (tempo_min / 60.0) * 8.00
            opcoes_receitas_html += f"<option value='{html.escape(nome_r)}'>{html.escape(nome_r)} (€{custo_mo_calc:.2f} Mão de Obra)</option>"

    opcoes_ingredientes_html = "<option value=''>Selecione o Material...</option>"
    if not df_ing.empty:
        for _, i in df_ing.iterrows():
            nome_i = obter_primeiro_valor_valido(i, ['Nome', 'Ingrediente', 'Designação', 'Material', 'Artigo', 'Descrição', 'nome'])
            opcoes_ingredientes_html += f"<option value='{html.escape(nome_i)}'>{html.escape(nome_i)}</option>"

    opcoes_mao_obra_html = "<option value=''>Selecione Mão de Obra...</option>"
    if not df_mob.empty:
        for _, mo in df_mob.iterrows():
            nome_mo = obter_primeiro_valor_valido(mo, ['Descricao', 'Descrição', 'Funcao', 'Função', 'Nome', 'Tipo'])
            opcoes_mao_obra_html += f"<option value='{html.escape(nome_mo)}'>{html.escape(nome_mo)}</option>"

    opcoes_clientes_html = "<option value=''>Selecione o Cliente...</option>"
    if not df_cli.empty:
        for _, c in df_cli.iterrows():
            nome_c = obter_primeiro_valor_valido(c, ['Nome', 'Cliente', 'Nome do Cliente', 'nome'])
            opcoes_clientes_html += f"<option value='{html.escape(nome_c)}'>{html.escape(nome_c)}</option>"

    filtros_estado_html = ""
    if tab == 'encomendas':
        estados_possiveis = [('todos', 'Todos'), ('Aceite', 'Aceite'), ('Em Produção', 'Em Produção'), ('Concluído', 'Concluído'), ('Cancelado', 'Cancelado')]
        botoes_estado = ""
        for val_st, label_st in estados_possiveis:
            ativo = 'background: #dfa673; color: white;' if filtro_estado.lower() == val_st.lower() else 'background: #fff; color: #444;'
            botoes_estado += (
                f'<a href="/encomendas?tab=encomendas&estado={urllib.parse.quote(val_st)}&q={urllib.parse.quote(pesquisa)}" '
                f'style="{ativo} text-decoration: none; padding: 6px 14px; border-radius: 8px; border: 1px solid #f3e5d0; font-size: 13px; font-weight: bold;">'
                f'{html.escape(label_st)}</a>'
            )

        filtros_estado_html = f"""
        <div style="display: flex; gap: 8px; align-items: center; margin-bottom: 15px; flex-wrap: wrap;">
            <span style="font-size: 13px; font-weight: bold; color: #666;">Filtrar por Estado:</span>
            {botoes_estado}
        </div>
        """

    conteudo_tab = f"""
    <div class="content-box">
        <table class="table-custom">
            <thead>
                <tr>
                    <th>Nome do Orçamento</th>
                    <th>Cliente</th>
                    <th>Nº Pessoas</th>
                    <th>Valor Total</th>
                    <th>Estado</th>
                    <th style="text-align: right;">Ações</th>
                </tr>
            </thead>
            <tbody>
                {linhas_orc}
            </tbody>
        </table>
    </div>
    """ if tab == 'orcamentos' else f"""
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 15px; gap: 15px; flex-wrap: wrap;">
        <div class="search-bar-container" style="flex: 1; margin-bottom: 0;">
            <form method="GET" action="/encomendas" style="display: flex; gap: 10px; width: 100%;">
                <input type="hidden" name="tab" value="encomendas">
                <input type="hidden" name="estado" value="{html.escape(filtro_estado)}">
                <input type="text" name="q" class="form-control" placeholder="🔍 Pesquisar por cliente..." value="{html.escape(pesquisa)}" style="background: #fffdf9;">
            </form>
        </div>
        <a href="/encomendas/folha_cozinha" class="btn-outline" style="background: #fffdf9; border: 2px solid #dfa673; color: #b85d19; padding: 10px 16px; border-radius: 8px; text-decoration: none; font-weight: bold; display: flex; align-items: center; gap: 6px;" target="_blank">🖨️ Folha de Cozinha</a>
    </div>
    {filtros_estado_html}
    <div class="content-box">
        <table class="table-custom">
            <thead>
                <tr>
                    <th>Cliente</th>
                    <th>Data de Entrega</th>
                    <th>Nº Pessoas</th>
                    <th>Estado</th>
                    <th>Valor</th>
                    <th style="text-align: right;">Pagamentos (Sinal / Restante)</th>
                    <th style="text-align: right;">Ações</th>
                </tr>
            </thead>
            <tbody>
                {linhas_enc}
            </tbody>
        </table>
    </div>
    """

    return render_template_string("""
    <!DOCTYPE html>
    <html lang="pt">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>CáDoces - Orçamentos e Encomendas</title>
        <style>
            body { font-family: Arial, sans-serif; background-color: #fdfbf7; margin: 0; padding: 30px; }
            .container { max-width: 1100px; margin: auto; }
            .header-bar { display: flex; justify-content: space-between; align-items: center; background: #fffdf9; padding: 20px 30px; border: 2px solid #f3e5d0; border-radius: 12px; margin-bottom: 25px; gap: 15px; flex-wrap: wrap; }
            .header-left { display: flex; align-items: center; gap: 20px; }
            .back-btn { text-decoration: none; color: #b85d19; font-size: 22px; font-weight: bold; background: #f9f0e6; padding: 8px 14px; border-radius: 8px; }
            h1 { margin: 0; color: #111; font-size: 24px; }
            p.sub { margin: 5px 0 0 0; color: #666; font-size: 14px; }
            .btn-primary { background: #dfa673; color: #fff; border: none; padding: 12px 20px; border-radius: 8px; cursor: pointer; font-weight: bold; text-decoration: none; display: flex; align-items: center; gap: 6px; font-size: 14px; width: fit-content; }
            .btn-primary:hover { background: #c8915f; }
            .top-actions { display: flex; gap: 15px; align-items: center; flex-wrap: wrap; }
            .btn-outline { background: #fff; border: 2px solid #f3e5d0; color: #444; padding: 10px 16px; border-radius: 8px; cursor: pointer; font-weight: bold; text-decoration: none; font-size: 14px; display: flex; align-items: center; gap: 6px; }
            .tabs-nav { display: flex; gap: 10px; background: #f3e5d0; padding: 6px; border-radius: 12px; width: fit-content; margin-bottom: 20px; flex-wrap: wrap; }
            .tab-btn { background: transparent; border: none; padding: 10px 20px; border-radius: 8px; font-weight: bold; color: #666; cursor: pointer; text-decoration: none; font-size: 14px; display: flex; align-items: center; gap: 8px; }
            .tab-btn.active { background: #fffdf9; color: #111; box-shadow: 0 2px 4px rgba(0,0,0,0.05); }
            .search-bar-container { margin-bottom: 20px; }
            .content-box { background: #fffdf9; border: 2px solid #f3e5d0; border-radius: 12px; padding: 25px; box-shadow: 0 4px 6px rgba(0,0,0,0.02); }
            table.table-custom { width: 100%; border-collapse: collapse; }
            table.table-custom th { background-color: #f9f0e6; color: #8c4410; padding: 12px; text-align: left; border-bottom: 2px solid #f3e5d0; }
            table.table-custom td { padding: 12px; border-bottom: 1px solid #f3e5d0; color: #444; }

            .modal { display: none; position: fixed; z-index: 1000; left: 0; top: 0; width: 100%; height: 100%; background-color: rgba(0,0,0,0.4); overflow-y: auto; padding: 40px 0; }
            .modal-content { background-color: #fffdf9; margin: auto; padding: 30px; border: 2px solid #f3e5d0; width: 90%; max-width: 850px; border-radius: 14px; box-shadow: 0 5px 15px rgba(0,0,0,0.1); position: relative; box-sizing: border-box; }
            .close-btn { position: absolute; right: 20px; top: 20px; font-size: 18px; cursor: pointer; color: #888; font-weight: bold; background: #f9f0e6; width: 32px; height: 32px; border-radius: 50%; display: flex; align-items: center; justify-content: center; border: 1px solid #f3e5d0; }
            .form-group { margin-bottom: 18px; }
            .form-group label { display: block; font-weight: bold; color: #222; margin-bottom: 6px; font-size: 13px; }
            .form-control { width: 100%; padding: 10px 12px; border: 2px solid #f3e5d0; border-radius: 8px; background: #fff; font-size: 14px; box-sizing: border-box; outline: none; }
            .form-control:focus { border-color: #dfa673; }

            .opcao-card { background: #fffdf9; border: 2px solid #f3e5d0; border-radius: 12px; padding: 20px; margin-bottom: 20px; position: relative; }
            .grid-4 { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 15px; }

            .badge-tipo-item { display: inline-flex; align-items: center; gap: 5px; padding: 4px 10px; border-radius: 6px; font-size: 12px; font-weight: bold; }
            .badge-despesa { background: #eafaf1; color: #27ae60; border: 1px solid #a9dfbf; }
            .badge-material { background: #fef9e7; color: #d4ac0d; border: 1px solid #f9e79f; }
            .badge-maoobra { background: #e8f8f5; color: #117864; border: 1px solid #a3e4d7; }

            .summary-box { display: flex; justify-content: space-between; align-items: flex-start; border-top: 1px solid #f3e5d0; padding-top: 15px; margin-top: 15px; flex-wrap: wrap; gap: 15px; }
            .summary-left { font-size: 13px; color: #555; line-height: 1.6; flex: 1; }
            .modal-footer { display: flex; justify-content: flex-end; gap: 12px; border-top: 2px solid #f3e5d0; padding-top: 20px; margin-top: 20px; flex-wrap: wrap; }
            .btn-secondary { background: #fff; border: 2px solid #f3e5d0; color: #444; padding: 10px 20px; border-radius: 8px; cursor: pointer; font-weight: bold; }
            .btn-small-acao { background: #f9f0e6; color: #8c4410; border: 1px solid #f3e5d0; padding: 6px 14px; border-radius: 8px; font-weight: bold; font-size: 13px; cursor: pointer; text-decoration: none; display: inline-flex; align-items: center; gap: 6px; }
            .btn-small-acao:hover { background: #f3e5d0; }
            .btn-ver-mais { background: #fff; border: 1px solid #f3e5d0; color: #333; padding: 6px 14px; border-radius: 8px; cursor: pointer; font-size: 13px; font-weight: bold; display: inline-flex; align-items: center; gap: 6px; margin-top: 10px; }
            .btn-ver-mais:hover { background: #f9f0e6; }

            @media screen and (max-width: 768px) {
                body { padding: 15px; }
                .header-bar { flex-direction: column; text-align: center; }
                .grid-4 { grid-template-columns: 1fr; }
                table.table-custom, table.table-custom thead, table.table-custom tbody, table.table-custom th, table.table-custom td, table.table-custom tr {
                    display: block;
                }
                table.table-custom thead tr {
                    position: absolute;
                    top: -9999px;
                    left: -9999px;
                }
                table.table-custom tr {
                    background: #fff;
                    border: 2px solid #f3e5d0;
                    border-radius: 12px;
                    margin-bottom: 15px;
                    padding: 15px;
                }
                table.table-custom td {
                    border: none !important;
                    position: relative;
                    padding-left: 55% !important;
                    text-align: right;
                    padding-top: 8px;
                    padding-bottom: 8px;
                }
                table.table-custom td::before {
                    position: absolute;
                    left: 15px;
                    width: 45%;
                    padding-right: 10px;
                    white-space: nowrap;
                    text-align: left;
                    font-weight: bold;
                    color: #888;
                    content: attr(data-label);
                }
            }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header-bar">
                <div class="header-left">
                    <a href="/" class="back-btn">&#8592;</a>
                    <div>
                        <h1>Encomendas</h1>
                        <p class="sub">Gerencie as suas encomendas</p>
                    </div>
                </div>
                <div class="top-actions">
                    <button class="btn-primary" onclick="abrirModalCriar()">+ Novo Orçamento</button>
                </div>
            </div>

            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; flex-wrap: wrap; gap: 15px;">
                <div class="tabs-nav" style="margin-bottom: 0;">
                    <a href="/encomendas?tab=orcamentos" class="tab-btn {% if tab == 'orcamentos' %}active{% endif %}">📄 Orçamentos ({{num_orc}})</a>
                    <a href="/encomendas?tab=encomendas" class="tab-btn {% if tab == 'encomendas' %}active{% endif %}">🛍 Encomendas ({{num_enc}})</a>
                </div>
                <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                    <a href="/encomendas/cronograma" class="btn-outline">📋 Cronograma de Cozinha</a>
                    <a href="/encomendas/calendario" class="btn-outline">📅 Calendário</a>
                </div>
            </div>

            {{conteudo_tab | safe}}
        </div>

        <!-- MODAL EDITAR ENCOMENDA -->
        <div id="modalEditarEncomenda" class="modal">
            <div class="modal-content" style="max-width: 500px;">
                <span class="close-btn" onclick="fecharModalEditarEncomenda()">&times;</span>
                <h3 style="margin-top:0; color:#8c4410; font-size:20px;">Editar Encomenda</h3>
                <form id="formEditarEncomenda" method="POST">
                    <div class="form-group">
                        <label>Cliente</label>
                        <input type="text" name="cliente" id="edit_enc_cliente" class="form-control" required>
                    </div>
                    <div class="form-group">
                        <label>Nome / Tema</label>
                        <input type="text" name="nome" id="edit_enc_nome" class="form-control" required>
                    </div>
                    <div class="form-group">
                        <label>Data de Entrega</label>
                        <input type="date" name="data_entrega" id="edit_enc_data" class="form-control" required>
                    </div>
                    <div class="form-group">
                        <label>Valor (€)</label>
                        <input type="text" inputmode="decimal" name="total" id="edit_enc_valor" class="form-control" required>
                    </div>
                    <div class="form-group">
                        <label>⚠️ Notas Especiais / Alergénios</label>
                        <textarea name="notas_alergenios" id="edit_enc_notas" class="form-control" rows="2" placeholder="Ex: Alergia a frutos secos, menos açúcar..."></textarea>
                    </div>
                    <div class="modal-footer">
                        <button type="button" class="btn-secondary" onclick="fecharModalEditarEncomenda()">Cancelar</button>
                        <button type="submit" class="btn-primary">Guardar Alterações</button>
                    </div>
                </form>
            </div>
        </div>

        <!-- MODAL DETALHES DA ENCOMENDA -->
        <div id="modalDetalhes" class="modal">
            <div class="modal-content" style="max-width: 600px;">
                <span class="close-btn" onclick="fecharModalDetalhes()">&times;</span>
                <h3 id="detalheNomeTema" style="margin:0 0 10px 0; color:#8c4410; font-size:20px;">Detalhes da Encomenda</h3>
                <p style="margin:4px 0; color:#333;"><strong>Cliente:</strong> <span id="detalheCliente"></span></p>
                <p style="margin:4px 0; color:#333;"><strong>Data de Entrega:</strong> <span id="detalheData"></span></p>
                <p style="margin:4px 0 10px 0; color:#333;"><strong>Estado:</strong> <span id="detalheEstado" style="background:#27ae60; color:white; padding:3px 8px; border-radius:6px; font-size:12px;"></span></p>
                <div id="detalheNotasBox" style="background: #fdf3e3; border: 1px solid #f3e5d0; padding: 10px; border-radius: 8px; margin-bottom: 15px; display: none;">
                    <strong style="color: #b85d19; font-size: 13px;">⚠️ Notas / Alergénios:</strong>
                    <p id="detalheNotasTexto" style="margin: 4px 0 0 0; font-size: 13px; color: #444;"></p>
                </div>

                <h4 style="border-bottom: 1px solid #f3e5d0; padding-bottom: 6px; color: #444; margin-bottom: 10px;">Itens da Encomenda</h4>
                <div id="detalheItensLista" style="max-height: 200px; overflow-y: auto; margin-bottom: 15px;"></div>

                <div style="border-top: 1px solid #f3e5d0; padding-top: 10px; font-size: 15px;">
                    <p style="margin:4px 0;">Custo Total: <strong id="detalheCusto">€0.00</strong></p>
                    <p style="margin:4px 0; font-size:18px; color:#b85d19;">Total a Receber: <strong id="detalheTotal">€0.00</strong></p>
                    <p style="margin:4px 0; color:#27ae60;">Lucro: <strong id="detalheLucro">€0.00</strong></p>
                </div>
            </div>
        </div>

        <!-- MODAL NOVO / EDITAR ORÇAMENTO -->
        <div id="modalOrcamento" class="modal">
            <div class="modal-content">
                <span class="close-btn" onclick="fecharModalCriar()">&times;</span>

                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; flex-wrap: wrap; gap: 10px;">
                    <h2 id="modalTitulo" style="margin:0; color:#111; font-size:22px;">Novo Orçamento</h2>
                    <button type="button" class="btn-small-acao" onclick="adicionarOpcaoOrcamento()">+ Opção</button>
                </div>

                <form id="formOrcamento" action="/encomendas" method="POST">
                    <input type="hidden" name="id_editar" id="id_editar">
                    <input type="hidden" name="itens_json" id="itens_json_input" value="[]">

                    <div style="display: flex; gap: 15px; flex-wrap: wrap;">
                        <div class="form-group" style="flex: 2; min-width: 200px;">
                            <label>Nome do Orçamento / Tema *</label>
                            <input type="text" name="nome" id="input_nome" class="form-control" placeholder="Ex: Bolo de aniversário" required style="border-color: #dfa673;">
                        </div>
                        <div class="form-group" style="flex: 1; min-width: 150px;">
                            <label>👥 Nº de Pessoas / Fatias</label>
                            <input type="text" name="num_pessoas" id="input_num_pessoas" class="form-control" placeholder="Ex: 15-20 pessoas">
                        </div>
                    </div>

                    <div class="form-group">
                        <label>👤 Cliente</label>
                        <select name="cliente" id="select_cliente" class="form-control">
                            {{ opcoes_clientes_html | safe }}
                        </select>
                    </div>

                    <div style="display: flex; gap: 15px; flex-wrap: wrap;">
                        <div class="form-group" style="flex:1; min-width: 200px;">
                            <label>Novo Cliente (se não estiver na lista)</label>
                            <input type="text" name="novo_cliente" id="input_novo_cliente" class="form-control" placeholder="Nome de novo cliente...">
                        </div>
                        <div class="form-group" style="flex:1; min-width: 200px;">
                            <label>Contacto</label>
                            <input type="text" name="contacto" id="input_contacto" class="form-control" placeholder="Telemóvel / Email...">
                        </div>
                    </div>

                    <div class="form-group">
                        <label>Data de Entrega</label>
                        <input type="date" name="data_entrega" id="input_data" class="form-control">
                    </div>

                    <div class="form-group">
                        <label>⚠️ Notas Especiais / Alergénios (Geral para o Orçamento/PDF)</label>
                        <textarea name="notas_alergenios" id="input_notas" class="form-control" rows="2" placeholder="Ex: Alergia a frutos secos, sem açúcar..."></textarea>
                    </div>

                    <div id="contentorOpcoes"></div>

                    <div class="modal-footer">
                        <button type="button" class="btn-secondary" onclick="fecharModalCriar()">Cancelar</button>
                        <button type="submit" id="btnSalvarOrcamento" class="btn-primary">Criar Orçamento</button>
                    </div>
                </form>
            </div>
        </div>

        <!-- MODAL DISTRIBUIÇÃO DE CUSTOS -->
        <div id="modalDistribuicao" class="modal">
            <div class="modal-content" style="max-width: 600px;">
                <span class="close-btn" onclick="fecharModalDistribuicao()">&times;</span>
                <h2 style="margin-top:0; color:#111; font-size:20px; font-family: serif;">Distribuição de Custos</h2>

                <div style="text-align: center; margin: 20px 0;">
                    <div id="graficoDonutContainer" style="position: relative; width: 220px; height: 220px; margin: auto;">
                        <svg width="220" height="220" viewBox="0 0 42 42" style="transform: rotate(-90deg);">
                            <circle cx="21" cy="21" r="15.91549430918954" fill="transparent" stroke="#f3e5d0" stroke-width="7"></circle>
                            <circle id="circuloIngredientes" cx="21" cy="21" r="15.91549430918954" fill="transparent" stroke="#f1c40f" stroke-width="7" stroke-dasharray="0 100"></circle>
                            <circle id="circuloFixos" cx="21" cy="21" r="15.91549430918954" fill="transparent" stroke="#3498db" stroke-width="7" stroke-dasharray="0 100" stroke-dashoffset="0"></circle>
                        </svg>
                        <div id="centroDonutTexto" style="position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%); font-weight: bold; font-size: 16px; color: #333;"></div>
                    </div>
                </div>

                <div style="border-top: 1px solid #f3e5d0; padding-top: 15px;">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; font-size: 14px;">
                        <span style="display: flex; align-items: center; gap: 8px;"><span style="width: 12px; height: 12px; border-radius: 50%; background: #f1c40f; display: inline-block;"></span> Ingredientes & Materiais</span>
                        <strong id="valIngredientesModal">€0.00 (0.0%)</strong>
                    </div>
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 15px; font-size: 14px;">
                        <span style="display: flex; align-items: center; gap: 8px;"><span style="width: 12px; height: 12px; border-radius: 50%; background: #3498db; display: inline-block;"></span> Custos Fixos & Mão de Obra</span>
                        <strong id="valFixosModal">€0.00 (0.0%)</strong>
                    </div>
                    <div style="display: flex; justify-content: space-between; align-items: center; border-top: 1px solid #f3e5d0; padding-top: 12px; font-size: 16px;">
                        <strong>Total:</strong>
                        <strong id="valTotalModal" style="color: #b85d19;">€0.00</strong>
                    </div>
                </div>
            </div>
        </div>

        <script>
            let opcoesOrcamento = [];

            const htmlReceitas = `{{ opcoes_receitas_html | safe }}`;
            const htmlIngredientes = `{{ opcoes_ingredientes_html | safe }}`;
            const htmlMaoObra = `{{ opcoes_mao_obra_html | safe }}`;

            function sincronizarItensJson() {
                const inputHidden = document.getElementById('itens_json_input');
                if (inputHidden) {
                    inputHidden.value = JSON.stringify(opcoesOrcamento);
                }
            }

            document.getElementById('formOrcamento').addEventListener('submit', function() {
                sincizarItensJson();
            });

            function abrirModalEditarEncomenda(id, cliente, nome, data, valor, notas) {
                document.getElementById('formEditarEncomenda').action = "/encomendas/editar_encomenda/" + id;
                document.getElementById('edit_enc_cliente').value = cliente;
                document.getElementById('edit_enc_nome').value = nome;
                document.getElementById('edit_enc_data').value = data;
                document.getElementById('edit_enc_valor').value = valor;
                document.getElementById('edit_enc_notas').value = notas || '';
                document.getElementById('modalEditarEncomenda').style.display = 'block';
            }

            function fecharModalEditarEncomenda() {
                document.getElementById('modalEditarEncomenda').style.display = 'none';
            }

            function abrirModalDetalhes(cliente, nome, data, estado, valor, itens, notas) {
                document.getElementById('detalheCliente').innerText = cliente;
                document.getElementById('detalheNomeTema').innerText = nome || "Encomenda CáDoces";
                document.getElementById('detalheData').innerText = data;
                document.getElementById('detalheEstado').innerText = estado;
                document.getElementById('detalheTotal').innerText = '€' + Number(valor || 0).toFixed(2);

                if (notas && notas.trim() !== '') {
                    document.getElementById('detalheNotasTexto').innerText = notas;
                    document.getElementById('detalheNotasBox').style.display = 'block';
                } else {
                    document.getElementById('detalheNotasBox').style.display = 'none';
                }

                let itensHtml = '';
                let custoTotal = 0;
                if (Array.isArray(itens) && itens.length > 0) {
                    itens.forEach(item => {
                        let qtd = Number(item.qtd || 1);
                        let custoUnit = Number(item.custo || 0) + Number(item.maoObra || 0);
                        let sub = custoUnit * qtd;
                        custoTotal += sub;
                        itensHtml += `<div style="background:#fff; border:1px solid #f3e5d0; padding:6px 10px; border-radius:6px; margin-bottom:6px; display:flex; justify-content:space-between; font-size:13px;"><span>${item.nome || 'Item'} × ${qtd}</span><strong>€${sub.toFixed(2)}</strong></div>`;
                    });
                } else {
                    itensHtml = '<p style="color:#777; font-size:13px;">Sem itens registados detalhadamente.</p>';
                }

                document.getElementById('detalheItensLista').innerHTML = itensHtml;
                document.getElementById('detalheCusto').innerText = '€' + custoTotal.toFixed(2);
                document.getElementById('detalheLucro').innerText = '€' + (Number(valor || 0) - custoTotal).toFixed(2);
                document.getElementById('modalDetalhes').style.display = 'block';
            }

            function fecharModalDetalhes() {
                document.getElementById('modalDetalhes').style.display = 'none';
            }

            function abrirModalCriar() {
                document.getElementById('modalTitulo').innerText = "Novo Orçamento";
                document.getElementById('btnSalvarOrcamento').innerText = "Criar Orçamento";
                document.getElementById('id_editar').value = "";
                document.getElementById('input_nome').value = "";
                document.getElementById('input_num_pessoas').value = "";
                document.getElementById('select_cliente').value = "";
                document.getElementById('input_novo_cliente').value = "";
                document.getElementById('input_contacto').value = "";
                document.getElementById('input_data').value = "";
                document.getElementById('input_notas').value = "";

                document.getElementById('modalOrcamento').style.display = 'block';
                opcoesOrcamento = [];
                adicionarOpcaoOrcamento();
            }

            function abrirModalEditar(id, nome, cliente, dataEntrega, totalVenda, notas, numPessoas) {
                document.getElementById('modalTitulo').innerText = "Editar Orçamento #" + id;
                document.getElementById('btnSalvarOrcamento').innerText = "Guardar Alterações";
                document.getElementById('id_editar').value = id;
                document.getElementById('input_nome').value = nome;
                document.getElementById('input_num_pessoas').value = numPessoas || '';
                document.getElementById('select_cliente').value = cliente;
                document.getElementById('input_novo_cliente').value = "";
                document.getElementById('input_contacto').value = "";
                document.getElementById('input_data').value = dataEntrega;
                document.getElementById('input_notas').value = notas || '';

                document.getElementById('modalOrcamento').style.display = 'block';
                opcoesOrcamento = [{
                    itens: [],
                    precoVenda: parseFloat(totalVenda) || 0
                }];
                renderizarOpcoes();
            }

            function fecharModalCriar() {
                document.getElementById('modalOrcamento').style.display = 'none';
            }

            function abrirModalDistribuicao(opIdx) {
                let opcao = opcoesOrcamento[opIdx];
                let totalIngredientes = 0;
                let totalOutros = 0;

                opcao.itens.forEach(item => {
                    let sub = (Number(item.custo || 0) + Number(item.maoObra || 0)) * Number(item.qtd || 1);
                    if (item.tipo === 'receita' || item.tipo === 'material') {
                        totalIngredientes += sub;
                    } else {
                        totalOutros += sub;
                    }
                });

                let custoTotal = totalIngredientes + totalOutros;
                let pctIng = custoTotal > 0 ? (totalIngredientes / custoTotal) * 100 : 0;
                let pctOutros = custoTotal > 0 ? (totalOutros / custoTotal) * 100 : 0;

                document.getElementById('valIngredientesModal').innerText = `€${totalIngredientes.toFixed(2)} (${pctIng.toFixed(1)}%)`;
                document.getElementById('valFixosModal').innerText = `€${totalOutros.toFixed(2)} (${pctOutros.toFixed(1)}%)`;
                document.getElementById('valTotalModal').innerText = `€${custoTotal.toFixed(2)}`;

                let circIng = document.getElementById('circuloIngredientes');
                let circFix = document.getElementById('circuloFixos');

                circIng.setAttribute('stroke-dasharray', `${pctIng} ${100 - pctIng}`);
                circFix.setAttribute('stroke-dasharray', `${pctOutros} ${100 - pctOutros}`);
                circFix.setAttribute('stroke-dashoffset', `-${pctIng}`);

                document.getElementById('modalDistribuicao').style.display = 'block';
            }

            function fecharModalDistribuicao() {
                document.getElementById('modalDistribuicao').style.display = 'none';
            }

            function adicionarOpcaoOrcamento() {
                opcoesOrcamento.push({
                    itens: [],
                    precoVenda: 0
                });
                renderizarOpcoes();
            }

            function removerOpcao(index) {
                if (opcoesOrcamento.length === 1) {
                    alert("O orçamento deve ter pelo menos uma opção.");
                    return;
                }
                opcoesOrcamento.splice(index, 1);
                renderizarOpcoes();
            }

            async function selecionarItemOpcao(opcaoIndex, tipo, selectElement) {
                let nome = selectElement.value;
                if (!nome) return;
                try {
                    let response = await fetch(`/api/item/detalhes?tipo=${tipo}&nome=${encodeURIComponent(nome)}`);
                    let data = await response.json();

                    opcoesOrcamento[opcaoIndex].itens.push({
                        tipo: tipo,
                        nome: nome,
                        custo: Number(data.custo !== undefined ? data.custo : 5.00),
                        maoObra: Number(data.mao_obra !== undefined ? data.mao_obra : 0.00),
                        qtd: 1
                    });
                    selectElement.value = "";
                    renderizarOpcoes();
                } catch (e) {
                    console.error("Erro ao adicionar item:", e);
                }
            }

            function adicionarDespesaOpcao(opcaoIndex, valor) {
                let val = parseFloat(String(valor).replace(',', '.')) || 0;
                if (val > 0) {
                    opcoesOrcamento[opcaoIndex].itens.push({
                        tipo: 'despesa',
                        nome: 'Despesa Extra',
                        custo: val,
                        maoObra: 0.00,
                        qtd: 1
                    });
                    renderizarOpcoes();
                }
            }

            function removerItemOpcao(opcaoIndex, itemIndex) {
                opcoesOrcamento[opcaoIndex].itens.splice(itemIndex, 1);
                renderizarOpcoes();
            }

            function atualizarQtdOpcao(opcaoIndex, itemIndex, novaQtd) {
                let q = parseFloat(novaQtd);
                opcoesOrcamento[opcaoIndex].itens[itemIndex].qtd = (!isNaN(q) && q > 0) ? q : 1;
                renderizarOpcoes();
            }

            function atualizarPrecoVenda(opcaoIndex, novoPreco) {
                let valorLimpo = String(novoPreco).replace(',', '.');
                opcoesOrcamento[opcaoIndex].precoVenda = valorLimpo === '' ? '' : (parseFloat(valorLimpo) || 0);
                sincizarItensJson();

                let opcao = opcoesOrcamento[opcaoIndex];
                let totalIngredientes = 0;
                let totalDespesas = 0;
                let totalMaoObra = 0;

                opcao.itens.forEach(item => {
                    let qtd = Number(item.qtd || 1);
                    let sub = Number(item.custo || 0) * qtd;
                    let subMO = Number(item.maoObra || 0) * qtd;
                    if (item.tipo === 'receita') {
                        totalIngredientes += sub;
                        totalMaoObra += subMO;
                    } else if (item.tipo === 'material') {
                        totalIngredientes += sub;
                    } else if (item.tipo === 'despesa') {
                        totalDespesas += sub;
                    } else if (item.tipo === 'mao_obra') {
                        totalMaoObra += sub;
                    }
                });

                let precoVendaNum = typeof opcao.precoVenda === 'string' ? (parseFloat(opcao.precoVenda.replace(',', '.')) || 0) : (opcao.precoVenda || 0);
                let custoTotal = totalIngredientes + totalDespesas + totalMaoObra;
                let lucro = precoVendaNum - custoTotal;
                let margem = precoVendaNum > 0 ? (lucro / precoVendaNum) * 100 : 0;

                let card = document.querySelectorAll('.opcao-card')[opcaoIndex];
                if (card) {
                    let summaryLeft = card.querySelector('.summary-left');
                    if (summaryLeft) {
                        let alertaHtml = '';
                        if (precoVendaNum > 0 && margem < 35) {
                            alertaHtml = `<div style="background: #fdedec; color: #c0392b; border: 1px solid #f5b7b1; padding: 6px 10px; border-radius: 6px; font-size: 12px; font-weight: bold; margin-top: 8px;">⚠️ Atenção: Margem de lucro abaixo de 35% (${margem.toFixed(1)}%)!</div>`;
                        }

                        summaryLeft.innerHTML = `
                            Ingredientes & Materiais: €${totalIngredientes.toFixed(2)}<br>
                            Custos Fixos & Despesas: €${totalDespesas.toFixed(2)}<br>
                            Mão de Obra (Automática): €${totalMaoObra.toFixed(2)}<br><br>
                            <strong>Custo Total: €${custoTotal.toFixed(2)}</strong><br>
                            Lucro: €${lucro.toFixed(2)} <span style="color: ${lucro >= 0 ? '#27ae60' : '#c0392b'};">(${margem.toFixed(1)}%)</span><br>
                            % Margem: <span style="color: ${margem >= 0 ? '#27ae60' : '#c0392b'};">${margem.toFixed(1)}%</span>
                            ${alertaHtml}
                            <div style="margin-top: 8px;">
                                <button type="button" class="btn-ver-mais" onclick="abrirModalDistribuicao(${opcaoIndex})">
                                    ⏱ Ver mais
                                </button>
                            </div>
                        `;
                    }
                }
            }

            function renderizarOpcoes() {
                sincizarItensJson();
                let html = '';
                opcoesOrcamento.forEach((opcao, opIdx) => {
                    let totalIngredientes = 0;
                    let totalDespesas = 0;
                    let totalMaoObra = 0;

                    let itensHtml = '';
                    opcao.itens.forEach((item, itemIdx) => {
                        let qtd = Number(item.qtd || 1);
                        let subtotal = Number(item.custo || 0) * qtd;
                        let subtotalMO = Number(item.maoObra || 0) * qtd;

                        if (item.tipo === 'receita') {
                            totalIngredientes += subtotal;
                            totalMaoObra += subtotalMO;
                        } else if (item.tipo === 'material') {
                            totalIngredientes += subtotal;
                        } else if (item.tipo === 'despesa') {
                            totalDespesas += subtotal;
                        } else if (item.tipo === 'mao_obra') {
                            totalMaoObra += subtotal;
                        }

                        let badgeClass = 'badge-material';
                        let badgeLabel = '📦 ' + String(item.tipo || '').toUpperCase();
                        if (item.tipo === 'despesa') badgeClass = 'badge-despesa';
                        if (item.tipo === 'receita') badgeClass = 'badge-maoobra';

                        itensHtml += `
                        <div style="display: flex; justify-content: space-between; align-items: center; background: #fff; border: 1px solid #f3e5d0; border-radius: 8px; padding: 8px 12px; margin-bottom: 8px; font-size: 13px; flex-wrap: wrap; gap: 10px;">
                            <div style="display: flex; align-items: center; gap: 12px;">
                                <span class="badge-tipo-item ${badgeClass}">${badgeLabel}</span>
                                <strong>${item.nome}</strong>
                            </div>
                            <div style="display: flex; align-items: center; gap: 15px;">
                                <span style="font-size: 13px; color: #555;">Qtd: <input type="number" step="any" value="${qtd}" style="width: 60px; padding: 4px; border: 1px solid #f3e5d0; border-radius: 6px; text-align: center;" onchange="atualizarQtdOpcao(${opIdx}, ${itemIdx}, this.value)"></span>
                                <strong style="color: #b85d19;">€${(subtotal + subtotalMO).toFixed(2)}</strong>
                                <button type="button" onclick="removerItemOpcao(${opIdx}, ${itemIdx})" style="background: none; border: none; cursor: pointer; font-size: 16px; color: #888;" title="Apagar">🗑️</button>
                            </div>
                        </div>
                        `;
                    });

                    let precoVendaNum = typeof opcao.precoVenda === 'string' ? (parseFloat(opcao.precoVenda.replace(',', '.')) || 0) : (opcao.precoVenda || 0);
                    let custoTotal = totalIngredientes + totalDespesas + totalMaoObra;
                    let lucro = precoVendaNum - custoTotal;
                    let margem = precoVendaNum > 0 ? (lucro / precoVendaNum) * 100 : 0;

                    let alertaMargemHtml = '';
                    if (precoVendaNum > 0 && margem < 35) {
                        alertaMargemHtml = `<div style="background: #fdedec; color: #c0392b; border: 1px solid #f5b7b1; padding: 6px 10px; border-radius: 6px; font-size: 12px; font-weight: bold; margin-top: 8px;">⚠️ Atenção: Margem de lucro abaixo de 35% (${margem.toFixed(1)}%)!</div>`;
                    }

                    html += `
                    <div class="opcao-card">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
                            <h4 style="margin:0; color:#8c4410; font-size:15px;">Opção ${opIdx + 1}</h4>
                            ${opcoesOrcamento.length > 1 ? `<button type="button" onclick="removerOpcao(${opIdx})" style="background: #fdedec; color: #c0392b; border: 1px solid #f5b7b1; padding: 4px 10px; border-radius: 6px; font-size: 12px; font-weight: bold; cursor: pointer;">Remover Opção</button>` : ''}
                        </div>

                        <div class="grid-4">
                            <div class="form-group" style="margin:0;">
                                <label>🧁 Receita</label>
                                <select class="form-control" onchange="selecionarItemOpcao(${opIdx}, 'receita', this)">
                                    ${htmlReceitas}
                                </select>
                            </div>
                            <div class="form-group" style="margin:0;">
                                <label>📦 Materiais</label>
                                <select class="form-control" onchange="selecionarItemOpcao(${opIdx}, 'material', this)">
                                    ${htmlIngredientes}
                                </select>
                            </div>
                            <div class="form-group" style="margin:0;">
                                <label>⏱ Mão de Obra</label>
                                <select class="form-control" onchange="selecionarItemOpcao(${opIdx}, 'mao_obra', this)">
                                    ${htmlMaoObra}
                                </select>
                            </div>
                            <div class="form-group" style="margin:0;">
                                <label>💵 Despesa (€)</label>
                                <input type="number" step="0.01" class="form-control" value="0.00" onchange="adicionarDespesaOpcao(${opIdx}, this.value)">
                            </div>
                        </div>

                        <div style="margin-bottom: 15px;">
                            ${itensHtml}
                        </div>

                        <div class="summary-box">
                            <div class="summary-left">
                                Ingredientes & Materiais: €${totalIngredientes.toFixed(2)}<br>
                                Custos Fixos & Despesas: €${totalDespesas.toFixed(2)}<br>
                                Mão de Obra (Automática): €${totalMaoObra.toFixed(2)}<br><br>
                                <strong>Custo Total: €${custoTotal.toFixed(2)}</strong><br>
                                Lucro: €${lucro.toFixed(2)} <span style="color: ${lucro >= 0 ? '#27ae60' : '#c0392b'};">(${margem.toFixed(1)}%)</span><br>
                                % Margem: <span style="color: ${margem >= 0 ? '#27ae60' : '#c0392b'};">${margem.toFixed(1)}%</span>
                                ${alertaMargemHtml}
                                <div style="margin-top: 8px;">
                                    <button type="button" class="btn-ver-mais" onclick="abrirModalDistribuicao(${opIdx})">
                                        ⏱ Ver mais
                                    </button>
                                </div>
                            </div>
                            <div style="width: 200px; min-width: 150px;">
                                <label style="font-weight:bold; margin-bottom:5px; display:block; font-size:13px;">Preço de Venda (€)</label>
                                <input type="text" inputmode="decimal" name="total_${opIdx}" class="form-control" value="${opcao.precoVenda !== undefined ? opcao.precoVenda : ''}" oninput="atualizarPrecoVenda(${opIdx}, this.value)" required style="font-size: 18px; font-weight: bold; color: #b85d19;">
                            </div>
                        </div>
                    </div>
                    `;
                });
                document.getElementById('contentorOpcoes').innerHTML = html;
            }
        </script>
    </body>
    </html>
    """, num_orc=num_orc, num_enc=num_enc, conteudo_tab=conteudo_tab, tab=tab,
       opcoes_receitas_html=opcoes_receitas_html, opcoes_ingredientes_html=opcoes_ingredientes_html,
       opcoes_mao_obra_html=opcoes_mao_obra_html, opcoes_clientes_html=opcoes_clientes_html)