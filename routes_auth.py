import os
import random
import string
import re
import pandas as pd
from flask import Blueprint, render_template_string, session, redirect, url_for, request
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import text
from database import engine, inicializar_bd_aluno, ler_tabela, guardar_tabela

auth_bp = Blueprint('auth_bp', __name__)

COLUNAS_UTILIZADORES = ['Nome', 'Email', 'Password', 'Tipo', 'Telemovel']


def gerar_password_aleatoria():
    minusculas = string.ascii_lowercase
    maiusculas = string.ascii_uppercase
    digitos = string.digits
    especiais = "!@#$%^&*"

    pwd = [
        random.choice(minusculas),
        random.choice(maiusculas),
        random.choice(digitos),
        random.choice(especiais)
    ]

    todos = minusculas + maiusculas + digitos + especiais
    for _ in range(6):
        pwd.append(random.choice(todos))

    random.shuffle(pwd)
    return "".join(pwd)


def validar_password_forte(password):
    if not password or len(password) < 8:
        return "A palavra-passe deve ter pelo menos 8 caracteres."
    if not re.search(r"[A-Z]", password):
        return "A palavra-passe deve conter pelo menos uma letra maiúscula."
    if not re.search(r"[a-z]", password):
        return "A palavra-passe deve conter pelo menos uma letra minúscula."
    if not re.search(r"[0-9]", password):
        return "A palavra-passe deve conter pelo menos um número."
    if not re.search(r"[!@#$%^&*(),.?\":{}|<>]", password):
        return "A palavra-passe deve conter pelo menos um caractere especial (ex: !@#$%^&*)."
    return None


def _normalizar_df_utilizadores(df):
    if df is None or df.empty:
        return pd.DataFrame(columns=COLUNAS_UTILIZADORES)
    for col in COLUNAS_UTILIZADORES:
        if col not in df.columns:
            df[col] = ''
    df = df.copy()
    df['Nome'] = df['Nome'].fillna('').astype(str)
    df['Email'] = df['Email'].fillna('').astype(str)
    df['Password'] = df['Password'].fillna('').astype(str)
    df['Tipo'] = df['Tipo'].fillna('aluno').astype(str)
    df['Telemovel'] = df['Telemovel'].fillna('').astype(str)
    df['Telemovel'] = df['Telemovel'].apply(lambda x: x[:-2] if x.endswith('.0') else x)
    df['Telemovel'] = df['Telemovel'].replace('nan', '')
    return df


def carregar_utilizadores():
    inicializar_bd_aluno()
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT nome, email, password, tipo, telemovel FROM utilizadores ORDER BY id ASC")).mappings().all()
        if rows:
            df = pd.DataFrame([{
                'Nome': r['nome'],
                'Email': r['email'],
                'Password': r['password'],
                'Tipo': r['tipo'],
                'Telemovel': r['telemovel'] or ''
            } for r in rows])
            return _normalizar_df_utilizadores(df)
    except Exception as e:
        print(f"Erro ao ler utilizadores do Supabase: {e}")

    df = ler_tabela('utilizadores', COLUNAS_UTILIZADORES)
    return _normalizar_df_utilizadores(df)


def _verificar_password(stored_pass, plain_pass):
    if not stored_pass or plain_pass is None:
        return False
    stored_str = str(stored_pass)
    try:
        if check_password_hash(stored_str, plain_pass):
            return True
    except ValueError:
        pass
    return stored_str == plain_pass


def _guardar_password_utilizador(email, nova_password):
    nova_hash = generate_password_hash(nova_password)
    try:
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE utilizadores SET password = :password WHERE LOWER(TRIM(email)) = LOWER(TRIM(:email))"),
                {"password": nova_hash, "email": email}
            )
    except Exception as e:
        print(f"Erro ao atualizar password no Supabase: {e}")

    df = ler_tabela('utilizadores', COLUNAS_UTILIZADORES)
    if not df.empty:
        mask = df['Email'].astype(str).str.strip().str.lower() == str(email).strip().lower()
        if mask.any():
            df.loc[mask, 'Password'] = nova_hash
            guardar_tabela('utilizadores', df)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    erro = None
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        df = carregar_utilizadores()
        utilizador = df[df['Email'].astype(str).str.strip().str.lower() == email]

        if not utilizador.empty:
            row = utilizador.iloc[0]
            hashed_pw = str(row['Password'])
            if _verificar_password(hashed_pw, password):
                if hashed_pw == password:
                    _guardar_password_utilizador(row['Email'], password)
                session['user_email'] = str(row['Email'])
                session['user_name'] = str(row['Nome'])
                session['user_type'] = str(row['Tipo'])
                session['user_telemovel'] = str(row.get('Telemovel', ''))

                inicializar_bd_aluno()
                return redirect(url_for('index'))

        erro = "Email ou palavra-passe incorretos."

    return render_template_string("""
    <!DOCTYPE html>
    <html lang="pt">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>CáDoces - Login</title>
        <style>
            body { font-family: Arial, sans-serif; background-color: #fdfbf7; display: flex; justify-content: center; align-items: center; min-height: 100vh; margin: 0; color: #333; padding: 15px; box-sizing: border-box; }
            .login-card { background: #fffdf9; border: 2px solid #f3e5d0; border-radius: 12px; padding: 30px; width: 100%; max-width: 380px; box-shadow: 0 4px 10px rgba(0,0,0,0.03); box-sizing: border-box; }
            h2 { margin-top: 0; color: #111; text-align: center; margin-bottom: 25px; }
            .form-group { margin-bottom: 20px; }
            label { display: block; font-size: 13px; font-weight: bold; color: #333; margin-bottom: 6px; }
            .input-container { position: relative; display: flex; align-items: center; }
            input { width: 100%; padding: 12px; padding-right: 45px; border: 2px solid #f3e5d0; border-radius: 8px; box-sizing: border-box; font-size: 14px; outline: none; background: #fff; }
            .toggle-btn { position: absolute; right: 12px; background: none; border: none; cursor: pointer; font-size: 16px; color: #888; }
            .btn { width: 100%; background: #dfa673; color: #fff; border: none; padding: 12px; border-radius: 8px; font-weight: bold; cursor: pointer; font-size: 14px; }
            .btn:hover { background: #c8915f; }
            .error { color: #c62828; font-size: 13px; text-align: center; margin-bottom: 15px; background: #ffebee; padding: 8px; border-radius: 6px; }
        </style>
    </head>
    <body>
        <div class="login-card">
            <h2>CáDoces 🧁</h2>
            {% if erro %}
                <div class="error">{{ erro }}</div>
            {% endif %}
            <form method="POST">
                <div class="form-group">
                    <label>Email</label>
                    <input type="email" name="email" required placeholder="cadoces023@gmail.com">
                </div>
                <div class="form-group">
                    <label>Palavra-passe</label>
                    <div class="input-container">
                        <input type="password" name="password" id="loginPassword" required placeholder="••••••••">
                        <button type="button" class="toggle-btn" onclick="togglePassword('loginPassword', this)">👁️</button>
                    </div>
                </div>
                <button type="submit" class="btn">Entrar</button>
            </form>
        </div>

        <script>
            function togglePassword(fieldId, btn) {
                var input = document.getElementById(fieldId);
                if (input.type === "password") {
                    input.type = "text";
                    btn.textContent = "👁️‍🗨️";
                } else {
                    input.type = "password";
                    btn.textContent = "👁️";
                }
            }
        </script>
    </body>
    </html>
    """, erro=erro)


@auth_bp.route("/alterar_password", methods=["GET", "POST"])
def alterar_password():
    if 'user_email' not in session:
        return redirect(url_for('auth_bp.login'))

    mensagem = None
    erro = None

    if request.method == "POST":
        pass_atual = request.form.get("password_atual") or ""
        nova_pass = request.form.get("nova_password") or ""
        conf_pass = request.form.get("confirmar_password") or ""

        df = carregar_utilizadores()
        email_atual = str(session['user_email']).strip().lower()
        user_indices = df[df['Email'].astype(str).str.strip().str.lower() == email_atual].index

        if not user_indices.empty:
            idx = user_indices[0]
            hashed_pw = str(df.loc[idx, 'Password'])

            erro_forte = validar_password_forte(nova_pass)

            if not _verificar_password(hashed_pw, pass_atual):
                erro = "A palavra-passe atual está incorreta."
            elif erro_forte:
                erro = erro_forte
            elif nova_pass != conf_pass:
                erro = "A nova palavra-passe e a confirmação não coincidem."
            else:
                _guardar_password_utilizador(df.loc[idx, 'Email'], nova_pass)
                mensagem = "Palavra-passe alterada com sucesso!"
        else:
            erro = "Utilizador não encontrado."

    msg_html = f'<div class="msg" style="background:#e8f5e9; color:#2e7d32; padding:12px; border-radius:8px; margin-bottom:20px; font-weight:bold;">{mensagem}</div>' if mensagem else ''
    err_html = f'<div class="error" style="color:#c62828; font-size:13px; text-align:center; margin-bottom:15px; background:#ffebee; padding:8px; border-radius:6px;">{erro}</div>' if erro else ''

    return render_template_string("""
    <!DOCTYPE html>
    <html lang="pt">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>CáDoces - Alterar Palavra-passe</title>
        <style>
            body { font-family: Arial, sans-serif; background-color: #fdfbf7; margin: 0; padding: 20px; color: #333; box-sizing: border-box; }
            .container { max-width: 500px; margin: auto; }
            .card-box { background: #fffdf9; border: 2px solid #f3e5d0; border-radius: 12px; padding: 25px; box-shadow: 0 4px 6px rgba(0,0,0,0.02); box-sizing: border-box; }
            .form-group { margin-bottom: 18px; }
            label { display: block; font-size: 13px; font-weight: bold; color: #333; margin-bottom: 6px; }
            .input-container { position: relative; display: flex; align-items: center; }
            .form-control { width: 100%; padding: 10px; padding-right: 40px; border: 2px solid #f3e5d0; border-radius: 8px; background: #fff; font-size: 14px; outline: none; box-sizing: border-box; }
            .toggle-btn { position: absolute; right: 10px; background: none; border: none; cursor: pointer; font-size: 15px; color: #888; }
            .btn-submit { width: 100%; background: #dfa673; color: #fff; border: none; padding: 12px; border-radius: 8px; cursor: pointer; font-weight: bold; font-size: 14px; }
            .btn-submit:hover { background: #c8915f; }
            .back-link { display: inline-block; margin-bottom: 15px; color: #b85d19; text-decoration: none; font-weight: bold; font-size: 14px; }
            .rules { background: #f9f0e6; border: 1px solid #f3e5d0; padding: 12px; border-radius: 8px; font-size: 12px; color: #555; margin-bottom: 15px; line-height: 1.5; }

            @media screen and (max-width: 768px) {
                body { padding: 15px; }
                .card-box { padding: 20px; }
            }
        </style>
    </head>
    <body>
        <div class="container">
            <a href="/" class="back-link">← Voltar ao Painel Principal</a>
            <div class="card-box">
                <h2 style="margin-top:0; color:#111; font-size:20px; margin-bottom:15px;">Alterar Palavra-passe</h2>
                <div class="rules">
                    <strong>Regras de Segurança:</strong>
                    <ul style="margin: 5px 0 0 -15px; padding: 0;">
                        <li>Mínimo de 8 caracteres</li>
                        <li>Pelo menos uma letra maiúscula e uma minúscula</li>
                        <li>Pelo menos um número</li>
                        <li>Pelo menos um caractere especial (!@#$%^&*)</li>
                    </ul>
                </div>
                {{ msg_html | safe }}
                {{ err_html | safe }}
                <form method="POST">
                    <div class="form-group">
                        <label>Palavra-passe Atual</label>
                        <div class="input-container">
                            <input type="password" name="password_atual" id="passAtual" class="form-control" required placeholder="••••••••">
                            <button type="button" class="toggle-btn" onclick="togglePassword('passAtual', this)">👁️</button>
                        </div>
                    </div>
                    <div class="form-group">
                        <label>Nova Palavra-passe</label>
                        <div class="input-container">
                            <input type="password" name="nova_password" id="novaPass" class="form-control" required placeholder="••••••••">
                            <button type="button" class="toggle-btn" onclick="togglePassword('novaPass', this)">👁️</button>
                        </div>
                    </div>
                    <div class="form-group">
                        <label>Confirmar Nova Palavra-passe</label>
                        <div class="input-container">
                            <input type="password" name="confirmar_password" id="confPass" class="form-control" required placeholder="••••••••">
                            <button type="button" class="toggle-btn" onclick="togglePassword('confPass', this)">👁️</button>
                        </div>
                    </div>
                    <button type="submit" class="btn-submit">Atualizar Palavra-passe</button>
                </form>
            </div>
        </div>

        <script>
            function togglePassword(fieldId, btn) {
                var input = document.getElementById(fieldId);
                if (input.type === "password") {
                    input.type = "text";
                    btn.textContent = "👁️‍🗨️";
                } else {
                    input.type = "password";
                    btn.textContent = "👁️";
                }
            }
        </script>
    </body>
    </html>
    """, msg_html=msg_html, err_html=err_html)


@auth_bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for('auth_bp.login'))


@auth_bp.route("/admin/alunos", methods=["GET", "POST"])
def gerir_alunos():
    if session.get('user_type') != 'admin':
        return "Acesso não autorizado.", 403

    df = carregar_utilizadores()
    mensagem = None

    if request.method == "POST":
        nome = (request.form.get("nome") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        telemovel = (request.form.get("telemovel") or "").strip()

        if not df[df['Email'].astype(str).str.strip().str.lower() == email].empty:
            mensagem = "⚠️ Já existe um utilizador com este email!"
        else:
            password_temporaria = gerar_password_aleatoria()
            try:
                with engine.begin() as conn:
                    conn.execute(text("""
                        INSERT INTO utilizadores (nome, email, password, tipo, telemovel)
                        VALUES (:nome, :email, :password, :tipo, :telemovel)
                    """), {
                        "nome": nome,
                        "email": email,
                        "password": generate_password_hash(password_temporaria),
                        "tipo": "aluno",
                        "telemovel": telemovel
                    })
                df = carregar_utilizadores()
                mensagem = f"✅ Aluno adicionado com sucesso! Palavra-passe temporária gerada: <strong>{password_temporaria}</strong> (Guarde esta palavra-passe para partilhar com o aluno)."
            except Exception as e:
                mensagem = f"⚠️ Erro ao registar aluno: {e}"

    linhas_alunos = ""
    for idx, row in df.iterrows():
        nome_val = str(row.get('Nome', '')).replace("'", "\\'")
        email_val = str(row.get('Email', '')).replace("'", "\\'")
        tel_val = str(row.get('Telemovel', ''))
        if tel_val == 'nan' or not tel_val:
            tel_val = ''

        tipo_perfil = str(row.get('Tipo', 'aluno'))

        linhas_alunos += f"""
        <tr>
            <td data-label="Nome">{row.get('Nome')}</td>
            <td data-label="Email">{row.get('Email')}</td>
            <td data-label="Telemóvel">{tel_val if tel_val else '<span style="color: #999; font-style: italic;">Não definido</span>'}</td>
            <td data-label="Perfil"><span style="background: {'#e8f5e9' if tipo_perfil=='admin' else '#fff3e0'}; color: {'#2e7d32' if tipo_perfil=='admin' else '#b85d19'}; padding: 4px 8px; border-radius: 6px; font-weight: bold; font-size: 12px;">{tipo_perfil.upper()}</span></td>
            <td data-label="Ações">
                <div style="display: flex; align-items: center; gap: 12px; justify-content: flex-end;">
                    {'<button type="button" onclick="abrirModalEditarAluno(' + str(idx) + ', \'' + nome_val + '\', \'' + email_val + '\', \'' + tel_val + '\')" style="background: none; border: none; cursor: pointer; font-size: 16px;" title="Editar">✏️</button>' if tipo_perfil != 'admin' else ''}
                    {'<a href="/admin/alunos/apagar/' + str(idx) + '" onclick="return confirm(\'Remover o acesso deste aluno?\')" style="color: #c62828; text-decoration: none; font-size: 16px;" title="Apagar Acesso">🗑️</a>' if tipo_perfil != 'admin' else '<i>Protegido</i>'}
                </div>
            </td>
        </tr>
        """

    msg_html = f'<div style="background: #e8f5e9; color: #2e7d32; padding: 15px; border-radius: 8px; margin-bottom: 20px; font-size: 14px; border: 1px solid #c8e6c9;">{mensagem}</div>' if mensagem else ''

    return render_template_string("""
    <!DOCTYPE html>
    <html lang="pt">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>CáDoces - Gestão de Alunos</title>
        <style>
            body { font-family: Arial, sans-serif; background-color: #fdfbf7; margin: 0; padding: 30px; color: #333; box-sizing: border-box; }
            .container { max-width: 950px; margin: auto; }
            .card-box { background: #fffdf9; border: 2px solid #f3e5d0; border-radius: 12px; padding: 30px; margin-bottom: 25px; box-shadow: 0 4px 6px rgba(0,0,0,0.02); box-sizing: border-box; }
            .card-title { font-size: 18px; font-weight: bold; color: #111; margin-bottom: 20px; }
            .form-grid { display: grid; grid-template-columns: 1fr 1fr 1fr auto; gap: 15px; align-items: flex-end; }
            .form-group label { display: block; font-size: 13px; font-weight: bold; color: #333; margin-bottom: 6px; }
            .form-control { width: 100%; padding: 10px; border: 2px solid #f3e5d0; border-radius: 8px; background: #fff; font-size: 14px; outline: none; box-sizing: border-box; }
            .btn-submit { background: #dfa673; color: #fff; border: none; padding: 11px 20px; border-radius: 8px; cursor: pointer; font-weight: bold; font-size: 14px; }
            .btn-submit:hover { background: #c8915f; }
            table { width: 100%; border-collapse: collapse; margin-top: 15px; }
            th { background: transparent; color: #888; font-size: 12px; font-weight: bold; padding: 12px 10px; text-align: left; border-bottom: 2px solid #f3e5d0; text-transform: uppercase; }
            td { padding: 12px 10px; border-bottom: 1px solid #f3e5d0; color: #444; font-size: 14px; }
            .back-link { display: inline-block; margin-bottom: 15px; color: #b85d19; text-decoration: none; font-weight: bold; font-size: 14px; }
            .modal { display: none; position: fixed; z-index: 1000; left: 0; top: 0; width: 100%; height: 100%; background-color: rgba(0,0,0,0.4); padding-top: 60px; overflow-y: auto; box-sizing: border-box; }
            .modal-content { background-color: #fffdf9; margin: auto; padding: 30px; border: 2px solid #f3e5d0; width: 450px; max-width: 90%; border-radius: 12px; box-shadow: 0 4px 10px rgba(0,0,0,0.1); position: relative; box-sizing: border-box; }
            .close-btn { position: absolute; right: 20px; top: 20px; font-size: 18px; cursor: pointer; color: #888; font-weight: bold; }

            @media screen and (max-width: 768px) {
                body { padding: 15px; }
                .form-grid { grid-template-columns: 1fr; }
                table, thead, tbody, th, td, tr { display: block; }
                thead tr { position: absolute; top: -9999px; left: -9999px; }
                tr { background: #fff; border: 2px solid #f3e5d0; border-radius: 12px; margin-bottom: 15px; padding: 15px; }
                td { border: none !important; position: relative; padding-left: 45% !important; text-align: right; padding-top: 8px; padding-bottom: 8px; }
                td::before { position: absolute; left: 15px; width: 40%; padding-right: 10px; white-space: nowrap; text-align: left; font-weight: bold; color: #888; content: attr(data-label); }
            }
        </style>
    </head>
    <body>
        <div class="container">
            <a href="/" class="back-link">← Voltar ao Painel Principal</a>

            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; flex-wrap: wrap; gap: 10px;">
                <h1>Gestão de Alunos e Acessos</h1>
                <div>
                    <a href="/alterar_password" style="color: #b85d19; text-decoration: none; font-weight: bold; font-size: 14px; margin-right: 15px;">🔑 Alterar Palavra-passe</a>
                    <a href="/logout" style="color: #c62828; text-decoration: none; font-weight: bold; font-size: 14px;">Terminar Sessão 🚪</a>
                </div>
            </div>

            {{ msg_html | safe }}

            <div class="card-box">
                <div class="card-title">Adicionar Novo Aluno</div>
                <p style="font-size: 13px; color: #666; margin-top: -10px; margin-bottom: 15px;">Ao registar um novo aluno, será gerada automaticamente uma <strong>palavra-passe temporária única</strong> e associado o telemóvel para os testes de WhatsApp.</p>
                <form method="POST">
                    <div class="form-grid">
                        <div class="form-group">
                            <label>Nome do Aluno</label>
                            <input type="text" name="nome" class="form-control" required placeholder="Ex: Maria Silva">
                        </div>
                        <div class="form-group">
                            <label>Email de Acesso</label>
                            <input type="email" name="email" class="form-control" required placeholder="aluno@email.com">
                        </div>
                        <div class="form-group">
                            <label>Telemóvel (ex: 351912345678)</label>
                            <input type="text" name="telemovel" class="form-control" placeholder="3519...">
                        </div>
                        <div>
                            <button type="submit" class="btn-submit" style="width: 100%;">Gerir Acesso</button>
                        </div>
                    </div>
                </form>
            </div>

            <div class="card-box">
                <div class="card-title">Utilizadores Registados</div>
                <table>
                    <thead>
                        <tr>
                            <th>Nome</th>
                            <th>Email</th>
                            <th>Telemóvel</th>
                            <th>Tipo de Perfil</th>
                            <th style="text-align: right;">Ações</th>
                        </tr>
                    </thead>
                    <tbody>
                        {{ linhas_alunos | safe }}
                    </tbody>
                </table>
            </div>
        </div>

        <!-- MODAL EDITAR ALUNO -->
        <div id="modalEditarAluno" class="modal">
            <div class="modal-content">
                <span class="close-btn" onclick="fecharModalEditarAluno()">&times;</span>
                <h3 style="margin-top:0; color:#111; font-size:20px; margin-bottom:20px;">Editar Dados do Aluno</h3>
                <form id="formEditarAluno" method="POST">
                    <div class="form-group" style="margin-bottom: 15px;">
                        <label>Nome do Aluno</label>
                        <input type="text" name="nome" id="edit_nome" class="form-control" required>
                    </div>
                    <div class="form-group" style="margin-bottom: 15px;">
                        <label>Email de Acesso</label>
                        <input type="email" name="email" id="edit_email" class="form-control" required>
                    </div>
                    <div class="form-group" style="margin-bottom: 20px;">
                        <label>Telemóvel (ex: 351912345678)</label>
                        <input type="text" name="telemovel" id="edit_telemovel" class="form-control" placeholder="3519...">
                    </div>
                    <div style="display: flex; justify-content: flex-end; gap: 10px; flex-wrap: wrap;">
                        <button type="button" class="btn-submit" style="background: #ccc;" onclick="fecharModalEditarAluno()">Cancelar</button>
                        <button type="submit" class="btn-submit">Guardar Alterações</button>
                    </div>
                </form>
            </div>
        </div>

        <script>
            function abrirModalEditarAluno(idx, nome, email, telemovel) {
                document.getElementById('formEditarAluno').action = "/admin/alunos/editar/" + idx;
                document.getElementById('edit_nome').value = nome;
                document.getElementById('edit_email').value = email;
                document.getElementById('edit_telemovel').value = telemovel === 'nan' ? '' : telemovel;
                document.getElementById('modalEditarAluno').style.display = 'block';
            }

            function fecharModalEditarAluno() {
                document.getElementById('modalEditarAluno').style.display = 'none';
            }
        </script>
    </body>
    </html>
    """, msg_html=msg_html, linhas_alunos=linhas_alunos)


@auth_bp.route("/admin/alunos/editar/<int:id_idx>", methods=["POST"])
def editar_aluno(id_idx):
    if session.get('user_type') != 'admin':
        return "Acesso não autorizado.", 403

    df = carregar_utilizadores()
    if id_idx in df.index and str(df.loc[id_idx, 'Tipo']) != 'admin':
        email_antigo = str(df.loc[id_idx, 'Email'])
        novo_nome = str(request.form.get("nome") or "").strip()
        novo_email = str(request.form.get("email") or "").strip().lower()
        novo_tel = str(request.form.get("telemovel") or "").strip()

        try:
            with engine.begin() as conn:
                conn.execute(text("""
                    UPDATE utilizadores
                    SET nome = :nome, email = :novo_email, telemovel = :telemovel
                    WHERE LOWER(TRIM(email)) = LOWER(TRIM(:email_antigo)) AND tipo != 'admin'
                """), {
                    "nome": novo_nome,
                    "novo_email": novo_email,
                    "telemovel": novo_tel,
                    "email_antigo": email_antigo
                })
        except Exception as e:
            print(f"Erro ao editar aluno no Supabase: {e}")

    return redirect(url_for('auth_bp.gerir_alunos'))


@auth_bp.route("/admin/alunos/apagar/<int:id_idx>")
def apagar_aluno(id_idx):
    if session.get('user_type') != 'admin':
        return "Acesso não autorizado.", 403

    df = carregar_utilizadores()
    if id_idx in df.index and str(df.loc[id_idx, 'Tipo']) != 'admin':
        email_alvo = str(df.loc[id_idx, 'Email'])
        try:
            with engine.begin() as conn:
                conn.execute(
                    text("DELETE FROM utilizadores WHERE LOWER(TRIM(email)) = LOWER(TRIM(:email)) AND tipo != 'admin'"),
                    {"email": email_alvo}
                )
        except Exception as e:
            print(f"Erro ao apagar aluno no Supabase: {e}")

    return redirect(url_for('auth_bp.gerir_alunos'))