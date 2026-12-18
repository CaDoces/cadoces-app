from flask import Blueprint, render_template_string, request, redirect, url_for, session
import os
import json
import requests

receitas_bp = Blueprint('receitas_bp', __name__)

TABELA_RECEITAS = 'receitas'
TABELA_INGREDIENTES = 'ingredientes_db'


def _utilizador_atual():
    return (session.get('user_email') or '').strip().lower()


def _chave_utilizador():
    uk = (session.get('user_key') or '').strip()
    if uk:
        return uk
    return _utilizador_atual()


def _sb_config():
    url = (os.environ.get('SUPABASE_URL') or session.get('supabase_url') or '').strip().rstrip('/')
    key = (
        os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
        or os.environ.get('SUPABASE_SERVICE_KEY')
        or os.environ.get('SUPABASE_KEY')
        or os.environ.get('SUPABASE_ANON_KEY')
        or session.get('supabase_key')
        or ''
    ).strip()
    if not url or not key:
        return None, None
    return url, key


def _sb_headers(key, prefer=None):
    headers = {
        'apikey': key,
        'Authorization': f'Bearer {key}',
        'Content-Type': 'application/json',
    }
    if prefer:
        headers['Prefer'] = prefer
    return headers


def parse_float_seguro(val, default=0.0):
    if val is None or val == "":
        return default
    try:
        return float(str(val).strip().replace(',', '.'))
    except (ValueError, TypeError):
        return default


def parse_int_seguro(val, default=0):
    if val is None or val == "":
        return default
    try:
        return int(float(str(val).strip().replace(',', '.')))
    except (ValueError, TypeError):
        return default


def _normalizar_receita(row):
    item = dict(row)
    if 'id' not in item and 'ID' in item:
        item['id'] = item['ID']
    return item


def carregar_receitas(user_email):
    url, key = _sb_config()
    if not url or not user_email:
        return []

    email_norm = user_email.strip().lower()
    chave_usr = _chave_utilizador()
    try:
        resp = requests.get(
            f"{url}/rest/v1/{TABELA_RECEITAS}",
            headers=_sb_headers(key),
            params={'user_email': f'eq.{email_norm}', 'select': '*'},
            timeout=10,
        )
        dados = resp.json() if resp.status_code == 200 else []
        if not dados and chave_usr:
            resp2 = requests.get(
                f"{url}/rest/v1/{TABELA_RECEITAS}",
                headers=_sb_headers(key),
                params={'user_key': f'eq.{chave_usr}', 'select': '*'},
                timeout=10,
            )
            if resp2.status_code == 200:
                dados = resp2.json() or []
        return [_normalizar_receita(r) for r in (dados or [])]
    except Exception as e:
        print(f"[Supabase receitas SELECT erro]: {e}")
    return []


def _obter_receita_por_id(rec_id, user_email):
    url, key = _sb_config()
    if not url or not user_email:
        return None

    email_norm = user_email.strip().lower()
    chave_usr = _chave_utilizador()
    try:
        resp = requests.get(
            f"{url}/rest/v1/{TABELA_RECEITAS}",
            headers=_sb_headers(key),
            params={'id': f'eq.{rec_id}', 'user_email': f'eq.{email_norm}', 'select': '*'},
            timeout=10,
        )
        dados = resp.json() if resp.status_code == 200 else []
        if not dados and chave_usr:
            resp2 = requests.get(
                f"{url}/rest/v1/{TABELA_RECEITAS}",
                headers=_sb_headers(key),
                params={'id': f'eq.{rec_id}', 'user_key': f'eq.{chave_usr}', 'select': '*'},
                timeout=10,
            )
            if resp2.status_code == 200:
                dados = resp2.json() or []
        if dados:
            return _normalizar_receita(dados[0])
    except Exception as e:
        print(f"[Supabase receitas GET id erro]: {e}")
    return None


def carregar_ingredientes_detalhes(user_email):
    url, key = _sb_config()
    ingredientes_dict = {}
    if not url or not user_email:
        return ingredientes_dict

    email_norm = user_email.strip().lower()
    chave_usr = _chave_utilizador()

    for tabela in ('ingredientes', TABELA_INGREDIENTES):
        try:
            dados = []
            if chave_usr:
                resp = requests.get(
                    f"{url}/rest/v1/{tabela}",
                    headers=_sb_headers(key),
                    params={'user_key': f'eq.{chave_usr}', 'select': '*'},
                    timeout=10,
                )
                if resp.status_code == 200:
                    dados = resp.json() or []

            if not dados:
                resp2 = requests.get(
                    f"{url}/rest/v1/{tabela}",
                    headers=_sb_headers(key),
                    params={'user_email': f'eq.{email_norm}', 'select': '*'},
                    timeout=10,
                )
                if resp2.status_code == 200:
                    dados = resp2.json() or []

            # Último recurso: se a tabela não tiver user_key/user_email preenchido
            if not dados:
                resp3 = requests.get(
                    f"{url}/rest/v1/{tabela}",
                    headers=_sb_headers(key),
                    params={'select': '*', 'limit': 1000},
                    timeout=10,
                )
                if resp3.status_code == 200:
                    todas = resp3.json() or []
                    if todas and ('user_key' not in todas[0] and 'user_email' not in todas[0]):
                        dados = todas

            for row in (dados or []):
                nome = row.get('nome') or row.get('Nome')
                if not nome:
                    continue
                preco_unit = parse_float_seguro(row.get('preco_unitario'), -1.0)
                if preco_unit < 0:
                    quantidade = parse_float_seguro(row.get('quantidade', row.get('Quantidade', 1.0)), 1.0)
                    valor = parse_float_seguro(
                        row.get('preco_compra', row.get('valor', row.get('Valor', row.get('Preco', 0.0)))),
                        0.0,
                    )
                    preco_unit = (valor / quantidade) if quantidade > 0 else 0.0
                ingredientes_dict[str(nome).strip()] = {"custo_unitario": preco_unit}

            if ingredientes_dict:
                break
        except Exception as e:
            print(f"[Supabase ingredientes SELECT erro em {tabela}]: {e}")

    return dict(sorted(ingredientes_dict.items(), key=lambda x: x[0].lower()))


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="pt">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>CáDoces - Gestão de Receitas</title>
    <style>
        body { font-family: 'Segoe UI', Arial, sans-serif; background-color: #FAF8F5; color: #4A3B32; margin: 0; padding: 30px; }
        .container { max-width: 1200px; margin: auto; }
        .header-bar { display: flex; justify-content: space-between; align-items: center; background: #FFFFFF; padding: 20px 25px; border: 1px solid #EEDCCE; border-radius: 14px; box-shadow: 0 2px 6px rgba(74,59,50,0.02); flex-wrap: wrap; gap: 15px; }
        .header-left { display: flex; align-items: center; gap: 20px; }
        .back-btn { text-decoration: none; color: #4A3B32; font-size: 18px; font-weight: bold; background: #F5EBE0; padding: 10px 16px; border-radius: 10px; border: 1px solid #EEDCCE; transition: background 0.2s; display: inline-flex; align-items: center; justify-content: center; }
        .back-btn:hover { background: #EEDCCE; }
        h1 { margin: 0; color: #2C1E1A; font-size: 24px; font-weight: 700; }
        p.sub { margin: 4px 0 0 0; color: #8C7A6B; font-size: 14px; }
        .top-actions { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
        .btn-outline { background: #F5EBE0; border: 1px solid #EEDCCE; color: #4A3B32; padding: 10px 16px; border-radius: 10px; cursor: pointer; font-weight: 600; display: inline-flex; align-items: center; gap: 6px; text-decoration: none; font-size: 14px; transition: all 0.2s; }
        .btn-outline:hover { background: #EEDCCE; }
        .btn-primary { background: #D99B6A; color: #FFFFFF; border: none; padding: 11px 20px; border-radius: 10px; cursor: pointer; font-weight: 600; text-decoration: none; display: inline-flex; align-items: center; gap: 6px; font-size: 14px; transition: background 0.2s; box-shadow: 0 2px 4px rgba(217,155,106,0.2); }
        .btn-primary:hover { background: #C48757; }
        .content-box { background: #FFFFFF; border: 1px solid #EEDCCE; border-radius: 14px; padding: 25px; box-shadow: 0 2px 6px rgba(74,59,50,0.02); margin-top: 25px; }
        table.table-custom { width: 100%; border-collapse: collapse; margin-top: 5px; }
        table.table-custom th { background-color: #FBF7F2; color: #734D2E; padding: 14px 16px; text-align: left; border-bottom: 2px solid #EEDCCE; font-size: 14px; font-weight: 600; }
        table.table-custom td { padding: 14px 16px; border-bottom: 1px solid #F5EBE0; color: #4A3B32; font-size: 14px; vertical-align: middle; }
        table.table-custom tr:hover td { background-color: #FAF8F5; }
        .cost-val { color: #D99B6A; font-weight: 600; }
        .action-icons { display: flex; gap: 12px; align-items: center; }
        .action-btn { background: none; border: none; cursor: pointer; font-size: 16px; color: #8C7A6B; padding: 0; text-decoration: none; transition: color 0.2s; }
        .action-btn:hover { color: #4A3B32; }
        .action-btn.delete:hover { color: #C0392B; }

        .modal { display: none; position: fixed; z-index: 1000; left: 0; top: 0; width: 100%; height: 100%; background-color: rgba(74,59,50,0.4); overflow-y: auto; padding: 40px 0; }
        .modal-content { background-color: #FFFFFF; margin: auto; padding: 30px; border: 1px solid #EEDCCE; width: 650px; max-width: 90%; border-radius: 14px; box-shadow: 0 8px 24px rgba(74,59,50,0.1); position: relative; box-sizing: border-box; }
        .close-btn { position: absolute; right: 20px; top: 20px; font-size: 20px; cursor: pointer; color: #8C7A6B; font-weight: bold; background: #F5EBE0; width: 32px; height: 32px; border-radius: 50%; display: flex; align-items: center; justify-content: center; border: 1px solid #EEDCCE; }
        .form-group { margin-bottom: 18px; }
        .form-group label { display: block; font-size: 12px; margin-bottom: 6px; color: #734D2E; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }
        .form-control { width: 100%; padding: 10px 12px; border: 1px solid #EEDCCE; border-radius: 8px; box-sizing: border-box; background: #FAF8F5; color: #4A3B32; font-size: 14px; outline: none; }
        .form-control:focus { border-color: #D99B6A; background: #FFFFFF; }
        .modal-footer { display: flex; justify-content: flex-end; gap: 12px; border-top: 1px solid #EEDCCE; padding-top: 20px; margin-top: 20px; flex-wrap: wrap; }
    </style>
    <script>
        const dadosIngredientes = {{ custos_js | safe }};

        function abrirModalReceita() {
            document.getElementById('modalReceita').style.display = 'block';
            recalcularCustoTotal();
        }
        function fecharModalReceita() {
            document.getElementById('modalReceita').style.display = 'none';
        }

        function recalcularCustoTotal() {
            let custoTotal = 0;
            const linhas = document.querySelectorAll('#ingredientesContainer .ingrediente-row');
            linhas.forEach(linha => {
                const select = linha.querySelector('select[name="ingrediente[]"]');
                const qtdInput = linha.querySelector('input[name="quantidade[]"]');
                if (select && qtdInput) {
                    const ingNome = select.value;
                    const qtd = parseFloat(qtdInput.value) || 0;
                    if (ingNome && dadosIngredientes[ingNome]) {
                        custoTotal += dadosIngredientes[ingNome].custo_unitario * qtd;
                    }
                }
            });
            const spanCusto = document.getElementById('custoTotalVisual');
            if (spanCusto) {
                spanCusto.textContent = '€' + custoTotal.toFixed(2);
            }
        }

        function adicionarLinhaIngrediente(containerId = 'ingredientesContainer', ingredienteVal = '', qtdVal = '', unidadeVal = '') {
            const container = document.getElementById(containerId);
            const row = document.createElement('div');
            row.className = "ingrediente-row";
            row.style.cssText = "background: #FAF8F5; border: 1px solid #EEDCCE; border-radius: 10px; padding: 12px; margin-bottom: 12px;";

            let optionsHtml = '<option value="" disabled ' + (!ingredienteVal ? 'selected' : '') + '>Selecionar ingrediente...</option>';
            for (const [ing, info] of Object.entries(dadosIngredientes)) {
                let selected = (ing === ingredienteVal) ? 'selected' : '';
                const ingEsc = String(ing).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
                optionsHtml += `<option value="${ingEsc}" ${selected}>${ingEsc}</option>`;
            }

            row.innerHTML = `
                <div style="margin-bottom: 8px;">
                    <select name="ingrediente[]" class="form-control" onchange="recalcularCustoTotal()">
                        ${optionsHtml}
                    </select>
                </div>
                <div style="display: flex; gap: 10px; align-items: center;">
                    <input type="number" step="any" name="quantidade[]" class="form-control" placeholder="0" value="${qtdVal}" oninput="recalcularCustoTotal()" style="flex: 1;">
                    <input type="text" name="unidade[]" list="unidadesSugeridas" class="form-control" placeholder="Ex: g, kg, ml, un..." value="${unidadeVal}" style="flex: 1.2;">
                    <button type="button" onclick="this.closest('.ingrediente-row').remove(); recalcularCustoTotal();" style="background: none; border: none; color: #C0392B; font-size: 18px; cursor: pointer;" title="Remover">🗑️</button>
                </div>
            `;
            container.appendChild(row);
            recalcularCustoTotal();
        }
    </script>
</head>
<body>
<datalist id="unidadesSugeridas">
    <option value="g">
    <option value="kg">
    <option value="ml">
    <option value="l">
    <option value="un">
    <option value="colher de sopa">
    <option value="colher de chá">
    <option value="chávena">
    <option value="pitada">
</datalist>

<div class="container">
    <div class="header-bar">
        <div class="header-left">
            <a href="/" class="back-btn">&#8592;</a>
            <div>
                <h1>Receitas e Custos</h1>
                <p class="sub">Gestão de fichas técnicas com cálculo de ingredientes</p>
            </div>
        </div>
        <div class="top-actions">
            <a href="/" class="btn-outline">🏠 Menu</a>
            <button onclick="abrirModalReceita()" class="btn-primary">+ Adicionar Receita</button>
        </div>
    </div>

    <div class="content-box">
        <table class="table-custom">
            <thead>
                <tr>
                    <th>Nome da Receita</th>
                    <th>Categoria</th>
                    <th>Descrição</th>
                    <th>Tempo de Produção</th>
                    <th>Custo Total</th>
                    <th>Ações</th>
                </tr>
            </thead>
            <tbody>
                {{ linhas_tabela | safe }}
            </tbody>
        </table>
    </div>
</div>

<!-- Modal Adicionar Receita -->
<div id="modalReceita" class="modal">
    <div class="modal-content">
        <span class="close-btn" onclick="fecharModalReceita()">&times;</span>
        <h2 style="margin-top:0; color:#2C1E1A; font-size:20px;">Receitas</h2>

        <form action="{{ url_for('receitas_bp.adicionar_receita') }}" method="POST">
            <div class="form-group">
                <label>Nome da Receita *</label>
                <input type="text" name="nome" class="form-control" placeholder="Ex: Bolo de Aniversário Baunilha" required>
            </div>
            <div class="form-group">
                <label>Categoria</label>
                <select name="categoria" class="form-control">
                    <option value="Bolos de Aniversário">Bolos de Aniversário</option>
                    <option value="Bolachas e Biscoitos">Bolachas e Biscoitos</option>
                    <option value="Massas Levedadas">Massas Levedadas</option>
                    <option value="Outro">Outro</option>
                </select>
            </div>
            <div class="form-group">
                <label>Descrição / Resumo</label>
                <input type="text" name="descricao" class="form-control" placeholder="Breve descrição...">
            </div>

            <div class="form-group">
                <label>Passo a passo de como preparar a receita...</label>
                <textarea name="preparacao" class="form-control" rows="3" placeholder="Passo a passo..."></textarea>
            </div>

            <div class="form-group">
                <label>Notas Adicionais (opcional)</label>
                <textarea name="notas" class="form-control" rows="2" placeholder="Dicas, variações, observações..."></textarea>
            </div>

            <div class="form-group">
                <label>Tempo de Produção (minutos)</label>
                <input type="number" name="tempo" class="form-control" placeholder="0" value="0">
            </div>

            <div class="form-group">
                <label style="display: flex; justify-content: space-between; align-items: center;">
                    <span>Ingredientes</span>
                    <button type="button" onclick="adicionarLinhaIngrediente('ingredientesContainer')" class="btn-outline" style="padding: 4px 10px; font-size: 12px;">+ Adicionar</button>
                </label>
                <div id="ingredientesContainer" style="margin-top: 8px;"></div>
            </div>

            <div style="background: #F5EBE0; border: 1px solid #EEDCCE; border-radius: 10px; padding: 15px; display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px;">
                <span style="font-weight: 600; color: #734D2E;">Custo Total:</span>
                <span id="custoTotalVisual" style="font-size: 22px; font-weight: bold; color: #D99B6A;">€0.00</span>
            </div>

            <div class="modal-footer">
                <button type="button" class="btn-outline" onclick="fecharModalReceita()">Cancelar</button>
                <button type="submit" class="btn-primary">Criar Receita</button>
            </div>
        </form>
    </div>
</div>

<script>
    document.addEventListener("DOMContentLoaded", function() {
        adicionarLinhaIngrediente('ingredientesContainer');
    });
</script>
</body>
</html>
"""

EDITAR_TEMPLATE = """
<!DOCTYPE html>
<html lang="pt">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>CáDoces - Editar Receita</title>
    <style>
        body { font-family: 'Segoe UI', Arial, sans-serif; background-color: #FAF8F5; color: #4A3B32; margin: 0; padding: 30px; }
        .container { max-width: 900px; margin: auto; }
        .header-bar { display: flex; justify-content: space-between; align-items: center; background: #FFFFFF; padding: 20px 25px; border: 1px solid #EEDCCE; border-radius: 14px; box-shadow: 0 2px 6px rgba(74,59,50,0.02); margin-bottom: 25px; }
        .back-btn { text-decoration: none; color: #4A3B32; font-size: 18px; font-weight: bold; background: #F5EBE0; padding: 10px 16px; border-radius: 10px; border: 1px solid #EEDCCE; display: inline-flex; align-items: center; justify-content: center; }
        .back-btn:hover { background: #EEDCCE; }
        h1 { margin: 0; color: #2C1E1A; font-size: 22px; font-weight: 700; }
        .content-box { background: #FFFFFF; border: 1px solid #EEDCCE; border-radius: 14px; padding: 30px; box-shadow: 0 2px 6px rgba(74,59,50,0.02); }
        .form-group { margin-bottom: 18px; }
        .form-group label { display: block; font-size: 12px; margin-bottom: 6px; color: #734D2E; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }
        .form-control { width: 100%; padding: 10px 12px; border: 1px solid #EEDCCE; border-radius: 8px; box-sizing: border-box; background: #FAF8F5; color: #4A3B32; font-size: 14px; outline: none; }
        .form-control:focus { border-color: #D99B6A; background: #FFFFFF; }
        .btn-outline { background: #F5EBE0; border: 1px solid #EEDCCE; color: #4A3B32; padding: 8px 14px; border-radius: 8px; cursor: pointer; font-weight: 600; text-decoration: none; font-size: 13px; display: inline-flex; align-items: center; gap: 6px; }
        .btn-outline:hover { background: #EEDCCE; }
        .btn-primary { background: #D99B6A; color: #FFFFFF; border: none; padding: 12px 20px; border-radius: 10px; cursor: pointer; font-weight: 600; text-decoration: none; font-size: 14px; box-shadow: 0 2px 4px rgba(217,155,106,0.2); }
        .btn-primary:hover { background: #C48757; }
        .footer-actions { display: flex; justify-content: flex-end; gap: 12px; border-top: 1px solid #EEDCCE; padding-top: 20px; margin-top: 20px; }
    </style>
    <script>
        const dadosIngredientes = {{ custos_js | safe }};

        function adicionarLinhaIngrediente(containerId = 'ingredientesContainer', ingredienteVal = '', qtdVal = '', unidadeVal = '') {
            const container = document.getElementById(containerId);
            const row = document.createElement('div');
            row.className = "ingrediente-row";
            row.style.cssText = "background: #FAF8F5; border: 1px solid #EEDCCE; border-radius: 10px; padding: 12px; margin-bottom: 12px;";

            let optionsHtml = '<option value="" disabled ' + (!ingredienteVal ? 'selected' : '') + '>Selecionar ingrediente...</option>';
            for (const [ing, info] of Object.entries(dadosIngredientes)) {
                let selected = (ing === ingredienteVal) ? 'selected' : '';
                const ingEsc = String(ing).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
                optionsHtml += `<option value="${ingEsc}" ${selected}>${ingEsc}</option>`;
            }

            row.innerHTML = `
                <div style="margin-bottom: 8px;">
                    <select name="ingrediente[]" class="form-control">
                        ${optionsHtml}
                    </select>
                </div>
                <div style="display: flex; gap: 10px; align-items: center;">
                    <input type="number" step="any" name="quantidade[]" class="form-control" placeholder="0" value="${qtdVal}" style="flex: 1;">
                    <input type="text" name="unidade[]" list="unidadesSugeridas" class="form-control" placeholder="Ex: g, kg, ml, un..." value="${unidadeVal}" style="flex: 1.2;">
                    <button type="button" onclick="this.closest('.ingrediente-row').remove()" style="background: none; border: none; color: #C0392B; font-size: 18px; cursor: pointer;" title="Remover">🗑️</button>
                </div>
            `;
            container.appendChild(row);
        }
    </script>
</head>
<body>
<datalist id="unidadesSugeridas">
    <option value="g">
    <option value="kg">
    <option value="ml">
    <option value="l">
    <option value="un">
    <option value="colher de sopa">
    <option value="colher de chá">
    <option value="chávena">
    <option value="pitada">
</datalist>

<div class="container">
    <div class="header-bar">
        <div style="display: flex; align-items: center; gap: 15px;">
            <a href="{{ url_for('receitas_bp.listar_receitas') }}" class="back-btn">&#8592;</a>
            <h1>Editar Receita: {{ receita.nome }}</h1>
        </div>
    </div>

    <div class="content-box">
        <form action="{{ url_for('receitas_bp.atualizar_receita', id=receita.id) }}" method="POST">
            <div class="form-group">
                <label>Nome da Receita *</label>
                <input type="text" name="nome" class="form-control" value="{{ receita.nome }}" required>
            </div>
            <div class="form-group">
                <label>Categoria</label>
                <select name="categoria" class="form-control">
                    <option value="Bolos de Aniversário" {% if receita.categoria == 'Bolos de Aniversário' %}selected{% endif %}>Bolos de Aniversário</option>
                    <option value="Bolachas e Biscoitos" {% if receita.categoria == 'Bolachas e Biscoitos' %}selected{% endif %}>Bolachas e Biscoitos</option>
                    <option value="Massas Levedadas" {% if receita.categoria == 'Massas Levedadas' %}selected{% endif %}>Massas Levedadas</option>
                    <option value="Outro" {% if receita.categoria == 'Outro' %}selected{% endif %}>Outro</option>
                </select>
            </div>
            <div class="form-group">
                <label>Descrição / Resumo</label>
                <input type="text" name="descricao" class="form-control" value="{{ receita.descricao or '' }}">
            </div>

            <div class="form-group">
                <label>Passo a passo de como preparar a receita...</label>
                <textarea name="preparacao" class="form-control" rows="4">{{ receita.preparacao or '' }}</textarea>
            </div>

            <div class="form-group">
                <label>Notas Adicionais</label>
                <textarea name="notas" class="form-control" rows="2">{{ receita.notas or '' }}</textarea>
            </div>

            <div class="form-group">
                <label>Tempo de Produção (minutos)</label>
                <input type="number" name="tempo" class="form-control" value="{{ receita.tempo or 0 }}">
            </div>

            <div class="form-group">
                <label style="display: flex; justify-content: space-between; align-items: center;">
                    <span>Ingredientes</span>
                    <button type="button" onclick="adicionarLinhaIngrediente('ingredientesContainer')" class="btn-outline">+ Adicionar</button>
                </label>
                <div id="ingredientesContainer" style="margin-top: 8px;"></div>
            </div>

            <div class="footer-actions">
                <a href="{{ url_for('receitas_bp.listar_receitas') }}" class="btn-outline">Cancelar</a>
                <button type="submit" class="btn-primary">Guardar Alterações</button>
            </div>
        </form>
    </div>
</div>

<script>
    document.addEventListener("DOMContentLoaded", function() {
        const ingredientesAnteriores = {{ ingredientes_atuais_json | safe }};
        if (ingredientesAnteriores && ingredientesAnteriores.length > 0) {
            ingredientesAnteriores.forEach(item => {
                adicionarLinhaIngrediente('ingredientesContainer', item.nome, item.quantidade, item.unidade);
            });
        } else {
            adicionarLinhaIngrediente('ingredientesContainer');
        }
    });
</script>
</body>
</html>
"""


@receitas_bp.route("/receitas")
def listar_receitas():
    user_email = session.get('user_email')
    if not user_email:
        return redirect('/')

    lista_receitas = carregar_receitas(user_email)
    ingredientes_dict = carregar_ingredientes_detalhes(user_email)

    linhas_tabela = ""
    if lista_receitas:
        for row in lista_receitas:
            rec_id = row.get('id')
            categoria_txt = row.get('categoria') or 'Geral'
            descricao_txt = row.get('descricao') or '-'
            custo_total = parse_float_seguro(row.get('custo_total', 0), 0.0)
            minutos = parse_int_seguro(row.get('tempo', 0), 0)

            if minutos >= 60:
                h = int(minutos // 60)
                m = int(minutos % 60)
                tempo_str = f"{h}h {m}min" if m > 0 else f"{h}h"
            else:
                tempo_str = f"{minutos}min"

            linhas_tabela += f"""
            <tr>
                <td data-label="Nome da Receita"><strong>{row.get('nome') or 'Sem Nome'}</strong></td>
                <td data-label="Categoria"><span style="background: #F5EBE0; padding: 4px 10px; border-radius: 6px; font-size: 12px; font-weight: 600; color: #734D2E;">{categoria_txt}</span></td>
                <td data-label="Descrição">{descricao_txt}</td>
                <td data-label="Tempo de Produção">{tempo_str}</td>
                <td data-label="Custo Total" class="cost-val">€{custo_total:.2f}</td>
                <td data-label="Ações">
                    <div class="action-icons">
                        <a href="{url_for('receitas_bp.editar_receita', id=rec_id)}" class="action-btn" title="Editar">✏</a>
                        <form action="{url_for('receitas_bp.apagar_receita', id=rec_id)}" method="POST" style="margin:0;" onsubmit="return confirm('Tens a certeza que deseja apagar esta receita?');">
                            <button type="submit" class="action-btn delete" title="Apagar">🗑️</button>
                        </form>
                    </div>
                </td>
            </tr>
            """
    else:
        linhas_tabela = '<tr><td colspan="6" style="text-align:center; color:#8C7A6B; padding: 30px;">Nenhuma receita registada.</td></tr>'

    custos_js = json.dumps(ingredientes_dict)

    return render_template_string(
        HTML_TEMPLATE,
        linhas_tabela=linhas_tabela,
        custos_js=custos_js
    )


@receitas_bp.route("/receitas/adicionar", methods=["POST"])
def adicionar_receita():
    user_email = session.get('user_email')
    if not user_email:
        return redirect('/')

    url, key = _sb_config()
    if not url:
        return redirect(url_for('receitas_bp.listar_receitas'))

    email_norm = user_email.strip().lower()
    nome = request.form.get("nome", "").strip()
    categoria = request.form.get("categoria", "Geral").strip()
    descricao = request.form.get("descricao", "").strip()
    tempo = parse_int_seguro(request.form.get("tempo"), 0)
    preparacao = request.form.get("preparacao", "").strip()
    notas = request.form.get("notas", "").strip()

    ingredientes_selecionados = request.form.getlist("ingrediente[]")
    quantidades_inseridas = request.form.getlist("quantidade[]")
    unidades_inseridas = request.form.getlist("unidade[]")

    ingredientes_info = carregar_ingredientes_detalhes(user_email)

    custo_total_calculado = 0.0
    lista_ing_final = []

    for ing, qtd, und in zip(ingredientes_selecionados, quantidades_inseridas, unidades_inseridas):
        if ing and ing.strip():
            ing_limpo = ing.strip()
            qtd_num = parse_float_seguro(qtd, 0.0)
            und_txt = und.strip() if und else ""
            lista_ing_final.append(f"{qtd_num} {und_txt} {ing_limpo}".strip())

            if ing_limpo in ingredientes_info:
                custo_total_calculado += ingredientes_info[ing_limpo]["custo_unitario"] * qtd_num

    ingredientes_str = " | ".join(lista_ing_final)

    payload = {
        'user_email': email_norm,
        'user_key': _chave_utilizador(),
        'nome': nome,
        'categoria': categoria,
        'descricao': descricao,
        'preparacao': preparacao,
        'notas': notas,
        'tempo': tempo,
        'ingredientes_usados': ingredientes_str,
        'custo_total': custo_total_calculado
    }

    try:
        resp = requests.post(
            f"{url}/rest/v1/{TABELA_RECEITAS}",
            headers=_sb_headers(key, prefer='return=minimal'),
            json=payload,
            timeout=10,
        )
        if resp.status_code not in (200, 201, 204):
            print(f"[Supabase receitas INSERT erro] ({resp.status_code}): {resp.text}")
    except Exception as e:
        print(f"[Supabase receitas INSERT exceção]: {e}")

    return redirect(url_for('receitas_bp.listar_receitas'))


@receitas_bp.route("/receitas/editar/<int:id>", methods=["GET"])
def editar_receita(id):
    user_email = session.get('user_email')
    if not user_email:
        return redirect('/')

    receita = _obter_receita_por_id(id, user_email)
    if not receita:
        return redirect(url_for('receitas_bp.listar_receitas'))

    ingredientes_info = carregar_ingredientes_detalhes(user_email)
    custos_js = json.dumps(ingredientes_info)

    ingredientes_atuais = []
    ingredientes_str = receita.get('ingredientes_usados') or ""
    if ingredientes_str:
        partes = ingredientes_str.split(" | ")
        for p in partes:
            p = p.strip()
            for ing_nome in ingredientes_info.keys():
                if p.endswith(ing_nome):
                    resto = p[:-len(ing_nome)].strip()
                    partes_resto = resto.split(" ", 1)
                    qtd_str = partes_resto[0] if len(partes_resto) > 0 else "0"
                    und_str = partes_resto[1] if len(partes_resto) > 1 else ""
                    qtd_num = parse_float_seguro(qtd_str, 0.0)
                    ingredientes_atuais.append({"nome": ing_nome, "quantidade": qtd_num, "unidade": und_str})
                    break

    return render_template_string(
        EDITAR_TEMPLATE,
        receita=receita,
        custos_js=custos_js,
        ingredientes_atuais_json=json.dumps(ingredientes_atuais)
    )


@receitas_bp.route("/receitas/atualizar/<int:id>", methods=["POST"])
def atualizar_receita(id):
    user_email = session.get('user_email')
    if not user_email:
        return redirect('/')

    url, key = _sb_config()
    if not url:
        return redirect(url_for('receitas_bp.listar_receitas'))

    email_norm = user_email.strip().lower()
    chave_usr = _chave_utilizador()
    nome = request.form.get("nome", "").strip()
    categoria = request.form.get("categoria", "Geral").strip()
    descricao = request.form.get("descricao", "").strip()
    tempo = parse_int_seguro(request.form.get("tempo"), 0)
    preparacao = request.form.get("preparacao", "").strip()
    notas = request.form.get("notas", "").strip()

    ingredientes_selecionados = request.form.getlist("ingrediente[]")
    quantidades_inseridas = request.form.getlist("quantidade[]")
    unidades_inseridas = request.form.getlist("unidade[]")

    ingredientes_info = carregar_ingredientes_detalhes(user_email)

    custo_total_calculado = 0.0
    lista_ing_final = []

    for ing, qtd, und in zip(ingredientes_selecionados, quantidades_inseridas, unidades_inseridas):
        if ing and ing.strip():
            ing_limpo = ing.strip()
            qtd_num = parse_float_seguro(qtd, 0.0)
            und_txt = und.strip() if und else ""
            lista_ing_final.append(f"{qtd_num} {und_txt} {ing_limpo}".strip())

            if ing_limpo in ingredientes_info:
                custo_total_calculado += ingredientes_info[ing_limpo]["custo_unitario"] * qtd_num

    ingredientes_str = " | ".join(lista_ing_final)

    updates = {
        'nome': nome,
        'categoria': categoria,
        'descricao': descricao,
        'preparacao': preparacao,
        'notas': notas,
        'tempo': tempo,
        'ingredientes_usados': ingredientes_str,
        'custo_total': custo_total_calculado
    }

    try:
        resp = requests.patch(
            f"{url}/rest/v1/{TABELA_RECEITAS}",
            headers=_sb_headers(key, prefer='return=minimal'),
            params={'id': f'eq.{id}', 'user_email': f'eq.{email_norm}'},
            json=updates,
            timeout=10,
        )
        if resp.status_code not in (200, 204) and chave_usr:
            resp = requests.patch(
                f"{url}/rest/v1/{TABELA_RECEITAS}",
                headers=_sb_headers(key, prefer='return=minimal'),
                params={'id': f'eq.{id}', 'user_key': f'eq.{chave_usr}'},
                json=updates,
                timeout=10,
            )
        if resp.status_code not in (200, 204):
            print(f"[Supabase receitas PATCH erro] ({resp.status_code}): {resp.text}")
    except Exception as e:
        print(f"[Supabase receitas PATCH exceção]: {e}")

    return redirect(url_for('receitas_bp.listar_receitas'))


@receitas_bp.route("/receitas/apagar/<int:id>", methods=["POST"])
def apagar_receita(id):
    user_email = session.get('user_email')
    if not user_email:
        return redirect('/')

    url, key = _sb_config()
    if not url:
        return redirect(url_for('receitas_bp.listar_receitas'))

    email_norm = user_email.strip().lower()
    chave_usr = _chave_utilizador()
    try:
        resp = requests.delete(
            f"{url}/rest/v1/{TABELA_RECEITAS}",
            headers=_sb_headers(key),
            params={'id': f'eq.{id}', 'user_email': f'eq.{email_norm}'},
            timeout=10,
        )
        if resp.status_code not in (200, 204) and chave_usr:
            resp = requests.delete(
                f"{url}/rest/v1/{TABELA_RECEITAS}",
                headers=_sb_headers(key),
                params={'id': f'eq.{id}', 'user_key': f'eq.{chave_usr}'},
                timeout=10,
            )
        if resp.status_code not in (200, 204):
            print(f"[Supabase receitas DELETE erro] ({resp.status_code}): {resp.text}")
    except Exception as e:
        print(f"[Supabase receitas DELETE exceção]: {e}")

    return redirect(url_for('receitas_bp.listar_receitas'))