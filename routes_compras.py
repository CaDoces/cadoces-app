from flask import Blueprint, render_template_string, request, redirect, url_for, send_file
import pandas as pd
from io import BytesIO
from sqlalchemy import text
from database import engine, get_table_name, ler_tabela, guardar_tabela

compras_bp = Blueprint('compras_bp', __name__)

COLUNAS_COMPRAS = ['ID', 'Item', 'Quantidade', 'Preco', 'Comprado']


def carregar_compras():
    df = ler_tabela('lista_compras.xlsx', COLUNAS_COMPRAS)
    for col in COLUNAS_COMPRAS:
        if col not in df.columns:
            df[col] = False if col == 'Comprado' else (0 if col in ('Quantidade', 'Preco') else '')
    return df


def guardar_compras(df):
    guardar_tabela('lista_compras.xlsx', df)


def obter_materiais_bd():
    """Busca os ingredientes/materiais disponíveis na tabela do utilizador no Supabase."""
    materiais = []
    tabela_ing = get_table_name('ingredientes')
    try:
        with engine.connect() as conn:
            existe = conn.execute(text("SELECT to_regclass(:tname)"), {"tname": tabela_ing}).scalar()
            if existe:
                rows = conn.execute(text(f'SELECT DISTINCT nome FROM "{tabela_ing}" WHERE nome IS NOT NULL AND TRIM(nome) != \'\' ORDER BY nome')).mappings().all()
                materiais = [str(r['nome']).strip() for r in rows]
    except Exception as e:
        print(f"Erro ao obter materiais no Supabase: {e}")
    return materiais


def atualizar_material_e_stock_bd(nome_item, novo_preco, qtd_adicionada):
    """Atualiza o preço unitário e soma a quantidade comprada ao stock na tabela de ingredientes do Supabase."""
    if not nome_item:
        return
    tabela_ing = get_table_name('ingredientes')
    try:
        with engine.begin() as conn:
            existe = conn.execute(text("SELECT to_regclass(:tname)"), {"tname": tabela_ing}).scalar()
            if not existe:
                return

            cols_info = conn.execute(text("""
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = :tname
            """), {"tname": tabela_ing}).scalars().all()
            colunas = [str(c).lower() for c in cols_info]

            if novo_preco and float(novo_preco) > 0:
                for col_preco in ['valor', 'preco']:
                    if col_preco in colunas:
                        conn.execute(
                            text(f'UPDATE "{tabela_ing}" SET "{col_preco}" = :preco WHERE LOWER(TRIM(nome)) = LOWER(TRIM(:nome))'),
                            {"preco": float(novo_preco), "nome": nome_item}
                        )

            if qtd_adicionada and float(qtd_adicionada) > 0:
                if 'stock_unidades' in colunas and 'quantidade' in colunas:
                    conn.execute(text(f"""
                        UPDATE "{tabela_ing}"
                        SET stock_unidades = COALESCE(stock_unidades, 0) + :qtd,
                            stock = (COALESCE(stock_unidades, 0) + :qtd) * COALESCE(quantidade, 1)
                        WHERE LOWER(TRIM(nome)) = LOWER(TRIM(:nome))
                    """), {"qtd": float(qtd_adicionada), "nome": nome_item})
                else:
                    for col_stock in ['stock', 'quantidade', 'existencias']:
                        if col_stock in colunas:
                            conn.execute(
                                text(f'UPDATE "{tabela_ing}" SET "{col_stock}" = COALESCE("{col_stock}", 0) + :qtd WHERE LOWER(TRIM(nome)) = LOWER(TRIM(:nome))'),
                                {"qtd": float(qtd_adicionada), "nome": nome_item}
                            )
                            break
    except Exception as e:
        print(f"Aviso ao sincronizar stock e materiais no Supabase: {e}")


@compras_bp.route("/compras")
def gerir_compras():
    df = carregar_compras()
    materiais_disponiveis = obter_materiais_bd()

    total_itens = len(df)
    pendentes_count = 0
    comprados_count = 0
    valor_pendente = 0.0
    valor_comprado = 0.0
    valor_total = 0.0

    linhas_tabela = ""

    if not df.empty:
        for idx, row in df.iterrows():
            id_item = row.get('ID', idx + 1)
            nome = str(row.get('Item', ''))
            qtd = float(pd.to_numeric(row.get('Quantidade', 1), errors='coerce') or 1)
            preco = float(pd.to_numeric(row.get('Preco', 0), errors='coerce') or 0)
            subtotal = qtd * preco

            val_comp = row.get('Comprado', False)
            if isinstance(val_comp, str):
                comprado = val_comp.strip().lower() in ('true', '1', 'yes', 'sim')
            else:
                comprado = bool(val_comp) if pd.notna(val_comp) else False

            valor_total += subtotal
            if comprado:
                comprados_count += 1
                valor_comprado += subtotal
            else:
                pendentes_count += 1
                valor_pendente += subtotal

            estado_checked = "checked" if comprado else ""

            linhas_tabela += f"""
            <tr class="linha-item" data-texto="{nome.lower()}">
                <td data-label="Estado">
                    <input type="checkbox" {estado_checked} onchange="window.location.href='/compras/toggle/{id_item}'" style="transform: scale(1.2); cursor: pointer;" title="Marcar como comprado e atualizar stock">
                </td>
                <td data-label="Item" style="font-weight: 600; color: #4A3B32; text-decoration: {'line-through' if comprado else 'none'};">{nome}</td>
                <td data-label="Qtd a Comprar">{qtd}</td>
                <td data-label="Preço Unit. (€)">
                    <form action="/compras/atualizar_preco/{id_item}" method="POST" style="display:flex; gap: 6px; align-items: center; justify-content: flex-end;">
                        <input type="number" step="0.01" name="preco" value="{preco:.2f}" style="width: 80px; padding: 4px 8px; border: 1px solid #EEDCCE; border-radius: 6px; font-size: 13px;" />
                        <button type="submit" style="background: #D99B6A; color: white; border: none; padding: 4px 8px; border-radius: 6px; cursor: pointer; font-size: 11px; font-weight: bold;" title="Guardar Preço e Atualizar BD">💾</button>
                    </form>
                </td>
                <td data-label="Subtotal" class="cost-val" style="font-weight: bold;">€{subtotal:.2f}</td>
                <td data-label="Ações" style="text-align: right;">
                    <a href="/compras/apagar/{id_item}" style="text-decoration: none; font-size: 16px;" title="Apagar">🗑️</a>
                </td>
            </tr>
            """

    options_materiais = "".join([f'<option value="{m}">{m}</option>' for m in materiais_disponiveis])

    if df.empty:
        conteudo_principal = """
        <div class="empty-state">
            <div class="empty-icon">🛒</div>
            <h2>Lista de compras vazia</h2>
            <p>Adicione itens da sua lista de materiais ou crie novos para controlar os seus gastos e stock.</p>
            <button class="btn-primary" onclick="abrirModal()" style="margin: 20px auto 0 auto;">+ Adicionar Item</button>
        </div>
        """
    else:
        conteudo_principal = f"""
        <div class="content-box">
            <table class="table-custom">
                <thead>
                    <tr>
                        <th style="width: 40px;"></th>
                        <th>Item</th>
                        <th>Qtd a Comprar</th>
                        <th style="text-align: right;">Preço Unit. (€)</th>
                        <th>Subtotal</th>
                        <th style="text-align: right;">Ações</th>
                    </tr>
                </thead>
                <tbody id="tabelaComprasCorpo">
                    {linhas_tabela}
                </tbody>
            </table>
        </div>
        """

    return render_template_string(f"""
    <!DOCTYPE html>
    <html lang="pt">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>CáDoces - Lista de Compras</title>
        <style>
            body {{ font-family: 'Segoe UI', Arial, sans-serif; background-color: #FAF8F5; color: #4A3B32; margin: 0; padding: 30px; }}
            .container {{ max-width: 1200px; margin: auto; }}
            .header-bar {{ display: flex; justify-content: space-between; align-items: center; background: #FFFFFF; padding: 20px 25px; border: 1px solid #EEDCCE; border-radius: 14px; box-shadow: 0 2px 6px rgba(74,59,50,0.02); margin-bottom: 25px; gap: 15px; flex-wrap: wrap; }}
            .header-left h1 {{ margin: 0; color: #2C1E1A; font-size: 24px; font-weight: 700; }}
            .header-left p {{ margin: 4px 0 0 0; color: #8C7A6B; font-size: 14px; }}
            .header-actions {{ display: flex; gap: 12px; flex-wrap: wrap; }}
            .btn-export {{ background: #F5EBE0; border: 1px solid #EEDCCE; color: #4A3B32; padding: 10px 18px; border-radius: 10px; cursor: pointer; font-weight: 600; text-decoration: none; display: flex; align-items: center; gap: 6px; font-size: 14px; transition: all 0.2s; }}
            .btn-export:hover {{ background: #EEDCCE; }}
            .btn-primary {{ background: #D99B6A; color: #FFFFFF; border: none; padding: 10px 20px; border-radius: 10px; cursor: pointer; font-weight: 600; text-decoration: none; display: flex; align-items: center; gap: 6px; font-size: 14px; width: fit-content; box-shadow: 0 2px 4px rgba(217,155,106,0.2); transition: background 0.2s; }}
            .btn-primary:hover {{ background: #C48757; }}
            .search-box {{ margin-bottom: 25px; }}
            .search-input {{ width: 100%; padding: 12px 16px; border: 1px solid #EEDCCE; border-radius: 10px; background: #FFFFFF; color: #4A3B32; font-size: 14px; box-sizing: border-box; outline: none; box-shadow: 0 2px 6px rgba(74,59,50,0.02); }}
            .search-input:focus {{ border-color: #D99B6A; }}
            .cards-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 20px; margin-bottom: 30px; }}
            .card-metric {{ background: #FFFFFF; border: 1px solid #EEDCCE; border-radius: 14px; padding: 20px 25px; box-shadow: 0 2px 6px rgba(74,59,50,0.02); }}
            .card-header {{ display: flex; justify-content: space-between; align-items: center; font-size: 14px; font-weight: 600; color: #734D2E; margin-bottom: 12px; }}
            .card-value {{ font-size: 28px; font-weight: bold; color: #2C1E1A; margin-bottom: 4px; }}
            .card-sub {{ font-size: 13px; color: #8C7A6B; }}
            .empty-state {{ background: #FFFFFF; border: 1px solid #EEDCCE; border-radius: 14px; padding: 60px 20px; text-align: center; margin-top: 20px; box-shadow: 0 2px 6px rgba(74,59,50,0.02); }}
            .empty-icon {{ font-size: 40px; background: #F5EBE0; width: 70px; height: 70px; display: flex; align-items: center; justify-content: center; border-radius: 16px; margin: 0 auto 20px auto; border: 1px solid #EEDCCE; }}
            .content-box {{ background: #FFFFFF; border: 1px solid #EEDCCE; border-radius: 14px; padding: 10px 25px; box-shadow: 0 2px 6px rgba(74,59,50,0.02); }}
            table.table-custom {{ width: 100%; border-collapse: collapse; }}
            table.table-custom th {{ background-color: #FBF7F2; color: #734D2E; font-size: 13px; font-weight: 600; padding: 16px 12px; text-align: left; border-bottom: 2px solid #EEDCCE; text-transform: uppercase; }}
            table.table-custom td {{ padding: 16px 12px; border-bottom: 1px solid #F5EBE0; color: #4A3B32; font-size: 14px; }}
            .cost-val {{ color: #D99B6A; font-weight: 600; }}
            .modal {{ display: none; position: fixed; z-index: 1000; left: 0; top: 0; width: 100%; height: 100%; background-color: rgba(74,59,50,0.4); padding: 40px 0; overflow-y: auto; }}
            .modal-content {{ background-color: #FFFFFF; margin: auto; padding: 30px; border: 1px solid #EEDCCE; width: 90%; max-width: 450px; border-radius: 14px; box-shadow: 0 8px 24px rgba(74,59,50,0.1); position: relative; box-sizing: border-box; }}
            .close-btn {{ position: absolute; right: 20px; top: 20px; font-size: 20px; cursor: pointer; color: #8C7A6B; font-weight: bold; background: #F5EBE0; width: 32px; height: 32px; border-radius: 50%; display: flex; align-items: center; justify-content: center; border: 1px solid #EEDCCE; }}
            .form-group {{ margin-bottom: 18px; }}
            .form-group label {{ display: block; font-weight: 600; color: #734D2E; margin-bottom: 6px; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; }}
            .form-control {{ width: 100%; padding: 10px 12px; border: 1px solid #EEDCCE; border-radius: 8px; background: #FAF8F5; font-size: 14px; box-sizing: border-box; outline: none; color: #4A3B32; }}
            .form-control:focus {{ border-color: #D99B6A; background: #FFFFFF; }}
            .modal-footer {{ display: flex; justify-content: flex-end; gap: 12px; border-top: 1px solid #EEDCCE; padding-top: 20px; margin-top: 20px; }}
            .btn-secondary {{ background: #F5EBE0; border: 1px solid #EEDCCE; color: #4A3B32; padding: 10px 20px; border-radius: 8px; cursor: pointer; font-weight: 600; }}

            @media screen and (max-width: 768px) {{
                body {{ padding: 15px; }}
                .header-bar {{ flex-direction: column; text-align: center; }}
                .header-actions {{ justify-content: center; }}
                .cards-grid {{ grid-template-columns: 1fr; gap: 15px; }}
                table.table-custom, table.table-custom thead, table.table-custom tbody, table.table-custom th, table.table-custom td, table.table-custom tr {{
                    display: block;
                }}
                table.table-custom thead tr {{
                    position: absolute;
                    top: -9999px;
                    left: -9999px;
                }}
                table.table-custom tr {{
                    background: #FFFFFF;
                    border: 1px solid #EEDCCE;
                    border-radius: 12px;
                    margin-bottom: 15px;
                    padding: 15px;
                }}
                table.table-custom td {{
                    border: none !important;
                    position: relative;
                    padding-left: 55% !important;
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
                    font-weight: 600;
                    color: #734D2E;
                    content: attr(data-label);
                }}
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header-bar">
                <div class="header-left">
                    <h1>Lista de Compras</h1>
                    <p>{total_itens} itens • Total: €{valor_total:.2f}</p>
                </div>
                <div class="header-actions">
                    <a href="/compras/exportar" class="btn-export">📥 Exportar</a>
                    <button class="btn-primary" onclick="abrirModal()">+ Adicionar Item</button>
                </div>
            </div>

            <div class="search-box">
                <input type="text" id="inputPesquisa" class="search-input" placeholder="🔍 Pesquisar itens..." onkeyup="filtrarItens()">
            </div>

            <div class="cards-grid">
                <div class="card-metric">
                    <div class="card-header"><span>Por Comprar</span> 🛒</div>
                    <div class="card-value">€{valor_pendente:.2f}</div>
                    <div class="card-sub">{pendentes_count} itens pendentes</div>
                </div>
                <div class="card-metric">
                    <div class="card-header"><span>Já Comprado</span> ✓</div>
                    <div class="card-value">€{valor_comprado:.2f}</div>
                    <div class="card-sub">{comprados_count} itens comprados</div>
                </div>
                <div class="card-metric">
                    <div class="card-header"><span>Total Geral</span> €</div>
                    <div class="card-value">€{valor_total:.2f}</div>
                    <div class="card-sub">{total_itens} itens na lista</div>
                </div>
            </div>

            {conteudo_principal}
        </div>

        <div id="modalItem" class="modal">
            <div class="modal-content">
                <span class="close-btn" onclick="fecharModal()">&times;</span>
                <h2 style="margin-top:0; color:#2C1E1A; font-size:20px;">Adicionar à Lista de Compras</h2>

                <form action="/compras/adicionar" method="POST">
                    <div class="form-group">
                        <label>Selecionar da Base de Dados de Materiais</label>
                        <select name="item_select" class="form-control" onchange="document.getElementById('inputItemNome').value = this.value;">
                            <option value="">-- Escolher dos materiais existentes --</option>
                            {options_materiais}
                        </select>
                    </div>

                    <div class="form-group">
                        <label>Ou Nome do Item *</label>
                        <input type="text" id="inputItemNome" name="item" class="form-control" placeholder="Ex: Farinha, Manteiga..." required>
                    </div>

                    <div class="form-group">
                        <label>Quantidade a Comprar</label>
                        <input type="number" step="0.01" name="quantidade" class="form-control" value="1">
                    </div>

                    <div class="form-group">
                        <label>Preço Unitário (€)</label>
                        <input type="number" step="0.01" name="preco" class="form-control" value="0.00">
                    </div>

                    <div class="modal-footer">
                        <button type="button" class="btn-secondary" onclick="fecharModal()">Cancelar</button>
                        <button type="submit" class="btn-primary">Adicionar</button>
                    </div>
                </form>
            </div>
        </div>

        <script>
            function abrirModal() {{ document.getElementById('modalItem').style.display = 'block'; }}
            function fecharModal() {{ document.getElementById('modalItem').style.display = 'none'; }}

            function filtrarItens() {{
                let termo = document.getElementById('inputPesquisa').value.toLowerCase();
                let linhas = document.querySelectorAll('.linha-item');
                linhas.forEach(linha => {{
                    let texto = linha.getAttribute('data-texto');
                    linha.style.display = texto.includes(termo) ? '' : 'none';
                }});
            }}
        </script>
    </body>
    </html>
    """)


@compras_bp.route("/compras/adicionar", methods=["POST"])
def adicionar_compra():
    item_raw = request.form.get("item") or request.form.get("item_select")
    qtd = float(request.form.get("quantidade", 1) or 1)
    preco = float(request.form.get("preco", 0) or 0)

    if not item_raw:
        return redirect(url_for('compras_bp.gerir_compras'))

    item_nome = item_raw.strip()
    df = carregar_compras()

    if not df.empty and 'Item' in df.columns:
        duplicado = df[df['Item'].astype(str).str.strip().str.lower() == item_nome.lower()]
        if not duplicado.empty:
            idx = duplicado.index[0]
            qtd_atual = float(pd.to_numeric(df.loc[idx, 'Quantidade'], errors='coerce') or 0)
            df.loc[idx, 'Quantidade'] = qtd_atual + qtd
            if preco > 0:
                df.loc[idx, 'Preco'] = preco
            guardar_compras(df)

            if preco > 0:
                atualizar_material_e_stock_bd(item_nome, preco, 0)

            return redirect(url_for('compras_bp.gerir_compras'))

    ids_num = pd.to_numeric(df['ID'], errors='coerce').dropna() if not df.empty and 'ID' in df.columns else pd.Series(dtype=float)
    novo_id = int(ids_num.max()) + 1 if not ids_num.empty else 1

    nova_linha = {
        'ID': novo_id,
        'Item': item_nome,
        'Quantidade': qtd,
        'Preco': preco,
        'Comprado': False
    }
    df = pd.concat([df, pd.DataFrame([nova_linha])], ignore_index=True)
    guardar_compras(df)

    if preco > 0:
        atualizar_material_e_stock_bd(item_nome, preco, 0)

    return redirect(url_for('compras_bp.gerir_compras'))


@compras_bp.route("/compras/atualizar_preco/<int:id_item>", methods=["POST"])
def atualizar_preco_compra(id_item):
    novo_preco = float(request.form.get("preco", 0) or 0)
    df = carregar_compras()

    if not df.empty:
        idx = df[pd.to_numeric(df['ID'], errors='coerce') == float(id_item)].index
        if not idx.empty:
            nome_item = str(df.loc[idx, 'Item'].values[0])
            df.loc[idx, 'Preco'] = novo_preco
            guardar_compras(df)

            atualizar_material_e_stock_bd(nome_item, novo_preco, 0)

    return redirect(url_for('compras_bp.gerir_compras'))


@compras_bp.route("/compras/toggle/<int:id_item>")
def toggle_compra(id_item):
    df = carregar_compras()
    if not df.empty:
        idx = df[pd.to_numeric(df['ID'], errors='coerce') == float(id_item)].index
        if not idx.empty:
            val_atual = df.loc[idx, 'Comprado'].values[0]
            if isinstance(val_atual, str):
                estado_atual = val_atual.strip().lower() in ('true', '1', 'yes', 'sim')
            else:
                estado_atual = bool(val_atual) if pd.notna(val_atual) else False

            novo_estado = not estado_atual
            df.loc[idx, 'Comprado'] = novo_estado
            guardar_compras(df)

            if novo_estado:
                nome_item = str(df.loc[idx, 'Item'].values[0])
                qtd = float(pd.to_numeric(df.loc[idx, 'Quantidade'].values[0], errors='coerce') or 0)
                preco = float(pd.to_numeric(df.loc[idx, 'Preco'].values[0], errors='coerce') or 0)
                atualizar_material_e_stock_bd(nome_item, preco, qtd)

    return redirect(url_for('compras_bp.gerir_compras'))


@compras_bp.route("/compras/apagar/<int:id_item>")
def apagar_compra(id_item):
    df = carregar_compras()
    if not df.empty:
        df = df[pd.to_numeric(df['ID'], errors='coerce') != float(id_item)]
        guardar_compras(df)
    return redirect(url_for('compras_bp.gerir_compras'))


@compras_bp.route("/compras/exportar")
def exportar_compras():
    df = carregar_compras()
    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Lista de Compras')
    output.seek(0)
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='lista_compras.xlsx'
    )