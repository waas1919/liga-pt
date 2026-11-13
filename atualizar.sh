#!/usr/bin/env bash
# Atualiza a época em curso (football-data.co.uk) e recalcula tudo.
set -euo pipefail
cd "$(dirname "$0")"
y=$(date +%y); m=$(date +%-m)
if (( m >= 7 )); then a=$y; else a=$(printf %02d $((10#$y-1))); fi
b=$(printf %02d $(( (10#$a+1) % 100 )))
curl -sfL -o "data/raw/P1_$a$b.csv" "https://www.football-data.co.uk/mmz4281/$a$b/P1.csv"
sed -i '1s/^\xEF\xBB\xBF//' "data/raw/P1_$a$b.csv"
python3 src/build_db.py
python3 src/stats.py > /dev/null && echo "Estatísticas -> reports/estatisticas.md"
python3 src/simulate.py --season "20$a/$b" --sims 20000
python3 src/build_site.py
