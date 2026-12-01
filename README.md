# Gaivota Reuniões

Aplicação web Flask/Socket.IO para cadastro, agenda de salas, chat, envio de arquivos e relatórios. A versão atual ainda não estabelece chamadas de vídeo entre participantes: para isso será necessário implementar WebRTC e sinalização entre navegadores.

## Executar localmente

Use Python 3.10+ e instale as dependências:

```bash
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Defina segredos próprios antes de iniciar (não compartilhe esses valores):

```bash
# macOS/Linux
export SECRET_KEY="cole-um-segredo-aleatorio-longo-aqui"
export ADMIN_PASSWORD="defina-uma-senha-forte-para-o-admin"
python app.py
```

No Windows PowerShell:

```powershell
$env:SECRET_KEY = "cole-um-segredo-aleatorio-longo-aqui"
$env:ADMIN_PASSWORD = "defina-uma-senha-forte-para-o-admin"
python app.py
```

O servidor local fica em `http://127.0.0.1:5000`. Para gerar uma chave aleatória, use `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Defina `SECRET_KEY` e `ADMIN_PASSWORD` também na configuração de variáveis de ambiente do serviço de hospedagem. Não use `FLASK_DEBUG=true` em produção.

O banco SQLite é criado em `instance/database.db` e não deve ser apagado ao iniciar. Faça backup antes de migrações. O administrador é criado/atualizado a partir de `ADMIN_PASSWORD`; a senha padrão `123` do protótipo é invalidada automaticamente em bancos antigos quando não há senha nova configurada.

## Limites e segurança

Uploads são limitados a 10 MB e extensões permitidas estão listadas em `ALLOWED_EXTENSIONS` no `app.py`. Ajuste essa lista conscientemente. Os arquivos novos ficam em `instance/uploads/`, fora da pasta pública estática. Em produção, use HTTPS e configure cookies seguros no ambiente do servidor.
