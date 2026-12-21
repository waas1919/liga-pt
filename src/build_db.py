"""Constrói a base de dados SQLite (data/liga.db) e exports CSV a partir dos
ficheiros brutos do football-data.co.uk (data/raw/P1_XXYY.csv).

Tabelas:
  matches        - todos os jogos da 1ª Liga desde 2000/01
  standings      - classificação de cada equipa após cada jornada (n-ésimo jogo da equipa)
  final_table    - classificação final de cada época (com penalizações de pontos)
  big3_matches   - vista: só jogos que envolvem Benfica, Sporting ou Porto, na perspetiva do grande

Uso: python3 src/build_db.py
"""
import csv
import glob
import os
import sqlite3
from collections import defaultdict
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
MANUAL = os.path.join(ROOT, "data", "manual")
DB = os.path.join(ROOT, "data", "liga.db")

# Nomes usados no football-data -> nomes em português
RENAME = {
    "Sp Lisbon": "Sporting", "Sp Braga": "Braga", "Guimaraes": "Vitória SC",
    "Setubal": "Vitória FC", "Pacos Ferreira": "Paços de Ferreira",
    "Maritimo": "Marítimo", "Famalicao": "Famalicão", "Leixoes": "Leixões",
    "Est Amadora": "Estrela da Amadora", "Leiria": "União de Leiria",
    "Academica": "Académica", "Academico Viseu": "Académico de Viseu",
    "Olhanense": "Olhanense", "Beira Mar": "Beira-Mar", "Uniao Madeira": "União da Madeira",
}
BIG3 = ("Benfica", "Porto", "Sporting")

# Penalizações de pontos relevantes na classificação final (época, equipa, pontos)
DEDUCTIONS = {
    ("2007/08", "Porto"): -6,       # Apito Dourado
    ("2007/08", "União de Leiria"): -3,
}


def season_label(code):
    a, b = int(code[:2]), int(code[2:])
    return f"{2000 + a}/{b:02d}"


def load_matches():
    rows, seen = [], set()
    # data/manual/P1_XXYY.csv: resultados acrescentados à mão (ex.: jornada que o football-data
    # ainda não publicou). Só contam se o jogo não existir já nos dados oficiais.
    paths = sorted(glob.glob(os.path.join(RAW, "P1_*.csv"))) + sorted(glob.glob(os.path.join(MANUAL, "P1_*.csv")))
    for path in paths:
        season = season_label(os.path.basename(path)[3:7])
        manual = os.path.dirname(path) == MANUAL
        with open(path, encoding="utf-8" if manual else "latin-1") as fh:
            for r in csv.DictReader(fh):
                if not r.get("HomeTeam") or r.get("FTHG", "") == "":
                    continue
                key = (season, r["HomeTeam"].strip(), r["AwayTeam"].strip())
                if key in seen:
                    continue
                seen.add(key)
                d = r["Date"]
                fmt = "%d/%m/%Y" if len(d.split("/")[-1]) == 4 else "%d/%m/%y"
                home = RENAME.get(r["HomeTeam"].strip(), r["HomeTeam"].strip())
                away = RENAME.get(r["AwayTeam"].strip(), r["AwayTeam"].strip())
                rows.append({
                    "season": season,
                    "date": datetime.strptime(d, fmt).strftime("%Y-%m-%d"),
                    "time": r.get("Time", ""),
                    "home": home, "away": away,
                    "hg": int(r["FTHG"]), "ag": int(r["FTAG"]),
                    "ht_hg": int(r["HTHG"]) if r.get("HTHG") not in (None, "") else None,
                    "ht_ag": int(r["HTAG"]) if r.get("HTAG") not in (None, "") else None,
                    "odds_h": float(r["B365H"]) if r.get("B365H") else None,
                    "odds_d": float(r["B365D"]) if r.get("B365D") else None,
                    "odds_a": float(r["B365A"]) if r.get("B365A") else None,
                })
    rows.sort(key=lambda x: (x["season"], x["date"], x["time"] or "", x["home"]))
    return rows


def compute_standings(matches):
    """Para cada época: classificação de todas as equipas após cada jornada n,
    onde a jornada n = n-ésimo jogo de cada equipa (robusto a jogos adiados)."""
    by_season = defaultdict(list)
    for m in matches:
        by_season[m["season"]].append(m)

    standings, finals = [], []
    for season, ms in by_season.items():
        # sequência de resultados por equipa
        seq = defaultdict(list)  # team -> [(pts, gf, ga, res)]
        for m in ms:
            h, a, hg, ag = m["home"], m["away"], m["hg"], m["ag"]
            rh, ra = ("W", "L") if hg > ag else (("L", "W") if hg < ag else ("D", "D"))
            pts = {"W": 3, "D": 1, "L": 0}
            seq[h].append((pts[rh], hg, ag, rh))
            seq[a].append((pts[ra], ag, hg, ra))
        teams = sorted(seq)
        n_teams = len(teams)
        total_rounds = 2 * (n_teams - 1)
        max_played = max(len(v) for v in seq.values())
        complete = all(len(v) == total_rounds for v in seq.values())

        for n in range(1, max_played + 1):
            table = []
            for t in teams:
                s = seq[t][:n]
                w = sum(1 for x in s if x[3] == "W")
                d = sum(1 for x in s if x[3] == "D")
                l = sum(1 for x in s if x[3] == "L")
                gf = sum(x[1] for x in s); ga = sum(x[2] for x in s)
                pts = sum(x[0] for x in s)
                if n == total_rounds:
                    pts += DEDUCTIONS.get((season, t), 0)
                table.append(dict(season=season, round=n, team=t, played=len(s), w=w, d=d,
                                  l=l, gf=gf, ga=ga, pts=pts))
            table.sort(key=lambda x: (-x["pts"], -(x["gf"] - x["ga"]), -x["gf"], x["team"]))
            leader = table[0]["pts"]; second = table[1]["pts"]
            for pos, row in enumerate(table, 1):
                row["pos"] = pos
                row["gap_to_leader"] = row["pts"] - leader
                row["gap_to_next"] = row["pts"] - (second if pos == 1 else leader)
                row["n_teams"] = n_teams
                row["total_rounds"] = total_rounds
                standings.append(row)
            if n == total_rounds and complete:
                for row in table:
                    finals.append(dict(season=season, team=row["team"], pos=row["pos"],
                                       pts=row["pts"], w=row["w"], d=row["d"], l=row["l"],
                                       gf=row["gf"], ga=row["ga"],
                                       deduction=DEDUCTIONS.get((season, row["team"]), 0)))
    return standings, finals


def main():
    matches = load_matches()
    standings, finals = compute_standings(matches)
    if os.path.exists(DB):
        os.remove(DB)
    con = sqlite3.connect(DB)
    c = con.cursor()
    c.execute("""CREATE TABLE matches (id INTEGER PRIMARY KEY, season TEXT, date TEXT, time TEXT,
                 home TEXT, away TEXT, hg INT, ag INT, ht_hg INT, ht_ag INT,
                 odds_h REAL, odds_d REAL, odds_a REAL)""")
    c.executemany("""INSERT INTO matches (season,date,time,home,away,hg,ag,ht_hg,ht_ag,odds_h,odds_d,odds_a)
                     VALUES (:season,:date,:time,:home,:away,:hg,:ag,:ht_hg,:ht_ag,:odds_h,:odds_d,:odds_a)""",
                  matches)
    c.execute("""CREATE TABLE standings (season TEXT, round INT, team TEXT, pos INT, played INT,
                 w INT, d INT, l INT, gf INT, ga INT, pts INT, gap_to_leader INT, gap_to_next INT,
                 n_teams INT, total_rounds INT)""")
    c.executemany("""INSERT INTO standings VALUES (:season,:round,:team,:pos,:played,:w,:d,:l,:gf,:ga,
                     :pts,:gap_to_leader,:gap_to_next,:n_teams,:total_rounds)""", standings)
    c.execute("""CREATE TABLE final_table (season TEXT, team TEXT, pos INT, pts INT, w INT, d INT,
                 l INT, gf INT, ga INT, deduction INT)""")
    c.executemany("""INSERT INTO final_table VALUES (:season,:team,:pos,:pts,:w,:d,:l,:gf,:ga,:deduction)""",
                  finals)
    c.execute("CREATE INDEX ix_st ON standings(season, round, team)")
    c.execute(f"""CREATE VIEW big3_matches AS
        SELECT m.season, m.date, team, opponent, venue, gf, ga,
               CASE WHEN gf>ga THEN 'V' WHEN gf=ga THEN 'E' ELSE 'D' END AS result,
               (SELECT COUNT(*) FROM matches m2 WHERE m2.season=m.season AND m2.date<=m.date
                  AND (m2.home=team OR m2.away=team) AND m2.id<=m.id) AS team_round
        FROM (SELECT id, season, date, home AS team, away AS opponent, 'Casa' AS venue, hg AS gf, ag AS ga FROM matches
              UNION ALL
              SELECT id, season, date, away, home, 'Fora', ag, hg FROM matches) m
        WHERE team IN {BIG3}""")
    con.commit()

    # Exports CSV (legíveis em Excel/LibreOffice)
    out = os.path.join(ROOT, "data", "csv")
    os.makedirs(out, exist_ok=True)
    for name, q in [
        ("todos_os_jogos.csv", "SELECT season,date,home,away,hg,ag FROM matches ORDER BY season,date"),
        ("jogos_3_grandes.csv", "SELECT * FROM big3_matches ORDER BY season, date, team"),
        ("classificacao_por_jornada.csv", "SELECT * FROM standings ORDER BY season, round, pos"),
        ("classificacao_final.csv", "SELECT * FROM final_table ORDER BY season, pos"),
    ]:
        cur = con.execute(q)
        with open(os.path.join(out, name), "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow([d[0] for d in cur.description])
            w.writerows(cur.fetchall())

    seasons = con.execute("SELECT COUNT(DISTINCT season), COUNT(*) FROM matches").fetchone()
    print(f"{seasons[1]} jogos, {seasons[0]} épocas -> {DB}")
    for s, t, p in con.execute("SELECT season, team, pts FROM final_table WHERE pos=1 ORDER BY season"):
        print(f"  {s}: {t} ({p} pts)")
    con.close()


if __name__ == "__main__":
    main()
