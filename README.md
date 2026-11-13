# Benfica — probabilidade de título 2026/27

Base de dados de **todos os jogos da 1ª Liga desde 2000/01** (7 526 jogos, 27 épocas), com a classificação
jornada a jornada, estatísticas históricas da corrida ao título e um simulador Monte Carlo da época em curso.

## Resposta curta (após a jornada 11, 11/11/2026)

| | Porto | Benfica | Sporting |
|---|---|---|---|
| Pontos | 33 (11V) | 28 (9V 1E 1D) | 24 |
| **Simulação Monte Carlo (50 000 épocas)** | 63% | **27%** | 11% |
| Pontos finais esperados | 82,5 | 78,1 | 73,5 |

**O Benfica tem uma probabilidade real de cerca de 1 em 4 (20–27%).**

- **A história é mais pessimista (11–18%)**: desde 2000/01, nenhum dos 6 segundos classificados a 4–6 pontos
  do líder na J11 foi campeão. Entre os 3 grandes a 5–6 pontos do líder na J11, foram campeões 2 em 11 (18%). A
  regressão logística sobre todas as jornadas dá 11%.
- **O modelo é mais otimista (27%)** porque, no jogo jogado, o Benfica está ao nível do Porto: marcou mais golos
  (30 contra 27) e a força de ataque estimada é superior. Além disso, ainda recebe o Porto na Luz e vai a Alvalade.
- **Contra o Benfica:**
  - O Porto tem 100% de vitórias. O único precedente desde 2000 (Sporting 2024/25) acabou campeão.
  - Perdeu 1‑3 no Dragão. Em caso de empate pontual, para ficar à frente no confronto direto tem de ganhar
    na Luz por 3 ou mais golos (com uma vitória por 2, decide o critério seguinte).
  - Nenhum líder da J11 com 4 ou mais pontos de vantagem perdeu o título (6 em 6).
- **A favor do Benfica:**
  - Na J11 o líder só foi campeão 54% das vezes.
  - Já houve remontadas de 7 pontos (Benfica 2015/16 na J13, Benfica 2018/19 na J15, Porto 2019/20 na J17).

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
