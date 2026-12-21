# Benfica — probabilidade de título 2026/27

Base de dados de **todos os jogos da 1ª Liga desde 2000/01** (7 526 jogos, 27 épocas), com a classificação
jornada a jornada, estatísticas históricas da corrida ao título e um simulador Monte Carlo da época em curso.

## Resposta curta

A versão sempre atualizada está no site: https://waas1919.github.io/liga-pt/ (com um gráfico da
probabilidade jornada a jornada). Para atualizar: `./atualizar.sh`, depois commit e push.

Após a 15.ª jornada (21/12/2026): Porto 43 pts, Benfica 40, Sporting 30 (com um jogo a menos). Simulação:
Porto 57%, **Benfica 39%**, Sporting 4%. Os resultados de 19–21/12 entraram à mão em `data/manual/`
(o football-data.co.uk ainda não os tinha); quando os publicar, os oficiais têm prioridade.

Detalhes: [reports/estatisticas.md](reports/estatisticas.md).

## Estrutura

```
data/raw/P1_XXYY.csv     dados brutos (football-data.co.uk), uma época por ficheiro
data/liga.db             base de dados SQLite
data/csv/                exports para Excel/LibreOffice
  todos_os_jogos.csv           todos os jogos
  jogos_3_grandes.csv          jogos de Benfica/Porto/Sporting (perspetiva do grande, com nº da jornada)
  classificacao_por_jornada.csv classificação de todas as equipas após cada jornada
  classificacao_final.csv      classificação final de cada época
reports/estatisticas.md  estatísticas históricas (líder/vantagens/remontadas/recordes)
reports/stats/*.csv      tabelas completas, por jornada (1 a 34)
src/build_db.py          constrói a base de dados
src/stats.py             estatísticas históricas + regressão logística
src/simulate.py          modelo de Poisson + Monte Carlo (+ backtest)
src/build_site.py        gera a página web (docs/index.html, servida pelo GitHub Pages)
atualizar.sh             descarrega a época atual, recalcula tudo e regenera a página
```

## Tabelas SQLite

- `matches`: época, data, casa, fora, golos, intervalo, odds Bet365 1X2
- `standings`: classificação de cada equipa após cada jornada (pontos, V/E/D, golos, diferença para o líder e para o seguinte)
- `final_table`: classificação final, incluindo a penalização ao Porto em 2007/08 (−6, Apito Dourado)
- `big3_matches` (vista): jogos dos 3 grandes, com resultado V/E/D e o número da jornada

Exemplo: `sqlite3 data/liga.db "SELECT * FROM standings WHERE team='Benfica' AND round=11"`

## Metodologia

- **Fonte:** [football-data.co.uk](https://www.football-data.co.uk/portugalm.php). Usei-a em vez do zerozero.pt porque
  disponibiliza CSVs completos e estáveis de todas as épocas (o zerozero não tem exportação e bloqueia scraping).
  Os campeões calculados batem certo com os oficiais em todas as 26 épocas.
- **"Jornada n"** = classificação depois de cada equipa ter feito n jogos, o que evita distorções com jogos adiados.
  Entre 2006/07 e 2013/14 a Liga teve 16 equipas e 30 jornadas, por isso a "J28" dessas épocas está mais perto do fim.
- **Modelo de simulação:** Poisson com ataque e defesa por equipa e fator casa, ajustado aos últimos 3 anos com
  meia-vida de 240 dias. Em cada simulação as forças levam ruído (σ = 0,12) para refletir a incerteza do modelo.
  Simula os 208 jogos em falta e desempata pelo confronto direto, como no regulamento.
- **Backtest:** com dados só até à J11 de cada época passada (2002/03 a 2025/26), o modelo deu ao campeão 57% em
  média. Calibração: quando previu 20–40%, aconteceu 25% das vezes; quando previu 0–20%, aconteceu 4%. Se tem
  algum desvio, é dar demasiado crédito a quem persegue o líder, o que é mais um argumento para descontar um
  pouco os 27%.
- **Limitações:** o modelo não considera lesões, mercado de inverno, mudanças de treinador nem a carga das
  competições europeias.
