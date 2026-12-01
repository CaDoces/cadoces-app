import os
import datetime
import random
import string
import re
import json

import pandas as pd
from flask import Flask, render_template_string, session, redirect, url_for, request
from flask_httpauth import HTTPBasicAuth
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import text

# Importação dos módulos da CáDoces e do motor do Supabase (database.py)
from routes_receitas import receitas_bp
from routes_ingredientes import ingredientes_bp
from routes_clientes import clientes_bp
from routes_encomendas import encomendas_bp, EXCEL_ORCAMENTOS, EXCEL_ENCOMENDAS, carregar_dados
from routes_compras import compras_bp
from routes_despesas import despesas_bp
from routes_maodeobra import maodeobra_bp
from routes_suporte import suporte_bp
from routes_financeira import financeira_bp
from routes_portfolio import portfolio_bp
from database import engine, inicializar_bd_aluno

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'cadoces_segredo_super_importante')

# --- CONFIGURAÇÃO DA AUTENTICAÇÃO HTTP BASIC AUTH ---
auth = HTTPBasicAuth()

ADMIN_USER = os.environ.get('APP_USERNAME', 'cadoces')
ADMIN_PASS = os.environ.get('APP_PASSWORD', 'cadoces2026')


@auth.verify_password
def verify_password(username, password):
    if username == ADMIN_USER and password == ADMIN_PASS:
        return username
    return None


# Executar a inicialização centralizada no Supabase no arranque da aplicação
with app.app_context():
    try:
        inicializar_bd_aluno()
    except Exception as e:
        print(f"Aviso ao inicializar BD no arranque: {e}")


def _extrair_password(user_dict):
    if not user_dict:
        return ""
    return str(user_dict.get("password") or user_dict.get("password_hash") or "")


def _extrair_tipo(user_dict):
    if not user_dict:
        return "aluno"
    return str(user_dict.get("tipo") or user_dict.get("perfil") or "aluno")


def _extrair_telemovel(user_dict):
    if not user_dict:
        return ""
    return str(user_dict.get("telemovel") or user_dict.get("telefone") or "")


def obter_utilizador_por_email(email):
    try:
        with engine.connect() as conn:
            result = conn.execute(
                text("SELECT * FROM utilizadores WHERE LOWER(email) = LOWER(:email)"),
                {"email": email},
            ).mappings().first()
            return dict(result) if result else None
    except Exception as e:
        print(f"Erro ao obter utilizador: {e}")
        return None


def atualizar_password_bd(email, nova_password_hash):
    try:
        with engine.begin() as conn:
            conn.execute(
                text("""
                    UPDATE utilizadores
                    SET password = :password,
                        password_hash = :password,
                        updated_at = NOW()
                    WHERE LOWER(email) = LOWER(:email)
                """),
                {"password": nova_password_hash, "email": email},
            )
    except Exception:
        try:
            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE utilizadores SET password = :password WHERE LOWER(email) = LOWER(:email)"),
                    {"password": nova_password_hash, "email": email},
                )
        except Exception as e:
            print(f"Erro ao atualizar password: {e}")


def gerar_password_aleatoria():
    minusculas = string.ascii_lowercase
    maiusculas = string.ascii_uppercase
    digitos = string.digits
    especiais = "!@#$%^&*"

    pwd = [
        random.choice(minusculas),
        random.choice(maiusculas),
        random.choice(digitos),
        random.choice(especiais),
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
        return "A palavra-passe deve conter pelo menos um caractere especial."
    return None


# Registo de todos os Blueprints
app.register_blueprint(receitas_bp)
app.register_blueprint(ingredientes_bp)
app.register_blueprint(clientes_bp)
app.register_blueprint(encomendas_bp)
app.register_blueprint(compras_bp)
app.register_blueprint(despesas_bp)
app.register_blueprint(maodeobra_bp)
app.register_blueprint(suporte_bp)
app.register_blueprint(financeira_bp)
app.register_blueprint(portfolio_bp)


@app.before_request
def verificar_autenticacao():
    rotas_livres = ['login', 'recuperar_password', 'static']
    if request.endpoint not in rotas_livres and 'user_email' not in session:
        return redirect(url_for('login'))


@app.route("/login", methods=["GET", "POST"])
def login():
    erro = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "").strip()

        utilizador = obter_utilizador_por_email(email)

        if not utilizador and email == "cadoces023@gmail.com":
            try:
                senha_hash = generate_password_hash("1234")
                with engine.begin() as conn:
                    conn.execute(text("""
                        CREATE TABLE IF NOT EXISTS utilizadores (
                            id SERIAL PRIMARY KEY,
                            nome VARCHAR(150) NOT NULL,
                            email VARCHAR(150) UNIQUE NOT NULL,
                            password VARCHAR(255) NOT NULL,
                            password_hash VARCHAR(255),
                            tipo VARCHAR(50) NOT NULL DEFAULT 'aluno',
                            perfil VARCHAR(50) DEFAULT 'aluno',
                            telemovel VARCHAR(50),
                            telefone VARCHAR(50),
                            user_key TEXT DEFAULT 'cadoces023@gmail.com',
                            created_at TIMESTAMPTZ DEFAULT NOW(),
                            updated_at TIMESTAMPTZ DEFAULT NOW()
                        );
                        INSERT INTO utilizadores (nome, email, password, password_hash, tipo, perfil, telemovel, telefone, user_key)
                        VALUES (:nome, :email, :password, :password_hash, :tipo, :perfil, :telemovel, :telefone, :user_key)
                        ON CONFLICT (email) DO UPDATE SET
                            password = EXCLUDED.password,
                            password_hash = EXCLUDED.password_hash;
                    """), {
                        "nome": "Cátia Cardoso",
                        "email": "cadoces023@gmail.com",
                        "password": senha_hash,
                        "password_hash": senha_hash,
                        "tipo": "admin",
                        "perfil": "admin",
                        "telemovel": "351910313162",
                        "telefone": "351910313162",
                        "user_key": "cadoces023@gmail.com",
                    })
                utilizador = obter_utilizador_por_email(email)
            except Exception as e:
                print(f"Erro ao criar admin de emergência: {e}")

        if utilizador:
            stored_pass = _extrair_password(utilizador)
            login_valido = False

            if stored_pass:
                try:
                    if check_password_hash(stored_pass, password):
                        login_valido = True
                except Exception:
                    pass
                if not login_valido and stored_pass == password:
                    login_valido = True

            if not login_valido and email == "cadoces023@gmail.com" and password == "1234":
                atualizar_password_bd(email, generate_password_hash("1234"))
                login_valido = True

            if login_valido:
                session['user_email'] = utilizador['email']
                session['user_name'] = utilizador.get('nome') or 'Cátia Cardoso'
                session['user_type'] = _extrair_tipo(utilizador)
                session['user_telemovel'] = _extrair_telemovel(utilizador)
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
            .forgot-link { display: block; text-align: right; font-size: 12px; color: #b85d19; text-decoration: none; margin-top: 6px; font-weight: bold; }
            .forgot-link:hover { text-decoration: underline; }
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
                    <a href="/recuperar_password" class="forgot-link">Esqueceu-se da palavra-passe?</a>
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


@app.route("/recuperar_password", methods=["GET", "POST"])
def recuperar_password():
    mensagem = None
    erro = None

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        utilizador = obter_utilizador_por_email(email)

        if utilizador:
            nova_pass_temp = gerar_password_aleatoria()
            atualizar_password_bd(email, generate_password_hash(nova_pass_temp))

            try:
                with engine.begin() as conn:
                    conn.execute(text("""
                        CREATE TABLE IF NOT EXISTS pedidos_recuperacao (
                            id SERIAL PRIMARY KEY,
                            email VARCHAR(150) NOT NULL,
                            pass_temporaria VARCHAR(255) NOT NULL,
                            data_pedido TIMESTAMPTZ DEFAULT NOW()
                        );
                        INSERT INTO pedidos_recuperacao (email, pass_temporaria)
                        VALUES (:email, :pass)
                    """), {"email": email, "pass": nova_pass_temp})
            except Exception as e:
                print(f"Erro ao registar pedido de recuperação: {e}")

            mensagem = "O pedido de reposição foi enviado com sucesso para a administração da CáDoces."
        else:
            erro = "Email não encontrado na base de dados de utilizadores."

    return render_template_string("""
    <!DOCTYPE html>
    <html lang="pt">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>CáDoces - Reposição de Palavra-passe</title>
        <style>
            body { font-family: Arial, sans-serif; background-color: #fdfbf7; display: flex; justify-content: center; align-items: center; min-height: 100vh; margin: 0; color: #333; padding: 15px; box-sizing: border-box; }
            .card-box { background: #fffdf9; border: 2px solid #f3e5d0; border-radius: 12px; padding: 30px; width: 100%; max-width: 420px; box-shadow: 0 4px 10px rgba(0,0,0,0.03); box-sizing: border-box; }
            h2 { margin-top: 0; color: #111; text-align: center; margin-bottom: 15px; font-size: 20px; }
            p.sub { font-size: 13px; color: #666; text-align: center; margin-bottom: 20px; line-height: 1.4; }
            .form-group { margin-bottom: 20px; }
            label { display: block; font-size: 13px; font-weight: bold; color: #333; margin-bottom: 6px; }
            input { width: 100%; padding: 12px; border: 2px solid #f3e5d0; border-radius: 8px; box-sizing: border-box; font-size: 14px; outline: none; background: #fff; }
            .btn { width: 100%; background: #dfa673; color: #fff; border: none; padding: 12px; border-radius: 8px; font-weight: bold; cursor: pointer; font-size: 14px; }
            .btn:hover { background: #c8915f; }
            .msg { background: #e8f5e9; color: #2e7d32; padding: 12px; border-radius: 8px; margin-bottom: 20px; font-size: 13px; line-height: 1.5; border: 1px solid #c8e6c9; word-break: break-all; }
            .error { color: #c62828; font-size: 13px; text-align: center; margin-bottom: 15px; background: #ffebee; padding: 8px; border-radius: 6px; }
            .back-link { display: block; text-align: center; margin-top: 18px; color: #b85d19; text-decoration: none; font-weight: bold; font-size: 13px; }
            .back-link:hover { text-decoration: underline; }
        </style>
    </head>
    <body>
        <div class="card-box">
            <h2>Repor Palavra-passe 🔑</h2>
            <p class="sub">Introduza o email associado à sua conta para submeter um pedido de recuperação interno à administração.</p>

            {% if mensagem %}
                <div class="msg">{{ mensagem }}</div>
            {% endif %}

            {% if erro %}
                <div class="error">{{ erro }}</div>
            {% endif %}

            <form method="POST">
                <div class="form-group">
                    <label>Email de Acesso</label>
                    <input type="email" name="email" required placeholder="cadoces023@gmail.com">
                </div>
                <button type="submit" class="btn">Submeter Pedido à Administração</button>
            </form>

            <a href="/login" class="back-link">← Voltar ao Login</a>
        </div>
    </body>
    </html>
    """, mensagem=mensagem, erro=erro)


@app.route("/admin/pedidos_recuperacao")
@auth.login_required
def listar_pedidos_recuperacao():
    if session.get('user_type') != 'admin':
        return "Acesso não autorizado.", 403

    try:
        with engine.connect() as conn:
            pedidos = conn.execute(text("SELECT * FROM pedidos_recuperacao ORDER BY id DESC")).mappings().all()
    except Exception:
        pedidos = []

    linhas = ""
    for p in pedidos:
        pid_str = str(p.get('id', ''))
        email_str = str(p.get('email', ''))
        pass_str = str(p.get('pass_temporaria') or p.get('token') or '')
        data_str = str(p.get('data_pedido') or p.get('created_at') or '')

        linhas += (
            "<tr>"
            "<td>" + pid_str + "</td>"
            "<td><strong>" + email_str + "</strong></td>"
            "<td><code style=\"background: #f9f0e6; color: #b85d19; padding: 4px 8px; border-radius: 4px; font-size: 15px; font-weight: bold;\">" + pass_str + "</code></td>"
            "<td>" + data_str + "</td>"
            "<td><a href=\"/admin/pedidos_recuperacao/apagar/" + pid_str + "\" style=\"color: #c62828; text-decoration: none; font-weight: bold;\">🗑️ Marcar como Resolvido</a></td>"
            "</tr>"
        )

    return render_template_string("""
    <!DOCTYPE html>
    <html lang="pt">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>CáDoces - Pedidos de Recuperação</title>
        <style>
            body { font-family: Arial, sans-serif; background-color: #fdfbf7; margin: 0; padding: 30px; color: #333; box-sizing: border-box; }
            .container { max-width: 900px; margin: auto; }
            .card-box { background: #fffdf9; border: 2px solid #f3e5d0; border-radius: 12px; padding: 30px; box-shadow: 0 4px 6px rgba(0,0,0,0.02); }
            h2 { margin-top: 0; color: #111; font-size: 20px; margin-bottom: 10px; }
            p { font-size: 13px; color: #666; margin-bottom: 20px; }
            table { width: 100%; border-collapse: collapse; margin-top: 15px; }
            th { background: #f9f0e6; color: #4A3B32; font-size: 12px; font-weight: bold; padding: 12px 10px; text-align: left; border-bottom: 2px solid #f3e5d0; text-transform: uppercase; }
            td { padding: 12px 10px; border-bottom: 1px solid #f3e5d0; color: #444; font-size: 14px; }
            .back-link { display: inline-block; margin-bottom: 15px; color: #b85d19; text-decoration: none; font-weight: bold; font-size: 14px; }
        </style>
    </head>
    <body>
        <div class="container">
            <a href="/" class="back-link">← Voltar ao Painel Principal</a>
            <div class="card-box">
                <h2>🔑 Pedidos Internos de Recuperação de Palavra-passe</h2>
                <p>Aqui podes consultar as palavras-passe temporárias geradas para os utilizadores que solicitaram recuperação no ecrã de login.</p>
                <table>
                    <thead>
                        <tr>
                            <th>ID</th>
                            <th>Email do Utilizador</th>
                            <th>Palavra-passe Temporária Gerada</th>
                            <th>Data do Pedido</th>
                            <th>Ações</th>
                        </tr>
                    </thead>
                    <tbody>
                        {{ linhas | safe }}
                    </tbody>
                </table>
            </div>
        </div>
    </body>
    </html>
    """, linhas=linhas)


@app.route("/admin/pedidos_recuperacao/apagar/<int:pid>")
@auth.login_required
def apagar_pedido_recuperacao(pid):
    if session.get('user_type') != 'admin':
        return "Acesso não autorizado.", 403

    try:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM pedidos_recuperacao WHERE id = :pid"), {"pid": pid})
    except Exception as e:
        print(f"Erro ao apagar pedido: {e}")

    return redirect(url_for('listar_pedidos_recuperacao'))


@app.route("/alterar_password", methods=["GET", "POST"])
@auth.login_required
def alterar_password():
    if 'user_email' not in session:
        return redirect(url_for('login'))

    mensagem = None
    erro = None

    if request.method == "POST":
        pass_atual = request.form.get("password_atual", "")
        nova_pass = request.form.get("nova_password", "")
        conf_pass = request.form.get("confirmar_password", "")

        email_atual = session['user_email']
        utilizador = obter_utilizador_por_email(email_atual)

        if utilizador:
            erro_forte = validar_password_forte(nova_pass)
            stored_pass = _extrair_password(utilizador)

            pass_ok = False
            if stored_pass:
                try:
                    pass_ok = check_password_hash(stored_pass, pass_atual) or (stored_pass == pass_atual)
                except Exception:
                    pass_ok = stored_pass == pass_atual

            if not pass_ok:
                erro = "A palavra-passe atual está incorreta."
            elif erro_forte:
                erro = erro_forte
            elif nova_pass != conf_pass:
                erro = "A nova palavra-passe e a confirmação não coincidem."
            else:
                atualizar_password_bd(email_atual, generate_password_hash(nova_pass))
                mensagem = "Palavra-passe alterada com sucesso!"
        else:
            erro = "Utilizador não encontrado."

    msg_html = '<div class="msg" style="background:#e8f5e9; color:#2e7d32; padding:12px; border-radius:8px; margin-bottom:20px; font-weight:bold;">' + str(mensagem) + '</div>' if mensagem else ''
    err_html = '<div class="error" style="color:#c62828; font-size:13px; text-align:center; margin-bottom:15px; background:#ffebee; padding:8px; border-radius:6px;">' + str(erro) + '</div>' if erro else ''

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


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.route("/admin/alunos", methods=["GET", "POST"])
@auth.login_required
def gerir_alunos():
    if session.get('user_type') != 'admin':
        return "Acesso não autorizado.", 403

    mensagem = None

    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        email = request.form.get("email", "").strip().lower()
        telemovel = request.form.get("telemovel", "").strip()

        utilizador_existente = obter_utilizador_por_email(email)
        if utilizador_existente:
            mensagem = "⚠️ Já existe um utilizador com este email!"
        else:
            password_temporaria = gerar_password_aleatoria()
            try:
                senha_hash = generate_password_hash(password_temporaria)
                with engine.begin() as conn:
                    conn.execute(text("""
                        INSERT INTO utilizadores (nome, email, password, password_hash, tipo, perfil, telemovel, telefone, user_key)
                        VALUES (:nome, :email, :password, :password_hash, :tipo, :perfil, :telemovel, :telefone, :user_key)
                    """), {
                        "nome": nome,
                        "email": email,
                        "password": senha_hash,
                        "password_hash": senha_hash,
                        "tipo": "aluno",
                        "perfil": "aluno",
                        "telemovel": telemovel,
                        "telefone": telemovel,
                        "user_key": email,
                    })
                mensagem = "✅ Aluno registado com sucesso! Palavra-passe temporária gerada: <strong>" + password_temporaria + "</strong>"
            except Exception as e:
                mensagem = "⚠️ Erro ao registar aluno: " + str(e)

    try:
        with engine.connect() as conn:
            alunos = conn.execute(text("SELECT * FROM utilizadores ORDER BY id ASC")).mappings().all()
    except Exception:
        alunos = []

    linhas_alunos = ""
    for u in alunos:
        idx_int = int(u['id'])
        idx_str = str(idx_int)
        nome_raw = str(u.get('nome') or '')
        email_raw = str(u.get('email') or '')
        tel_raw = str(_extrair_telemovel(u))
        tipo_perfil = _extrair_tipo(u)

        nome_js = json.dumps(nome_raw)
        email_js = json.dumps(email_raw)
        tel_js = json.dumps(tel_raw)

        if tipo_perfil != 'admin':
            btn_editar = (
                f'<button type="button" onclick=\'abrirModalEditarAluno({idx_int}, {nome_js}, {email_js}, {tel_js})\''
                f' style="background: none; border: none; cursor: pointer; font-size: 16px;" title="Editar">✏️</button>'
            )
            btn_apagar = (
                f'<a href="/admin/alunos/apagar/{idx_str}" onclick="return confirm(\'Remover o acesso deste aluno?\')"'
                f' style="color: #c62828; text-decoration: none; font-size: 16px;" title="Apagar Acesso">🗑️</a>'
            )
        else:
            btn_editar = ''
            btn_apagar = '<i>Protegido</i>'

        bg_cor = '#e8f5e9' if tipo_perfil == 'admin' else '#fff3e0'
        txt_cor = '#2e7d32' if tipo_perfil == 'admin' else '#b85d19'
        tipo_upper = tipo_perfil.upper()

        tag_perfil = f'<span style="background: {bg_cor}; color: {txt_cor}; padding: 4px 8px; border-radius: 6px; font-weight: bold; font-size: 12px;">{tipo_upper}</span>'
        tel_display = tel_raw if tel_raw else '<span style="color: #999; font-style: italic;">Não definido</span>'

        linhas_alunos += (
            "<tr>"
            f'<td data-label="Nome">{nome_raw}</td>'
            f'<td data-label="Email">{email_raw}</td>'
            f'<td data-label="Telemóvel">{tel_display}</td>'
            f'<td data-label="Perfil">{tag_perfil}</td>'
            '<td data-label="Ações">'
            '<div style="display: flex; align-items: center; gap: 12px; justify-content: flex-end;">'
            f"{btn_editar}{btn_apagar}"
            "</div>"
            "</td>"
            "</tr>"
        )

    msg_html = '<div style="background: #e8f5e9; color: #2e7d32; padding: 15px; border-radius: 8px; margin-bottom: 20px; font-size: 14px; border: 1px solid #c8e6c9;">' + str(mensagem) + '</div>' if mensagem else ''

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
                    <a href="/admin/pedidos_recuperacao" style="background: #f9f0e6; color: #b85d19; padding: 8px 12px; border-radius: 8px; text-decoration: none; font-weight: bold; font-size: 14px; margin-right: 15px;">🔔 Pedidos de Recuperação</a>
                    <a href="/alterar_password" style="color: #b85d19; text-decoration: none; font-weight: bold; font-size: 14px; margin-right: 15px;">🔑 Alterar Palavra-passe</a>
                    <a href="/logout" style="color: #c62828; text-decoration: none; font-weight: bold; font-size: 14px;">Terminar Sessão 🚪</a>
                </div>
            </div>

            {{ msg_html | safe }}

            <div class="card-box">
                <div class="card-title">Adicionar Novo Aluno</div>
                <p style="font-size: 13px; color: #666; margin-top: -10px; margin-bottom: 15px;">Ao registar um novo aluno, será gerada automaticamente uma <strong>palavra-passe temporária única</strong>.</p>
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
                document.getElementById('edit_telemovel').value = (!telemovel || telemovel === 'nan') ? '' : telemovel;
                document.getElementById('modalEditarAluno').style.display = 'block';
            }

            function fecharModalEditarAluno() {
                document.getElementById('modalEditarAluno').style.display = 'none';
            }
        </script>
    </body>
    </html>
    """, msg_html=msg_html, linhas_alunos=linhas_alunos)


@app.route("/admin/alunos/editar/<int:id_idx>", methods=["POST"])
@auth.login_required
def editar_aluno(id_idx):
    if session.get('user_type') != 'admin':
        return "Acesso não autorizado.", 403

    nome = request.form.get("nome", "").strip()
    email = request.form.get("email", "").strip().lower()
    telemovel = request.form.get("telemovel", "").strip()

    try:
        with engine.begin() as conn:
            conn.execute(text("""
                UPDATE utilizadores
                SET nome = :nome,
                    email = :email,
                    telemovel = :telemovel,
                    telefone = :telemovel,
                    updated_at = NOW()
                WHERE id = :id AND COALESCE(tipo, perfil, 'aluno') != 'admin'
            """), {
                "nome": nome,
                "email": email,
                "telemovel": telemovel,
                "id": id_idx,
            })
    except Exception:
        try:
            with engine.begin() as conn:
                conn.execute(text("""
                    UPDATE utilizadores
                    SET nome = :nome, email = :email, telemovel = :telemovel
                    WHERE id = :id AND tipo != 'admin'
                """), {
                    "nome": nome,
                    "email": email,
                    "telemovel": telemovel,
                    "id": id_idx,
                })
        except Exception as e:
            print(f"Erro ao editar aluno: {e}")

    return redirect(url_for('gerir_alunos'))


@app.route("/admin/alunos/apagar/<int:id_idx>")
@auth.login_required
def apagar_aluno(id_idx):
    if session.get('user_type') != 'admin':
        return "Acesso não autorizado.", 403

    try:
        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM utilizadores WHERE id = :id AND COALESCE(tipo, perfil, 'aluno') != 'admin'"),
                {"id": id_idx},
            )
    except Exception:
        try:
            with engine.begin() as conn:
                conn.execute(text("DELETE FROM utilizadores WHERE id = :id AND tipo != 'admin'"), {"id": id_idx})
        except Exception as e:
            print(f"Erro ao apagar aluno: {e}")

    return redirect(url_for('gerir_alunos'))


# --- PAINEL PRINCIPAL ---

@app.route("/")
@auth.login_required
def index():
    user_name = session.get('user_name', 'Cátia Cardoso')
    user_type = session.get('user_type', 'aluno')
    user_email = session.get('user_email', 'cadoces023@gmail.com')

    hoje = datetime.date.today()
    limite = hoje + datetime.timedelta(days=3)

    alertas_urgentes = []

    try:
        df_orc = carregar_dados(EXCEL_ORCAMENTOS, ['ID', 'Nome', 'Cliente', 'DataEntrega', 'Estado', 'Total'])
    except Exception:
        df_orc = pd.DataFrame(columns=['ID', 'Nome', 'Cliente', 'DataEntrega', 'Estado', 'Total'])

    try:
        df_enc = carregar_dados(EXCEL_ENCOMENDAS, ['ID', 'Cliente', 'DataEntrega', 'Estado', 'Valor', 'Nome'])
    except Exception:
        df_enc = pd.DataFrame(columns=['ID', 'Cliente', 'DataEntrega', 'Estado', 'Valor', 'Nome'])

    if isinstance(df_orc, pd.DataFrame) and not df_orc.empty:
        for _, r in df_orc.iterrows():
            d_str = str(r.get('DataEntrega', ''))
            if d_str and d_str not in ('nan', 'None', 'NaT'):
                try:
                    data_entrega = datetime.datetime.strptime(d_str[:10], '%Y-%m-%d').date()
                    if hoje <= data_entrega <= limite:
                        dias_diff = (data_entrega - hoje).days
                        tempo_txt = "Hoje!" if dias_diff == 0 else ("Amanhã!" if dias_diff == 1 else f"Daqui a {dias_diff} dias")
                        alertas_urgentes.append({
                            'data': data_entrega.strftime('%d/%m/%Y'),
                            'tempo': tempo_txt,
                            'cliente': str(r.get('Cliente') or 'Cliente'),
                            'nome': str(r.get('Nome') or 'Orçamento'),
                            'tipo': 'Orçamento / Pendente',
                        })
                except Exception:
                    pass

    if isinstance(df_enc, pd.DataFrame) and not df_enc.empty:
        for _, r in df_enc.iterrows():
            d_str = str(r.get('DataEntrega', ''))
            if d_str and d_str not in ('nan', 'None', 'NaT'):
                try:
                    data_entrega = datetime.datetime.strptime(d_str[:10], '%Y-%m-%d').date()
                    if hoje <= data_entrega <= limite:
                        dias_diff = (data_entrega - hoje).days
                        tempo_txt = "Hoje!" if dias_diff == 0 else ("Amanhã!" if dias_diff == 1 else f"Daqui a {dias_diff} dias")
                        alertas_urgentes.append({
                            'data': data_entrega.strftime('%d/%m/%Y'),
                            'tempo': tempo_txt,
                            'cliente': str(r.get('Cliente') or 'Cliente'),
                            'nome': str(r.get('Nome') or 'Encomenda'),
                            'tipo': 'Encomenda Confirmada',
                        })
                except Exception:
                    pass

    html_alertas = ""
    if alertas_urgentes:
        itens_alerta_html = ""
        for alt in alertas_urgentes:
            itens_alerta_html += (
                '<div style="background: #fff; border-left: 4px solid #D99B6A; padding: 12px 16px; border-radius: 8px; margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center; box-shadow: 0 2px 4px rgba(74,59,50,0.02); flex-wrap: wrap; gap: 8px;">'
                '<div>'
                f'<span style="background: #F5EBE0; color: #4A3B32; padding: 3px 8px; border-radius: 6px; font-size: 11px; font-weight: bold; margin-right: 8px;">{alt["tempo"]}</span>'
                f'<strong>{alt["nome"]}</strong> para <em>{alt["cliente"]}</em>'
                '</div>'
                '<div style="font-size: 13px; color: #8C7A6B; font-weight: 600;">'
                f'📅 {alt["data"]} ({alt["tipo"]})'
                '</div>'
                '</div>'
            )

        html_alertas = (
            '<div style="background: #FFFDF9; border: 1.5px solid #EEDCCE; border-radius: 16px; padding: 22px; margin-bottom: 20px; box-shadow: 0 4px 12px rgba(74,59,50,0.03);">'
            '<h3 style="margin: 0 0 12px 0; color: #4A3B32; font-size: 17px; display: flex; align-items: center; gap: 8px;">'
            '🔔 Alertas de Encomendas Próximas (Próximos 3 dias)'
            '</h3>'
            f'{itens_alerta_html}'
            '</div>'
        )

    stock_critico = 0
    try:
        with engine.connect() as conn:
            row = conn.execute(
                text("""
                    SELECT COUNT(*) FROM ingredientes
                    WHERE COALESCE(quantidade, 0) <= 0
                      AND COALESCE(quantidade, 0) <= COALESCE(stock_minimo, 0)
                """)
            ).scalar()
            if row:
                stock_critico = int(row)
    except Exception:
        pass

    bg_stock = '#ffebee' if stock_critico > 0 else '#e8f5e9'
    borda_stock = '#ffcdd2' if stock_critico > 0 else '#c8e6c9'
    icone_stock = '⚠️' if stock_critico > 0 else '✅'
    titulo_stock = 'Atenção ao Stock!' if stock_critico > 0 else 'Stock Atualizado!'
    cor_txt_stock = '#c62828' if stock_critico > 0 else '#2e7d32'
    desc_stock = f'Tens {stock_critico} ingrediente(s) esgotado(s) ou com stock crítico.' if stock_critico > 0 else 'Todos os teus ingredientes têm stock suficiente.'
    btn_compras_html = '<a href="/compras" style="background: #c62828; color: #fff; text-decoration: none; padding: 8px 14px; border-radius: 8px; font-size: 12px; font-weight: bold;">Ver Lista de Compras</a>' if stock_critico > 0 else ''

    alerta_stock_html = (
        f'<div style="background: {bg_stock}; border: 1px solid {borda_stock}; border-radius: 12px; padding: 16px 20px; display: flex; justify-content: space-between; align-items: center; margin-bottom: 25px; flex-wrap: wrap; gap: 12px;">'
        '<div style="display: flex; align-items: center; gap: 12px;">'
        f'<span style="font-size: 22px;">{icone_stock}</span>'
        '<div>'
        f'<strong style="color: {cor_txt_stock}; font-size: 14px;">{titulo_stock}</strong>'
        f'<div style="font-size: 13px; color: #555;">{desc_stock}</div>'
        '</div>'
        '</div>'
        f'{btn_compras_html}'
        '</div>'
    )

    return render_template_string("""
    <!DOCTYPE html>
    <html lang="pt">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>CáDoces - Painel Principal</title>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
        <style>
            :root {
                --cor-principal: #4A3B32;
                --cor-caramelo: #D99B6A;
                --cor-bege-claro: #F5EBE0;
                --borda-bege: #EEDCCE;
                --cor-fundo: #FAF8F5;
                --cor-card: #FFFFFF;
            }

            body {
                font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                background-color: var(--cor-fundo);
                margin: 0;
                padding: 30px;
                color: var(--cor-principal);
                box-sizing: border-box;
            }
            .container {
                max-width: 1100px;
                margin: auto;
            }
            .header-bar {
                display: flex;
                justify-content: space-between;
                align-items: center;
                margin-bottom: 25px;
                background: var(--cor-card);
                border: 1px solid var(--borda-bege);
                padding: 20px 30px;
                border-radius: 16px;
                box-shadow: 0 4px 12px rgba(74,59,50,0.04);
                flex-wrap: wrap;
                gap: 15px;
            }
            .brand-area {
                display: flex;
                align-items: center;
                gap: 22px;
            }
            .brand-logo {
                width: 105px;
                height: 105px;
                border-radius: 50%;
                object-fit: cover;
                border: 3px solid var(--cor-caramelo);
                box-shadow: 0 4px 12px rgba(217,155,106,0.25);
                background-color: #FFFFFF;
            }
            .user-welcome {
                font-size: 15px;
                color: #8C7A6B;
            }
            .user-welcome strong {
                color: var(--cor-principal);
                font-size: 16px;
            }
            .top-links {
                display: flex;
                gap: 12px;
                align-items: center;
                flex-wrap: wrap;
            }
            .top-links a {
                text-decoration: none;
                font-weight: 600;
                font-size: 14px;
                padding: 10px 16px;
                border-radius: 10px;
                transition: all 0.2s;
            }
            .btn-alunos {
                background: var(--cor-bege-claro);
                color: var(--cor-principal);
                border: 1px solid var(--borda-bege);
            }
            .btn-alunos:hover {
                background: var(--borda-bege);
            }
            .btn-logout {
                color: #C0392B;
                background: #FDF3F2;
                border: 1px solid #FADBD8;
            }
            .btn-logout:hover {
                background: #FADBD8;
            }
            h1 {
                color: #2C1E1A;
                text-align: center;
                margin-bottom: 25px;
                font-size: 26px;
                font-weight: 700;
                letter-spacing: -0.5px;
            }
            h1 span {
                color: var(--cor-caramelo);
            }
            .grid {
                display: grid;
                grid-template-columns: repeat(3, 1fr);
                gap: 22px;
            }
            .card {
                background: var(--cor-card);
                border: 1px solid var(--borda-bege);
                border-radius: 16px;
                padding: 28px;
                text-decoration: none;
                color: var(--cor-principal);
                box-shadow: 0 2px 6px rgba(74,59,50,0.02);
                transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
                display: flex;
                flex-direction: column;
                justify-content: space-between;
                min-height: 140px;
                text-align: left;
                box-sizing: border-box;
            }
            .card:hover {
                transform: translateY(-4px);
                box-shadow: 0 8px 20px rgba(74,59,50,0.07);
                border-color: var(--cor-caramelo);
            }
            .card-top {
                display: flex;
                justify-content: space-between;
                align-items: flex-start;
                margin-bottom: 14px;
            }
            .card-icon {
                font-size: 26px;
                color: var(--cor-caramelo);
            }
            .card h3 {
                margin: 0 0 6px 0;
                color: #2C1E1A;
                font-size: 18px;
                font-weight: 700;
                letter-spacing: -0.3px;
            }
            .card p {
                margin: 0;
                color: #8C7A6B;
                font-size: 13.5px;
                font-weight: 400;
            }

            @media screen and (max-width: 768px) {
                body { padding: 15px; }
                .grid { grid-template-columns: 1fr; gap: 15px; }
                .header-bar { flex-direction: column; align-items: stretch; text-align: center; }
                .brand-area { flex-direction: column; gap: 12px; align-items: center; }
                .top-links { justify-content: center; width: 100%; }
                .top-links a { flex: 1; text-align: center; justify-content: center; }
            }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header-bar">
                <div class="brand-area">
                    <img src="{{ url_for('static', filename='logo.jpg') }}" alt="CáDoces Logo" class="brand-logo" onerror="this.style.display='none'; document.getElementById('erro-logo').style.display='inline';">
                    <span id="erro-logo" style="display:none; color: red; font-size: 12px; font-weight: bold;">⚠️ Logo não encontrado</span>
                    <div class="user-welcome">
                        Sessão de: <strong>{{ user_name }}</strong>
                    </div>
                </div>
                <div class="top-links">
                    {% if user_type == 'admin' %}
                        <a href="/admin/alunos" class="btn-alunos"><i class="fa-solid fa-users-rectangle"></i> Gerir Alunos</a>
                    {% endif %}
                    <a href="/alterar_password" class="btn-alunos"><i class="fa-solid fa-key"></i> Alterar Palavra-passe</a>
                    <a href="/logout" class="btn-logout"><i class="fa-solid fa-arrow-right-from-bracket"></i> Terminar Sessão</a>
                </div>
            </div>

            <h1>CáDoces - <span>Gestão de Cake Design</span></h1>

            {{ alerta_stock_html | safe }}
            {{ html_alertas | safe }}

            <div class="grid">
                <a href="/ingredientes" class="card">
                    <div class="card-top">
                        <div>
                            <h3>Lista Geral</h3>
                            <p>Gerir ingredientes e materiais</p>
                        </div>
                        <div class="card-icon"><i class="fa-solid fa-boxes-stacked"></i></div>
                    </div>
                </a>
                <a href="/receitas" class="card">
                    <div class="card-top">
                        <div>
                            <h3>Receitas</h3>
                            <p>Criar e gerir receitas</p>
                        </div>
                        <div class="card-icon"><i class="fa-solid fa-utensils"></i></div>
                    </div>
                </a>
                <a href="/despesas" class="card">
                    <div class="card-top">
                        <div>
                            <h3>Despesas</h3>
                            <p>Despesas operacionais</p>
                        </div>
                        <div class="card-icon"><i class="fa-solid fa-receipt"></i></div>
                    </div>
                </a>
                <a href="/encomendas" class="card">
                    <div class="card-top">
                        <div>
                            <h3>Orçamentos / Encomendas</h3>
                            <p>Orçamentos e encomendas</p>
                        </div>
                        <div class="card-icon"><i class="fa-solid fa-file-invoice-dollar"></i></div>
                    </div>
                </a>
                <a href="/clientes" class="card">
                    <div class="card-top">
                        <div>
                            <h3>Clientes</h3>
                            <p>Gestão de clientes</p>
                        </div>
                        <div class="card-icon"><i class="fa-solid fa-address-book"></i></div>
                    </div>
                </a>
                <a href="/compras" class="card">
                    <div class="card-top">
                        <div>
                            <h3>Lista de Compras</h3>
                            <p>Gerir lista de compras</p>
                        </div>
                        <div class="card-icon"><i class="fa-solid fa-cart-shopping"></i></div>
                    </div>
                </a>
                <a href="/maodeobra" class="card">
                    <div class="card-top">
                        <div>
                            <h3>Mão de Obra</h3>
                            <p>Tarefas e custos de trabalho</p>
                        </div>
                        <div class="card-icon"><i class="fa-solid fa-clock-rotate-left"></i></div>
                    </div>
                </a>
                <a href="/financeira" class="card">
                    <div class="card-top">
                        <div>
                            <h3>Análise Financeira</h3>
                            <p>Análise de custos e lucros</p>
                        </div>
                        <div class="card-icon"><i class="fa-solid fa-chart-pie"></i></div>
                    </div>
                </a>
                <a href="/portfolio" class="card">
                    <div class="card-top">
                        <div>
                            <h3>Portefólio</h3>
                            <p>Galeria de trabalhos e bolos</p>
                        </div>
                        <div class="card-icon"><i class="fa-solid fa-images"></i></div>
                    </div>
                </a>
                <a href="/suporte" class="card">
                    <div class="card-top">
                        <div>
                            <h3>Suporte</h3>
                            <p>Reportar um problema</p>
                        </div>
                        <div class="card-icon"><i class="fa-solid fa-headset"></i></div>
                    </div>
                </a>
            </div>
        </div>
    </body>
    </html>
    """, user_name=user_name, user_type=user_type, html_alertas=html_alertas, alerta_stock_html=alerta_stock_html)


if __name__ == "__main__":
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)