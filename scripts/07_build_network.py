"""
07_build_network.py
Network Architecture of Competitors (NetworkX), by SIC4 sector and quarter.

Bipartite graph : institutions <-> firms (edge = institution holds firm).
Projected graph : firms <-> firms. Edge weight = cosine similarity of the two
                  firms' ownership vectors (0 = no shared holders,
                  1 = identical ownership structure).
Also stores directed profit weights kappa_jk = sum_i b_ij b_ik / sum_i b_ij^2
(Backus, Conlon & Sinkinson 2021) and the top shared institution per pair.

Institution systemic weight: each institution's exact contribution to the
sector MHHI Delta (contributions sum to MHHI Delta).
"""
import numpy as np
import pandas as pd
import networkx as nx
from networkx.algorithms import bipartite

PROC = "data/processed"
DENSITY_THRESHOLD = 0.8
PAIR_CHUNK = 1000

EDGES_OUT = f"{PROC}/network_edges.csv"
NODES_OUT = f"{PROC}/network_nodes.csv"
SECTOR_OUT = f"{PROC}/network_sector_summary.csv"
INST_OUT = f"{PROC}/institution_systemic_weight.csv"


def load():
    m = pd.read_csv(f"{PROC}/market_share_clean.csv",
                    dtype={"FIRM_CIK": str, "SIC4": str, "TICKER": str},
                    parse_dates=["QUARTER_END"])
    own = pd.read_csv(f"{PROC}/ownership_beta.csv",
                      dtype={"INST_CIK": str, "FIRM_CIK": str, "SIC4": str},
                      parse_dates=["QUARTER_END"])
    return m, own


def top_shared_institution(B, insts, iu, ju):
    """For each firm pair, the institution with the largest b_ij * b_ik."""
    out = np.empty(len(iu), dtype=object)
    for a in range(0, len(iu), PAIR_CHUNK):
        b = slice(a, a + PAIR_CHUNK)
        prod = B[:, iu[b]] * B[:, ju[b]]
        idx = prod.argmax(axis=0)
        out[b] = np.where(prod.max(axis=0) > 0, insts[idx], None)
    return out


def analyse_group(sic4, q, shares, og):
    firms = shares["FIRM_CIK"].tolist()
    tick = dict(zip(shares["FIRM_CIK"], shares["TICKER"]))
    s = shares["MARKET_SHARE_PCT"].to_numpy()

    piv = (og.pivot_table(index="INST_CIK", columns="FIRM_CIK", values="BETA",
                          aggfunc="sum", fill_value=0.0)
             .reindex(columns=firms, fill_value=0.0))
    insts, B = piv.index.to_numpy(), piv.to_numpy()

    N = B.T @ B
    d = np.diag(N).copy()
    with np.errstate(divide="ignore", invalid="ignore"):
        kappa = np.where(d[:, None] > 0, N / d[:, None], 0.0)
        norm = np.sqrt(np.outer(d, d))
        cos = np.where(norm > 0, N / norm, 0.0)
    held = (B > 0).astype(np.int32)
    shared = held.T @ held

    # --- Edges (one row per firm pair with at least one shared holder) ---
    iu, ju = np.triu_indices(len(firms), k=1)
    keep = shared[iu, ju] > 0
    iu, ju = iu[keep], ju[keep]
    edges = pd.DataFrame({
        "QUARTER_END": q.date(), "SIC4": sic4,
        "SOURCE_FIRM_CIK": [firms[i] for i in iu],
        "TARGET_FIRM_CIK": [firms[j] for j in ju],
        "SOURCE_TICKER": [tick[firms[i]] for i in iu],
        "TARGET_TICKER": [tick[firms[j]] for j in ju],
        "N_SHARED_INSTITUTIONS": shared[iu, ju],
        "EDGE_WEIGHT_COSINE": cos[iu, ju],
        "KAPPA_SOURCE_TARGET": kappa[iu, ju],
        "KAPPA_TARGET_SOURCE": kappa[ju, iu],
        "TOP_SHARED_INST_CIK": top_shared_institution(B, insts, iu, ju),
    })

    # --- Projected firm graph (NetworkX) ---
    G = nx.Graph()
    G.add_nodes_from(firms)
    G.add_weighted_edges_from(zip(edges["SOURCE_FIRM_CIK"], edges["TARGET_FIRM_CIK"],
                                  edges["EDGE_WEIGHT_COSINE"]))
    strength = dict(G.degree(weight="weight"))
    try:
        eig = nx.eigenvector_centrality(G, weight="weight", max_iter=2000)
    except nx.PowerIterationFailedConvergence:
        eig = {f: np.nan for f in firms}

    H = nx.Graph()
    H.add_nodes_from(firms)
    H.add_edges_from((u, v) for u, v, w in G.edges(data="weight")
                     if w >= DENSITY_THRESHOLD)
    comms = nx.community.louvain_communities(H, seed=42)
    comm_id = {f: k for k, c in enumerate(comms) for f in c}

    nodes = pd.DataFrame({
        "QUARTER_END": q.date(), "SIC4": sic4, "FIRM_CIK": firms,
        "TICKER": [tick[f] for f in firms], "MARKET_SHARE_PCT": s,
        "STRENGTH": [strength[f] for f in firms],
        "EIGENVECTOR_CENTRALITY": [eig[f] for f in firms],
        "COMMUNITY_ID": [comm_id[f] for f in firms],
    })

    # --- Institution contribution to MHHI Delta ---
    sd = np.where(d > 0, s / np.where(d > 0, d, 1), 0.0)
    Bs = B @ s
    contrib = (B * sd[None, :] * (Bs[:, None] - B * s[None, :])).sum(axis=1)
    inst = pd.DataFrame({
        "QUARTER_END": q.date(), "SIC4": sic4, "INST_CIK": insts,
        "MHHI_DELTA_CONTRIB": contrib, "N_FIRMS_HELD": held.sum(axis=1),
    })

    n = len(firms)
    pairs = n * (n - 1) / 2
    summary = {
        "SIC4": sic4, "QUARTER_END": q.date(), "N_FIRMS": n,
        "N_EDGES": len(edges),
        "AVG_COSINE": float(edges["EDGE_WEIGHT_COSINE"].mean()) if len(edges) else 0.0,
        "AVG_KAPPA": float(np.r_[kappa[iu, ju], kappa[ju, iu]].mean()) if len(edges) else 0.0,
        "DENSITY_AT_0_8": H.number_of_edges() / pairs if pairs else 0.0,
        "N_COMMUNITIES": len(comms),
        "MHHI_DELTA_FROM_CONTRIB": float(contrib.sum()),
    }
    return edges, nodes, inst, summary


def bipartite_validation(own, edges, sic4="3571"):
    """Build the true bipartite graph with NetworkX for one sector-quarter and
    check its projection matches the matrix-based shared-holder counts."""
    q = own["QUARTER_END"].max()
    g = own[(own["SIC4"] == sic4) & (own["QUARTER_END"] == q)]
    Gb = nx.Graph()
    firm_nodes = ["F:" + f for f in g["FIRM_CIK"].unique()]
    Gb.add_nodes_from(firm_nodes, bipartite=0)
    Gb.add_nodes_from(("I:" + i for i in g["INST_CIK"].unique()), bipartite=1)
    Gb.add_weighted_edges_from(zip("F:" + g["FIRM_CIK"], "I:" + g["INST_CIK"], g["BETA"]))
    P = bipartite.weighted_projected_graph(Gb, firm_nodes)

    e = edges[(edges["SIC4"] == sic4) & (edges["QUARTER_END"] == q.date())]
    ok = all(P["F:" + a]["F:" + b]["weight"] == n
             for a, b, n in zip(e["SOURCE_FIRM_CIK"], e["TARGET_FIRM_CIK"],
                                e["N_SHARED_INSTITUTIONS"]))
    print(f"Bipartite graph {sic4} {q.date()}: {len(firm_nodes)} firms, "
          f"{Gb.number_of_nodes() - len(firm_nodes)} institutions, "
          f"{Gb.number_of_edges()} holdings")
    print("Projection matches matrix shared-holder counts:", ok)


if __name__ == "__main__":
    m, own = load()
    own_groups = {k: g for k, g in own.groupby(["SIC4", "QUARTER_END"])}

    E, Nd, I, S = [], [], [], []
    for (sic4, q), shares in m.groupby(["SIC4", "QUARTER_END"]):
        og = own_groups.get((sic4, q))
        if og is None or len(shares) < 2:
            continue
        e, nd, inst, summ = analyse_group(sic4, q, shares.reset_index(drop=True), og)
        E.append(e); Nd.append(nd); I.append(inst); S.append(summ)

    edges = pd.concat(E, ignore_index=True)
    nodes = pd.concat(Nd, ignore_index=True)
    inst = pd.concat(I, ignore_index=True)
    summary = pd.DataFrame(S)

    edges.to_csv(EDGES_OUT, index=False)
    nodes.to_csv(NODES_OUT, index=False)
    inst.to_csv(INST_OUT, index=False)
    summary.to_csv(SECTOR_OUT, index=False)
    print(f"Saved: {len(edges)} edges, {len(nodes)} nodes, "
          f"{len(inst)} institution rows, {len(summary)} sector-quarters\n")

    print("--- Sanity checks ---")
    bipartite_validation(own, edges)
    mh = pd.read_csv(f"{PROC}/mhhi_by_sic4_quarter.csv", dtype={"SIC4": str})
    chk = summary.assign(QUARTER_END=summary["QUARTER_END"].astype(str)).merge(
        mh[["SIC4", "QUARTER_END", "MHHI_DELTA"]], on=["SIC4", "QUARTER_END"])
    print("Max |sum of institution contributions - MHHI_DELTA|:",
          round(float((chk["MHHI_DELTA_FROM_CONTRIB"] - chk["MHHI_DELTA"]).abs().max()), 6))
    print("Cosine within [0, 1]:",
          bool(edges["EDGE_WEIGHT_COSINE"].between(0, 1 + 1e-9).all()))

    print("\n--- Network summary: mean by sector ---")
    print(summary.groupby("SIC4")[["N_FIRMS", "AVG_COSINE", "AVG_KAPPA",
                                   "DENSITY_AT_0_8", "N_COMMUNITIES"]]
                 .mean().round(3).to_string())

    last = inst["QUARTER_END"].max()
    top = (inst[inst["QUARTER_END"] == last]
           .groupby("INST_CIK")["MHHI_DELTA_CONTRIB"].sum()
           .sort_values(ascending=False).head(10))
    print(f"\n--- Top 10 institutions by MHHI Delta contribution, {last} (all sectors) ---")
    print(top.round(1).to_string())