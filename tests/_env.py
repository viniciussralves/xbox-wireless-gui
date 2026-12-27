"""Ambiente determinístico para os testes (importado por cada módulo)."""
import atexit
import os
import shutil
import tempfile

os.environ["LANGUAGE"] = "pt_BR"
os.environ["LC_ALL"] = "C.UTF-8"
os.environ["GSETTINGS_BACKEND"] = "memory"

# Perfis, histórico e logs vão para uma pasta descartável: os testes não podem
# ler nem alterar os arquivos de quem os roda.
_HOME = tempfile.mkdtemp(prefix="xwg-testes-")
atexit.register(shutil.rmtree, _HOME, ignore_errors=True)
for _var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME",
             "XDG_CACHE_HOME"):
    os.environ[_var] = os.path.join(_HOME, _var.split("_")[1].lower())
