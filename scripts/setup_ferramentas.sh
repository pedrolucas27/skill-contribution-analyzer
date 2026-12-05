#!/usr/bin/env bash
# Prepara as ferramentas de analise usadas pela skill.
# Idempotente: pode rodar de novo sem estragar nada.
# Uso:  bash setup_ferramentas.sh   (imprime no fim as variaveis a exportar)
set -u
PREFIX="${PREFIX:-$HOME/.cache/avaliacao-contribuicao}"
mkdir -p "$PREFIX/bin"

echo "== git-fame (metricas de autoria por blame) =="
if ! command -v git-fame >/dev/null 2>&1; then
  pip3 install --break-system-packages --quiet git-fame 2>&1 | tail -1
fi
command -v git-fame >/dev/null 2>&1 && git-fame --version || echo "git-fame indisponivel (a coleta segue sem ele)"

echo "== git-quick-stats (resumo por autor/periodo) =="
if [ ! -x "$PREFIX/bin/git-quick-stats" ]; then
  curl -fsSL -o "$PREFIX/bin/git-quick-stats" \
    https://raw.githubusercontent.com/arzzen/git-quick-stats/master/git-quick-stats \
    && chmod +x "$PREFIX/bin/git-quick-stats" \
    || echo "download do git-quick-stats falhou (a coleta segue sem ele)"
fi

# git-quick-stats chama 'column', que nao existe em imagens enxutas.
# Um stub que repassa a entrada basta: so perdemos o alinhamento visual.
if ! command -v column >/dev/null 2>&1 && [ ! -x "$PREFIX/bin/column" ]; then
  cat > "$PREFIX/bin/column" <<'PYEOF'
#!/usr/bin/env python3
import sys
sys.stdout.write(sys.stdin.read())
PYEOF
  chmod +x "$PREFIX/bin/column"
fi

echo "== openpyxl (geracao da planilha) =="
python3 -c "import openpyxl" 2>/dev/null || pip3 install --break-system-packages --quiet openpyxl 2>&1 | tail -1

echo
echo "Pronto. Exporte antes de rodar a coleta:"
echo "  export PATH=\"$PREFIX/bin:\$PATH\""
echo "  export GQS_PATH=\"$PREFIX/bin/git-quick-stats\""
