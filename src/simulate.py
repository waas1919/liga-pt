"""Simulação Monte Carlo do resto da época.

1. Modelo de Poisson (ataque/defesa por equipa + fator casa), ajustado aos jogos
   anteriores com peso que decai no tempo (meia-vida configurável) e regularização L2.
2. Os jogos que faltam = todos os pares casa/fora da época que ainda não se jogaram.
3. Em cada simulação as forças das equipas recebem ruído (incerteza do modelo), depois
   cada jogo é simulado com golos de Poisson.
4. Backtest: o mesmo método aplicado à jornada N de todas as épocas passadas, para
   verificar se as probabilidades são calibradas.

Uso: python3 src/simulate.py [--season 2026/27] [--sims 20000] [--backtest]
"""
import argparse
import json
import math
import os
import random
import sqlite3
from collections import defaultdict
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "data", "liga.db")
BIG3 = ("Benfica", "Porto", "Sporting")


def d2n(s):
    y, m, d = map(int, s.split("-"))
    return date(y, m, d).toordinal()


def fit_poisson(matches, ref_day, half_life=240, l2=2.0, iters=300, lr=0.05):
    """matches: lista (dia, casa, fora, gc, gf). Devolve (mu, home, att, dfn)."""
    xi = math.log(2) / half_life
    data = [(math.exp(-xi * (ref_day - d)), h, a, hg, ag) for d, h, a, hg, ag in matches if d <= ref_day]
    teams = sorted({t for _, h, a, _, _ in data for t in (h, a)})
    att = {t: 0.0 for t in teams}
    dfn = {t: 0.0 for t in teams}
    W = sum(w for w, *_ in data)
    mu = math.log(sum(w * (hg + ag) for w, _, _, hg, ag in data) / (2 * W))
    home = 0.25
    for _ in range(iters):
        g_att = defaultdict(float); g_dfn = defaultdict(float); g_mu = 0.0; g_home = 0.0
        for w, h, a, hg, ag in data:
            lh = math.exp(mu + home + att[h] - dfn[a])
            la = math.exp(mu + att[a] - dfn[h])
            eh, ea = w * (hg - lh), w * (ag - la)
            g_att[h] += eh; g_dfn[a] -= eh
            g_att[a] += ea; g_dfn[h] -= ea
            g_mu += eh + ea; g_home += eh
        mu += lr * g_mu / W
        home += lr * g_home / W * 2
        for t in teams:
            att[t] += lr * (g_att[t] - l2 * att[t]) / (W / len(teams))
            dfn[t] += lr * (g_dfn[t] - l2 * dfn[t]) / (W / len(teams))
        m = sum(att.values()) / len(teams)
        for t in teams:
            att[t] -= m
        m = sum(dfn.values()) / len(teams)
        for t in teams:
            dfn[t] -= m
    return mu, home, att, dfn


def poisson(lam, rnd):
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rnd.random()
        if p <= L:
            return k
        k += 1


def rank(teams, pts, gd, gf, res, rnd):
    """Desempate da Liga Portugal: pontos; em igualdade, confronto direto (pontos e
    diferença de golos nos jogos entre as equipas empatadas); depois diferença de golos
    geral e golos marcados."""
    groups = defaultdict(list)
    for t in teams:
        groups[pts[t]].append(t)
    order = []
    for p in sorted(groups, reverse=True):
        g = groups[p]
        if len(g) > 1:
            hp = defaultdict(int); hd = defaultdict(int)
            for x in g:
                for y in g:
                    if x != y and (x, y) in res:
                        a, b = res[(x, y)]
                        hd[x] += a - b; hd[y] += b - a
                        if a > b: hp[x] += 3
                        elif a < b: hp[y] += 3
                        else: hp[x] += 1; hp[y] += 1
            g.sort(key=lambda t: (-hp[t], -hd[t], -gd[t], -gf[t], rnd.random()))
        order.extend(g)
    return order


def simulate(con, season, upto_round=None, sims=20000, noise=0.12, seed=1, half_life=240):
    """Simula a época `season` a partir do estado atual (ou de `upto_round` jogos por equipa,
    para backtest). Devolve (probabilidades de título, tabela atual, info)."""
    rnd = random.Random(seed)
    rows = con.execute("SELECT date, home, away, hg, ag, season FROM matches ORDER BY date, id").fetchall()
    season_rows = [r for r in rows if r[5] == season]
    teams = sorted({r[1] for r in season_rows} | {r[2] for r in season_rows})

    # estado: jogos já disputados (até upto_round jogos por equipa, se backtest)
    played, count = [], defaultdict(int)
    if upto_round is None:
        played = season_rows
    else:
        # jornada n: incluir jogos por ordem cronológica enquanto ambas as equipas têm < n jogos
        for r in season_rows:
            if count[r[1]] < upto_round and count[r[2]] < upto_round:
                played.append(r); count[r[1]] += 1; count[r[2]] += 1
            # (jogos de uma equipa já em n jogos ficam para simular)
    done = {(r[1], r[2]) for r in played}
    remaining = [(h, a) for h in teams for a in teams if h != a and (h, a) not in done]
    ref_day = max(d2n(r[0]) for r in played)

    past = [(d2n(r[0]), r[1], r[2], r[3], r[4]) for r in rows
            if ref_day - 3 * 365 <= d2n(r[0]) <= ref_day and (r[5] != season or r in played)]
    mu, home, att, dfn = fit_poisson(past, ref_day, half_life=half_life)
    # equipas sem histórico suficiente (promovidas) ficam com média do fundo da tabela
    for t in teams:
        att.setdefault(t, -0.2); dfn.setdefault(t, -0.2)

    pts0 = defaultdict(int); gd0 = defaultdict(int); gf0 = defaultdict(int)
    for _, h, a, hg, ag, _ in played:
        gd0[h] += hg - ag; gd0[a] += ag - hg; gf0[h] += hg; gf0[a] += ag
        if hg > ag: pts0[h] += 3
        elif hg < ag: pts0[a] += 3
        else: pts0[h] += 1; pts0[a] += 1

    res0 = {(r[1], r[2]): (r[3], r[4]) for r in played}
    titles = defaultdict(int); pos_counts = defaultdict(lambda: defaultdict(int))
    final_pts = defaultdict(float)
    for _ in range(sims):
        a_ = {t: att[t] + rnd.gauss(0, noise) for t in teams}
        d_ = {t: dfn[t] + rnd.gauss(0, noise) for t in teams}
        pts = dict(pts0); gd = dict(gd0); gf = dict(gf0)
        for t in teams:
            pts.setdefault(t, 0); gd.setdefault(t, 0); gf.setdefault(t, 0)
        res = dict(res0)
        for h, a in remaining:
            hg = poisson(math.exp(mu + home + a_[h] - d_[a]), rnd)
            ag = poisson(math.exp(mu + a_[a] - d_[h]), rnd)
            res[(h, a)] = (hg, ag)
            gd[h] += hg - ag; gd[a] += ag - hg; gf[h] += hg; gf[a] += ag
            if hg > ag: pts[h] += 3
            elif hg < ag: pts[a] += 3
            else: pts[h] += 1; pts[a] += 1
        order = rank(teams, pts, gd, gf, res, rnd)
        titles[order[0]] += 1
        for i, t in enumerate(order):
            pos_counts[t][i + 1] += 1
            final_pts[t] += pts[t]
    probs = {t: titles[t] / sims for t in teams}
    info = dict(remaining=remaining, mu=mu, home=home, att=att, dfn=dfn, pts0=dict(pts0),
                exp_pts={t: final_pts[t] / sims for t in teams}, pos_counts=pos_counts, ref_day=ref_day)
    return probs, info


def backtest(con, rnd_n=11, sims=3000):
    champs = dict(con.execute("SELECT season, team FROM final_table WHERE pos=1").fetchall())
    seasons = sorted(champs)[2:]  # precisa de ~2 épocas de histórico
    res, brier, ll = [], 0.0, 0.0
    for s in seasons:
        probs, _ = simulate(con, s, upto_round=rnd_n, sims=sims)
        top = sorted(probs.items(), key=lambda x: -x[1])[:3]
        p_champ = probs.get(champs[s], 0)
        brier += sum((probs.get(t, 0) - (1 if t == champs[s] else 0)) ** 2 for t in BIG3)
        ll += -math.log(max(p_champ, 1e-3))
        res.append((s, champs[s], p_champ, top))
    return res, brier / len(seasons), ll / len(seasons)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", default="2026/27")
    ap.add_argument("--sims", type=int, default=20000)
    ap.add_argument("--backtest", action="store_true")
    ap.add_argument("--round", type=int, default=11)
    ap.add_argument("--evol-sims", type=int, default=10000)
    args = ap.parse_args()
    con = sqlite3.connect(DB)

    probs, info = simulate(con, args.season, sims=args.sims)
    print(f"Simulação {args.season}: {len(info['remaining'])} jogos por disputar, {args.sims} simulações")
    print(f"fator casa={math.exp(info['home']):.2f}x  golos médios/equipa={math.exp(info['mu']):.2f}")
    print(f"{'Equipa':22} {'Pts':>4} {'Pts esp.':>8} {'Ataque':>7} {'Defesa':>7} {'Título':>7} {'Top2':>6}")
    for t in sorted(probs, key=lambda t: -info["exp_pts"][t]):
        pc = info["pos_counts"][t]
        top2 = (pc[1] + pc[2]) / args.sims
        print(f"{t:22} {info['pts0'].get(t, 0):4} {info['exp_pts'][t]:8.1f} {info['att'][t]:7.2f} "
              f"{info['dfn'][t]:7.2f} {100 * probs[t]:6.1f}% {100 * top2:5.0f}%")
    rem = [m for m in info["remaining"] if set(m) & {"Benfica", "Porto", "Sporting"} and
           sum(x in BIG3 for x in m) == 2]
    print("Clássicos por disputar:", rem)
    out = {"season": args.season, "sims": args.sims, "remaining": len(info["remaining"]),
           "classicos": rem,
           "teams": {t: {"pts": info["pts0"].get(t, 0), "exp_pts": round(info["exp_pts"][t], 1),
                         "title": probs[t],
                         "top2": (info["pos_counts"][t][1] + info["pos_counts"][t][2]) / args.sims}
                     for t in probs}}

    if args.backtest:
        res, brier, ll = backtest(con, args.round)
        print(f"\nBacktest à jornada {args.round} (o modelo só vê dados até essa jornada):")
        for s, c, p, top in res:
            print(f"  {s}: campeão {c:10} P(modelo)={100 * p:5.1f}%   top: " +
                  ", ".join(f"{t} {100 * q:.0f}%" for t, q in top))
        print(f"  Brier médio (3 grandes): {brier:.3f}   log-loss do campeão: {ll:.3f}")
        out["backtest"] = [{"season": s, "champ": c, "p": p, "top": top} for s, c, p, top in res]
    path = os.path.join(ROOT, "reports", "simulacao.json")
    old = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    if "backtest" not in out and "backtest" in old:  # manter o último backtest
        out["backtest"] = old["backtest"]

    # Evolução da probabilidade jornada a jornada (só com os dados até cada jornada).
    # As jornadas já fechadas não mudam, por isso reaproveitam-se as calculadas antes;
    # a jornada atual usa o resultado da simulação principal.
    cur = con.execute("SELECT MIN(mx) FROM (SELECT MAX(round) mx FROM standings WHERE season=? "
                      "AND team IN ('Benfica','Porto','Sporting') GROUP BY team)", (args.season,)).fetchone()[0]
    prev = {e["round"]: e for e in old.get("evolucao", []) if old.get("season") == args.season}
    evol = []
    for n in range(1, cur):
        if n not in prev:
            p_n, _ = simulate(con, args.season, upto_round=n, sims=args.evol_sims)
            prev[n] = {"round": n, "probs": {t: p_n.get(t, 0) for t in BIG3}}
            print(f"  evolução J{n}: " + ", ".join(f"{t} {100 * prev[n]['probs'][t]:.0f}%" for t in BIG3))
        evol.append(prev[n])
    evol.append({"round": cur, "probs": {t: probs.get(t, 0) for t in BIG3}})
    out["round"] = cur
    out["evolucao"] = evol
    json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
