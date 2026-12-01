import os
import pandas as pd
from flask import session, has_request_context
from sqlalchemy import create_engine, text
from werkzeug.security import generate_password_hash

# Lê a URL do Supabase configurada nas variáveis de ambiente do Render
DATABASE_URL = os.getenv('DATABASE_URL')

if DATABASE_URL and DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg2://", 1)
elif DATABASE_URL and DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

# Garante que o sslmode=require está presente para conexões seguras
if DATABASE_URL and "sslmode=" not in DATABASE_URL:
    separator = "&" if "?" in DATABASE_URL else "?"
    DATABASE_URL = f"{DATABASE_URL}{separator}sslmode=require"

if DATABASE_URL:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
else:
    os.makedirs('database_alunos', exist_ok=True)
    engine = create_engine('sqlite:///database_alunos/local_fallback.db')

EXCEL_FILES = [
    'clientes', 'compras', 'custos_fixos', 'despesas',
    'encomendas', 'financeira_dados', 'ingredientes',
    'lista_compras', 'lista_geral', 'mao_de_obra',
    'maodeobra', 'materiais', 'orcamentos', 'receitas', 'portfolio'
]

def get_safe_user_email():
    if has_request_context():
        user_email = session.get('user_email', 'visitante')
    else:
        user_email = 'visitante'
    return "".join(c if c.isalnum() else "_" for c in str(user_email).lower())

def get_table_name(filename):
    base_name = (
        str(filename)
        .replace('.xlsx', '')
        .replace('-', '_')
        .replace('ç', 'c')
        .replace('ã', 'a')
        .replace('õ', 'o')
        .lower()
    )
    user_suffix = get_safe_user_email()
    return f"{base_name}_{user_suffix}"

def ler_tabela(nome_base, colunas=None):
    """Lê uma tabela do Supabase associada ao utilizador atual. Devolve DataFrame vazio com as colunas pedidas se ainda não existir."""
    table_name = get_table_name(nome_base)
    try:
        df = pd.read_sql(text(f'SELECT * FROM "{table_name}"'), con=engine)
        if colunas:
            for c in colunas:
                if c not in df.columns:
                    df[c] = ""
        return df
    except Exception:
        return pd.DataFrame(columns=colunas if colunas else [])

def guardar_tabela(nome_base, df):
    """Guarda um DataFrame inteiro na respetiva tabela do Supabase do utilizador atual."""
    table_name = get_table_name(nome_base)
    try:
        df_to_save = df.copy()
        df_to_save.to_sql(table_name, con=engine, if_exists='replace', index=False)
    except Exception as e:
        print(f"Erro ao guardar tabela {table_name}: {e}")

def get_excel_path(filename):
    """Mantido por retrocompatibilidade: devolve o DataFrame da tabela no Supabase."""
    return ler_tabela(filename)

def inicializar_bd_aluno():
    """Cria as tabelas globais e garante o utilizador administrador sem sobrescrever a password se já existir."""
    try:
        with engine.begin() as conn:
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS utilizadores (
                    id SERIAL PRIMARY KEY,
                    nome VARCHAR(150) NOT NULL,
                    email VARCHAR(150) UNIQUE NOT NULL,
                    password VARCHAR(255) NOT NULL,
                    tipo VARCHAR(50) NOT NULL,
                    telemovel VARCHAR(50)
                );
            """))

            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS pedidos_recuperacao (
                    id SERIAL PRIMARY KEY,
                    email VARCHAR(150) NOT NULL,
                    pass_temporaria VARCHAR(50) NOT NULL,
                    data_pedido TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    estado VARCHAR(50) DEFAULT 'Pendente'
                );
            """))

            senha_hash = generate_password_hash("1234")

            # DO NOTHING no conflito para NÃO apagar a palavra-passe personalizada da Cátia a cada reinício!
            conn.execute(text("""
                INSERT INTO utilizadores (nome, email, password, tipo, telemovel)
                VALUES (:nome, :email, :password, :tipo, :telemovel)
                ON CONFLICT (email) DO NOTHING;
            """), {
                "nome": "Cátia Cardoso",
                "email": "cadoces023@gmail.com",
                "password": senha_hash,
                "tipo": "admin",
                "telemovel": "351910313162"
            })
            print("Base de dados inicializada e administrador configurado com sucesso!")
    except Exception as e:
        print(f"Erro ao inicializar base de dados: {e}")