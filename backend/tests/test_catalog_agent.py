"""Rebuild Phase 3 — the agent loop, driven by a scripted
driver model (the transport seam is stubbed; no live AI).

The script walks the SBUPM246V shape end to end: open the
page, read the recorded data response (12 of 24 — Matco's
rotating slice), replay it for the other 12, submit the full
24. The referee must verify, the run must return the 24, and
through run_lookup the library must record the entry as
VERIFIED — the first write path that can earn that status.

A second script submits the contaminated list instead: the
referee rejects the cross-sell pieces, the same submit comes
back unchanged, and the loop ends honestly partial.
"""

import json
import uuid

import pytest

from app.modules.billing import ai_service
from app.modules.catalog import agent, grounded, library, lookup
from app.modules.core import models as core_models

_PAGE = """
<html><head><title>SBUPM246V 24-Piece Socket Set</title></head>
<body><main>
  <h1>24-Piece 3/8 Drive ADV Universal Impact Socket Set</h1>
  <section class="product-details"><h2>Set Details</h2>
    <div class="piece-grid">
      <div class="card"><a href="/p/bup10m6v">BUP10M6V socket</a> Part No: BUP10M6V $31.95</div>
      <div class="card"><a href="/p/bup11m6v">BUP11M6V socket</a> Part No: BUP11M6V $35.95</div>
      <div class="card"><a href="/p/bxp6v">BXP6V extension</a> Part No: BXP6V $20.95</div>
    </div>
  </section>
  <aside class="rail"><h2>Similar Products</h2>
    <div class="card"><a href="/p/mt4779p">MT4779P impact wrench</a> $499.95</div>
  </aside>
</main></body></html>
"""

_STANDARD = [f"BUP{i}M6V" for i in range(10, 20)]
_DEEP = [f"BDUP{i}M6V" for i in range(10, 20)]
_ALL24 = _STANDARD + _DEEP + ["BXP3V", "BXP6V", "BXP12V", "BUP2BV"]


def _name(model):
    if model.startswith("BDUP"):
        return f"{model[4:-3]}MM DEEP UNIVERSAL IMPACT SOCKET"
    if model.startswith("BXP"):
        return "EXTENSION BAR"
    if model == "BUP2BV":
        return "ADAPTER"
    return f"{model[3:-3]}MM UNIVERSAL IMPACT SOCKET"


def _payload(models):
    return json.dumps(
        {
            "payLoad": {
                "products": [
                    {"sku": m, "price": 30.0} for m in models
                ]
            }
        }
    )


def _proposal(models):
    return {
        "status": "found",
        "product": {
            "brand": "Matco Tools",
            "model": "SBUPM246V",
            "name": "24-Piece 3/8 Drive ADV Universal Impact Socket Set",
            "category": "Socket set",
            "size": "3/8 in drive",
            "msrp": 499.95,
            "photos": [],
            "specs": [],
            "warranty": {"type": "lifetime", "months": None, "terms": ""},
        },
        "is_set": True,
        "stated_piece_count": 24,
        "makeup": [
            {"type": "standard sockets", "size_from": 10, "size_to": 19, "qty": 10},
            {"type": "deep sockets", "size_from": 10, "size_to": 19, "qty": 10},
            {"type": "extensions", "size_from": None, "size_to": None, "qty": 3},
            {"type": "adapter", "size_from": None, "size_to": None, "qty": 1},
        ],
        "pieces": [
            {
                "model": m,
                "name": _name(m),
                "msrp": 31.95,
                "image_url": None,
                "qty": 1,
                "source": "set_contents",
                # The first slice cites the first recording;
                # pieces from the replayed slice cite R2.
                "evidence": [
                    {"id": "R1" if m in _ALL24[:12] else "R2", "quote": m}
                ],
            }
            for m in models
        ],
        "addons": [],
    }


def _script(turns):
    state = {"turn": 0}

    def fake_turn(db, *, instructions, input_items, tools, **kwargs):
        index = state["turn"]
        state["turn"] += 1
        calls = turns[min(index, len(turns) - 1)]
        return {
            "output": [
                {
                    "type": "function_call",
                    "name": name,
                    "arguments": json.dumps(args),
                    "call_id": f"call-{index}-{i}",
                }
                for i, (name, args) in enumerate(calls)
            ]
        }

    return fake_turn


@pytest.fixture()
def seams(monkeypatch):
    monkeypatch.setattr(ai_service, "ai_configured", lambda db: True)
    monkeypatch.setattr(
        agent,
        "_load_page",
        lambda url: (
            _PAGE,
            [],
            [
                {
                    "url": "https://www.matcotools.com/arc/getProductsData",
                    "status": 200,
                    "arrays": [
                        {
                            "path": "$.payLoad.products",
                            "count": 12,
                            "keys": ["price", "sku"],
                        }
                    ],
                    "data": json.loads(_payload(_ALL24[:12])),
                }
            ],
            "rendered",
        ),
    )
    monkeypatch.setattr(
        agent,
        "_fetch_url",
        lambda url: ("application/json", _payload(_ALL24[12:])),
    )


def test_agent_run_verifies_the_full_set(db, seams, monkeypatch):
    turns = [
        [("open_page", {"url": "https://www.matcotools.com/catalog/product/sbupm246v"})],
        [("read_data_response", {"response_id": "R1", "path": "$.payLoad.products"})],
        [("replay_data_response", {"response_id": "R1"})],
        [("submit", {"proposal": _proposal(_ALL24)})],
    ]
    monkeypatch.setattr(ai_service, "run_agent_turn", _script(turns))
    result = agent.run_agent_lookup(db, brand="Matco Tools", model="SBUPM246V")
    assert result is not None
    assert result["agent_status"] == "verified"
    assert len(result["pieces"]) == 24
    assert {p["model"] for p in result["pieces"]} == set(_ALL24)


def test_agent_run_ends_partial_on_a_contaminated_submit(db, seams, monkeypatch):
    junk = ["MT4779M", "MT4779B", "MT4779G", "MT4779P", "MT4779SG", "MT4765G"]
    contaminated = _proposal(_ALL24[:12] + junk)
    for piece in contaminated["pieces"]:
        if piece["model"].startswith("MT"):
            piece["name"] = "IMPACT WRENCH"
            piece["source"] = "set_contents"
    turns = [
        [("open_page", {"url": "https://www.matcotools.com/catalog/product/sbupm246v"})],
        [("submit", {"proposal": contaminated})],
        [("submit", {"proposal": contaminated})],
        [("submit", {"proposal": contaminated})],
    ]
    monkeypatch.setattr(ai_service, "run_agent_turn", _script(turns))
    result = agent.run_agent_lookup(db, brand="Matco Tools", model="SBUPM246V")
    assert result is not None
    assert result["agent_status"] == "partial"
    confirmed = {p["model"] for p in result["pieces"]}
    assert not any(m.startswith("MT") for m in confirmed)


def test_agent_reads_the_mac_feed_as_evidence(db, monkeypatch):
    from app.modules.catalog import feeds

    monkeypatch.setattr(ai_service, "ai_configured", lambda db_: True)
    monkeypatch.setattr(
        feeds,
        "mac_product",
        lambda model, quick=False: {
            "fields": {
                "brand": "Mac Tools",
                "model": "SMUPM96TR",
                "name": "9-Piece Universal Socket Set",
                "msrp": 459.99,
            },
            "pieces": [
                {"name": f"Socket {i}", "model": f"MUP{i}MMR", "msrp": 20.0, "image_url": None}
                for i in range(10, 19)
            ],
            "piece_count": None,
            "photos": [],
            "specs": {},
            "warranty_type": None,
            "warranty_months": None,
            "warranty_terms": None,
            "source_name": "Mac Tools",
            "source_url": "https://www.mactools.com/products/smupm96tr",
            "image_url": None,
            "ai_used": False,
        },
    )
    proposal = {
        "status": "found",
        "product": {
            "brand": "Mac Tools",
            "model": "SMUPM96TR",
            "name": "9-Piece Universal Socket Set",
            "msrp": 459.99,
            "photos": [],
            "specs": [],
            "warranty": {"type": None, "months": None, "terms": ""},
        },
        "is_set": True,
        "stated_piece_count": 9,
        "makeup": [],
        "pieces": [
            {
                "model": f"MUP{i}MMR",
                "name": f"Socket {i}",
                "msrp": 20.0,
                "image_url": None,
                "qty": 1,
                "source": "set_contents",
                "evidence": [{"id": "R1", "quote": f"MUP{i}MMR"}],
            }
            for i in range(10, 19)
        ],
        "addons": [],
    }
    turns = [
        [("read_feed", {})],
        [("submit", {"proposal": proposal})],
    ]
    monkeypatch.setattr(ai_service, "run_agent_turn", _script(turns))
    result = agent.run_agent_lookup(db, brand="Mac Tools", model="SMUPM96TR")
    assert result is not None
    assert result["agent_status"] == "verified"
    assert len(result["pieces"]) == 9


@pytest.fixture()
def seeker(db):
    user = core_models.User(
        id=uuid.uuid4(),
        account_number="TV-M-000512",
        email="agentseeker@example.com",
        name="Agent Seeker",
        password_hash="not-a-real-hash",
        account_types=["mechanic_technician"],
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_run_lookup_records_a_verified_agent_result(
    db, seeker, seams, monkeypatch
):
    turns = [
        [("open_page", {"url": "https://www.matcotools.com/catalog/product/sbupm246v"})],
        [("replay_data_response", {"response_id": "R1"})],
        [("submit", {"proposal": _proposal(_ALL24)})],
    ]
    monkeypatch.setattr(ai_service, "run_agent_turn", _script(turns))
    monkeypatch.setattr(agent, "agent_enabled", lambda db_: True)
    monkeypatch.setattr(lookup.grounded, "search_configured", lambda db_: True)

    def _boom(*args, **kwargs):
        raise AssertionError("the old walk must not run behind the agent")

    monkeypatch.setattr(grounded, "grounded_product", _boom)
    result = lookup.run_lookup(
        db, seeker.id, brand="Matco Tools", model="SBUPM246V", quick=False
    )
    assert len(result["pieces"]) == 24
    stored = library.library_result(db, brand="Matco Tools", model="SBUPM246V")
    assert stored["status"] == "verified"
    assert len(stored["pieces"]) == 24


def test_malformed_proposal_shapes_never_crash(db, seams, monkeypatch):
    # Live failure, 2026-11-20: a run proposed photos=true and
    # the result builder died with TypeError. Model output is
    # untrusted typing — wrong shapes are dropped, the run
    # still returns an honest result.
    proposal = _proposal(_ALL24[:12])
    proposal["product"]["photos"] = True
    proposal["product"]["msrp"] = "499.95"
    proposal["pieces"][0]["msrp"] = True
    turns = [
        [("open_page", {"url": "https://www.matcotools.com/catalog/product/sbupm246v"})],
        [("read_data_response", {"response_id": "R1", "path": "$.payLoad.products"})],
        [("submit", {"proposal": proposal})],
    ]
    monkeypatch.setattr(ai_service, "run_agent_turn", _script(turns))
    result = agent.run_agent_lookup(db, brand="Matco Tools", model="SBUPM246V")
    assert result is not None
    assert result["photos"] == []
    assert result["fields"]["msrp"] == 499.95


def test_feed_piece_count_floors_the_referee(db, seams, monkeypatch):
    # Live failure, 2026-11-20: a 9-piece Mac set read from
    # the feed verified as a bare product (no page was ever
    # opened, so no page stated a count). The feed's own
    # piece list is evidence of the count.
    from app.modules.catalog import feeds

    monkeypatch.setattr(
        feeds,
        "mac_product",
        lambda model: {
            "source_url": "https://www.mactools.com/products/smupm96tr",
            "fields": {"brand": "Mac Tools", "model": "SMUPM96TR", "msrp": 459.99},
            "pieces": [
                {"model": f"P{i}", "msrp": 10.0, "name": f"piece {i}"}
                for i in range(9)
            ],
            "photos": [],
            "specs": {},
        },
    )
    proposal = {
        "product": {"brand": "Mac Tools", "model": "SMUPM96TR", "name": "Set", "msrp": 459.99},
        "is_set": False,
        "pieces": [],
    }
    turns = [
        [("read_feed", {})],
        [("submit", {"proposal": proposal})],
        [("submit", {"proposal": proposal})],
        [("submit", {"proposal": proposal})],
    ]
    monkeypatch.setattr(ai_service, "run_agent_turn", _script(turns))
    result = agent.run_agent_lookup(db, brand="Mac Tools", model="SMUPM96TR")
    assert result is not None
    # Round 8 contract (2026-11-21, supersedes the round-2
    # floor-only reading): the feed is a system-gathered
    # source, so its piece list is ASSEMBLED by the system
    # and judged by the referee — the set verifies WITH its
    # 9 pieces, never as a bare product. (Under round 2 this
    # asserted partial "0 of 9": the feed then counted only
    # as a floor and its pieces were unusable facts.)
    assert result["agent_status"] == "verified"
    assert len(result["pieces"]) == 9


def test_library_record_floors_the_referee(db, seams, monkeypatch):
    # Live failure, 2026-11-20 (smoke 3): SMUPM96TR verified
    # with zero pieces through a path that read neither the
    # feed nor a page stating the count — but the library
    # already knew it as a 9-piece set. That knowledge is a
    # floor: a minimum to beat, never a source of facts.
    from app.modules.catalog import library

    record = {
        "brand": "Mac Tools",
        "model": "SMUPM96TR",
        "name": "1/4 Drive Universal Impact Socket Set",
        "msrp": 459.99,
        "is_set": True,
        "piece_count": 9,
        "pieces": [
            {"name": f"socket {i}", "model": f"S{i}", "msrp": 20.0}
            for i in range(9)
        ],
    }
    # Row 325: library knowledge the referee may stand on
    # must be admitted knowledge — this record stands for
    # the maker's printed catalog, not a third-party web
    # pull (which admission now parks, unserved).
    assert library.import_product(
        db, record, source_name="Mac Tools catalog", source_kind="seed"
    )
    proposal = {
        "product": {"brand": "Mac Tools", "model": "SMUPM96TR", "name": "Set", "msrp": 459.99},
        "is_set": False,
        "pieces": [],
    }
    turns = [
        [("submit", {"proposal": proposal})],
        [("submit", {"proposal": proposal})],
        [("submit", {"proposal": proposal})],
    ]
    monkeypatch.setattr(ai_service, "run_agent_turn", _script(turns))
    result = agent.run_agent_lookup(db, brand="Mac Tools", model="SMUPM96TR")
    assert result is not None
    assert result["agent_status"] == "partial"
    assert any("0 of 9" in gap for gap in result["agent_gaps"])


def _products_payload(models):
    # The REAL Matco getProductsData shape, trimmed from a
    # live capture (2026-11-20) — the round-4 fixture invented
    # {sku, name, price} and the reader read zero pieces from
    # the actual page. Fixtures come from captures now.
    return json.dumps(
        {
            "payLoad": {
                "products": [
                    {
                        "productId": "2395827",
                        "modelCode": m,
                        "displayName": f"Piece {m}",
                        "productPrice": {
                            "minListPrice": 35.95,
                            "maxListPrice": 35.95,
                            "minSalePrice": 35.95,
                        },
                        "skus": {
                            m: {
                                "skuId": m,
                                "media": {
                                    "largeImg": f"https://img.example/{m}.jpg",
                                    "smallImg": f"https://img.example/{m}-s.jpg",
                                },
                            }
                        },
                    }
                    for m in models
                ]
            }
        }
    )


def test_collect_pieces_unions_rotating_slices(db, monkeypatch):
    # The SBUPM failure shape: the contents endpoint serves
    # a rotating slice per load. collect_pieces must union
    # the slices IN CODE and stop at the stated count.
    from app.modules.catalog import evidence as ev

    run = agent._Run(db, brand="Matco Tools", model="SBUPM246V", upc="")
    url = "https://www.matcotools.com/api/getProductsData"
    seed = ev.ResponseRecorder()
    seed.offer(url, 200, "application/json", _products_payload(["P1", "P2", "P3"]))
    run._register_recordings(seed.recordings)
    run.pages[url] = {"map": {"stated_piece_count": 6}}
    slices = [
        _products_payload(["P3", "P4", "P5"]),
        _products_payload(["P4", "P5", "P6"]),
        _products_payload(["P1", "P2", "P3"]),
    ]
    calls = {"n": 0}

    def fake_fetch(u):
        body = slices[min(calls["n"], len(slices) - 1)]
        calls["n"] += 1
        return ("application/json", body)

    monkeypatch.setattr(agent, "_fetch_url", fake_fetch)
    out = json.loads(run.tool_collect_pieces({"response_id": "R1"}))
    assert out["collected"] == 6
    assert out["complete"] is True
    by_model = {p["model"]: p for p in out["pieces"]}
    assert by_model["P1"]["msrp"] == 35.95
    assert by_model["P1"]["image_url"] == "https://img.example/P1.jpg"
    assert by_model["P1"]["name"] == "Piece P1"
    assert {p["model"] for p in out["pieces"]} == {"P1", "P2", "P3", "P4", "P5", "P6"}
    assert calls["n"] == 2  # stopped at the stated count


def test_collect_pieces_stops_when_union_stops_growing(db, monkeypatch):
    from app.modules.catalog import evidence as ev

    run = agent._Run(db, brand="Matco Tools", model="SBUPM246V", upc="")
    url = "https://www.matcotools.com/api/getProductsData"
    seed = ev.ResponseRecorder()
    seed.offer(url, 200, "application/json", _products_payload(["P1", "P2"]))
    run._register_recordings(seed.recordings)
    monkeypatch.setattr(
        agent, "_fetch_url",
        lambda u: ("application/json", _products_payload(["P1", "P2"])),
    )
    out = json.loads(run.tool_collect_pieces({"response_id": "R1"}))
    assert out["collected"] == 2
    assert out["complete"] is False


def test_text_only_turn_is_nudged_not_fatal(db, seams, monkeypatch):
    # Traced live failure, 2026-11-20: the driver answered
    # with a summary mid-hunt and the loop broke silently,
    # discarding the run. A text-only turn now earns a nudge.
    turns = [
        [],  # text-only turn: no function calls at all
        [("submit", {"proposal": {
            "product": {"brand": "Matco Tools", "model": "SBUPM246V", "name": "Set"},
            "is_set": False,
            "pieces": [],
        }})],
        [("submit", {"proposal": {
            "product": {"brand": "Matco Tools", "model": "SBUPM246V", "name": "Set"},
            "is_set": False,
            "pieces": [],
        }})],
        [("submit", {"proposal": {
            "product": {"brand": "Matco Tools", "model": "SBUPM246V", "name": "Set"},
            "is_set": False,
            "pieces": [],
        }})],
    ]
    monkeypatch.setattr(ai_service, "run_agent_turn", _script(turns))
    result = agent.run_agent_lookup(db, brand="Matco Tools", model="SBUPM246V")
    assert result is not None
    assert result["fields"]["name"] == "Set"


def _cards_page(models, total=6):
    cards = "".join(
        f'<div class="card"><a href="/p/{m}">3/8 DRIVE SOCKET Part No: {m}</a></div>'
        for m in models
    )
    return (
        f"<html><head><title>{total} PIECE SOCKET SET SBUPM246V</title></head>"
        f'<body><div><h2>Set Details</h2>{cards}</div></body></html>'
    )


def test_collect_contents_unions_visible_cards_across_loads(db, monkeypatch):
    # Ryan's standing order (row 200, reasserted 2026-11-20):
    # gather from what the page SHOWS. The page shows a
    # rotating slice of its contents cards; collect_contents
    # reloads in code and unions the visible cards — no site
    # data plumbing involved.
    run = agent._Run(db, brand="Matco Tools", model="SBUPM246V", upc="")
    url = "https://www.matcotools.com/catalog/product/sbupm246v"
    slices = [
        _cards_page(["P1", "P2", "P3"]),
        _cards_page(["P3", "P4", "P5"]),
        _cards_page(["P4", "P5", "P6"]),
        _cards_page(["P1", "P2", "P3"]),
    ]
    calls = {"n": 0}

    def fake_load(u):
        html = slices[min(calls["n"], len(slices) - 1)]
        calls["n"] += 1
        return (html, [], [], "rendered")

    monkeypatch.setattr(agent, "_load_page", fake_load)
    run.tool_open_page({"url": url})
    out = json.loads(run.tool_collect_contents({}))
    assert out["collected_cards"] == 6
    assert out["complete"] is True
    assert any("P6" in card for card in out["cards"])
    assert calls["n"] == 3  # seed open + 2 reloads to reach 6


def test_collect_contents_stops_when_the_page_stops_rotating(db, monkeypatch):
    run = agent._Run(db, brand="Matco Tools", model="SBUPM246V", upc="")
    url = "https://www.matcotools.com/catalog/product/sbupm246v"
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (_cards_page(["P1", "P2"]), [], [], "rendered"),
    )
    run.tool_open_page({"url": url})
    out = json.loads(run.tool_collect_contents({}))
    assert out["collected_cards"] == 2
    assert out["complete"] is False


def test_every_strict_tool_lists_all_properties_as_required():
    # Live failure 2026-11-21: collect_contents shipped with a
    # property outside `required` under strict mode — the
    # provider rejected the WHOLE tool list (HTTP 400) and
    # every agent run died on its first turn. Strict schemas
    # require every property to be listed in required
    # (optional means nullable, not absent).
    for tool in agent._TOOLS:
        if "parameters" not in tool:
            continue  # built-in entries (web_search) carry no schema
        params = tool["parameters"]
        if tool.get("strict"):
            assert set(params["properties"]) <= set(params["required"]), tool["name"]


def test_submit_assembles_pieces_from_what_the_run_gathered(db, monkeypatch):
    # Round 8 (the rethink, from the live traced run of
    # 2026-11-21): the run had genuinely gathered 15+ pieces
    # and the referee confirmed 7 — the opened pieces were
    # dropped as "no evidence" because the AI's citation form
    # didn't match the registry. Now the SYSTEM assembles
    # pieces from its own gathering (cards, piece pages, data)
    # and the referee judges the assembly. The proposal below
    # lists NO pieces at all.
    run = agent._Run(db, brand="Matco Tools", model="SBUPM246V", upc="")
    url = "https://www.matcotools.com/catalog/product/sbupm246v"
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (_cards_page(["P100", "P200", "P300"], total=4), [], [], "rendered"),
    )
    run.tool_open_page({"url": url})
    run.piece_pages["p400"] = {
        "found": True, "name": "3/8 DRIVE SOCKET P400", "msrp": 10.5,
        "image_url": "https://img.example/p400.jpg", "brand": "Matco Tools",
        "drive": None, "size": None,
    }
    out = json.loads(run.tool_submit({"proposal": {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "4 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 4, "pieces": [],
        # Round 10: the hunted piece page (P4) needs a second
        # membership witness — the set's makeup, which sums
        # to the stated count here, provides it (P+M).
        "makeup": [{"type": "socket", "qty": 4}],
    }}))
    assert out["verdict"] == "verified"
    assert out["confirmed"] == 4


def test_assembly_does_not_rescue_an_invented_piece(db, monkeypatch):
    # Assembly grants evidence only for what the system
    # gathered. A proposed piece the run never saw stays
    # unconfirmed.
    run = agent._Run(db, brand="Matco Tools", model="SBUPM246V", upc="")
    url = "https://www.matcotools.com/catalog/product/sbupm246v"
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (_cards_page(["P100"], total=4), [], [], "rendered"),
    )
    run.tool_open_page({"url": url})
    out = json.loads(run.tool_submit({"proposal": {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "4 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 4,
        "pieces": [{"model": "ZZZ999", "name": "INVENTED SOCKET",
                    "evidence": [{"id": "S1", "quote": "no such text"}]}],
    }}))
    assert out["verdict"] == "partial"
    assert out["confirmed"] == 1
    assert any(u["model"] == "ZZZ999" for u in out["unconfirmed"])


def _data_recording(run, url, products, origin):
    rec = {
        "url": "https://api.example/data",
        "status": 200,
        "arrays": [],
        "data": {"payLoad": {"products": products}},
    }
    return run._register_recordings([rec], origin=origin)[0]


def test_assembly_ignores_data_from_non_target_pages(db, monkeypatch):
    # Round 9, from the live traced run of 2026-11-21: the
    # assembly harvested a search-results response and the
    # referee confirmed 29 pieces for the 24-piece SBUPM246V
    # — the MT4779* similar-products wrenches, two other
    # sets, and the set itself. Data contributes pieces only
    # from the target product's own pages.
    run = agent._Run(db, brand="Matco Tools", model="SBUPM246V", upc="")
    url = "https://www.matcotools.com/catalog/product/sbupm246v"
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (_cards_page(["P100", "P200"], total=2), [], [], "rendered"),
    )
    run.tool_open_page({"url": url})
    _data_recording(run, url, [
        {"modelCode": "P200", "displayName": "SOCKET P200",
         "productPrice": {"minListPrice": 5.0}},
        {"modelCode": "SBUPM246V", "displayName": "THE SET ITSELF",
         "productPrice": {"minListPrice": 499.95}},
    ], origin=url)
    _data_recording(run, url, [
        {"modelCode": "MT4779B", "displayName": "IMPACT WRENCH",
         "productPrice": {"minListPrice": 300.0}},
    ], origin="https://www.matcotools.com/catalog/search?q=sbupm246v")
    out = json.loads(run.tool_submit({"proposal": {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "2 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 2, "pieces": [],
    }}))
    assert out["verdict"] == "verified"
    assert out["confirmed"] == 2


def test_unchanged_resubmit_is_refused(db, monkeypatch):
    # Round 9: resubmitting the identical proposal with no
    # new gathering returns "unchanged" and never re-judges.
    run = agent._Run(db, brand="Matco Tools", model="SBUPM246V", upc="")
    url = "https://www.matcotools.com/catalog/product/sbupm246v"
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (_cards_page(["P1"], total=4), [], [], "rendered"),
    )
    run.tool_open_page({"url": url})
    proposal = {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "4 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 4, "pieces": [],
    }
    first = json.loads(run.tool_submit({"proposal": proposal}))
    assert first["verdict"] == "partial"
    second = json.loads(run.tool_submit({"proposal": proposal}))
    assert second["verdict"] == "unchanged"


def test_auto_collect_after_first_partial_submit(db, monkeypatch):
    # Round 11: after the first partial submit on a set, the
    # SYSTEM unions the rotating contents in code — traced
    # runs kept ending with true pieces one witness short
    # because the driver spent its steps hunting singles
    # instead of running the collectors.
    from app.modules.billing import ai_service

    monkeypatch.setattr(ai_service, "ai_configured", lambda db: True)
    slices = [["P100", "P200"], ["P300", "P400"], ["P100", "P200"]]
    state = {"calls": 0}

    def rotating(url):
        idx = min(state["calls"], len(slices) - 1)
        state["calls"] += 1
        return (_cards_page(slices[idx], total=4), [], [], "rendered")

    monkeypatch.setattr(agent, "_load_page", rotating)
    seen = {"auto_note": False}
    proposal = {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "4 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 4, "pieces": [],
    }
    turns = [
        [("open_page", {"url": "https://www.matcotools.com/catalog/product/sbupm246v"})],
        [("submit", {"proposal": proposal})],
        [("submit", {"proposal": proposal})],
    ]

    def fake_turn(db, *, instructions, input_items, tools, **kwargs):
        index = fake_turn.state
        fake_turn.state += 1
        if any(
            "SYSTEM COLLECTION" in str(item.get("content") or "")
            for item in input_items
        ):
            seen["auto_note"] = True
        calls = turns[min(index, len(turns) - 1)]
        return {
            "output": [
                {
                    "type": "function_call",
                    "name": name,
                    "arguments": json.dumps(args),
                    "call_id": f"call-{index}-{i}",
                }
                for i, (name, args) in enumerate(calls)
            ]
        }

    fake_turn.state = 0
    monkeypatch.setattr(ai_service, "run_agent_turn", fake_turn)
    result = agent.run_agent_lookup(db, brand="Matco Tools", model="SBUPM246V")
    assert seen["auto_note"] is True
    assert result is not None
    assert result["agent_status"] == "verified"
    assert len(result["pieces"]) == 4


def test_auto_hunt_opens_data_only_pieces(db, monkeypatch):
    # Round 12/15: P300 sits in a data array that does NOT
    # overlap the visible contents (weak data, d) — the
    # SYSTEM HUNT opens its page after the partial submit
    # that names it. Under round 15's witness classes d+P
    # alone still cannot confirm; the driver's second
    # submit adds the makeup it read from the description
    # (M), and d+P+M confirms.
    from app.modules.billing import ai_service

    monkeypatch.setattr(ai_service, "ai_configured", lambda db: True)
    url = "https://www.matcotools.com/catalog/product/sbupm246v"
    data_rec = {
        "url": "https://www.matcotools.com/arc/getProductsData",
        "status": 200,
        "arrays": [],
        "data": {"payLoad": {"products": [
            {"modelCode": "P300", "displayName": "SOCKET P300",
             "productPrice": {"minListPrice": 9.0}},
            {"modelCode": "MT9999", "displayName": "IMPACT WRENCH",
             "productPrice": {"minListPrice": 99.0}},
        ]}},
    }
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (_cards_page(["P100", "P200"], total=3),
                   [], [data_rec], "rendered"),
    )
    monkeypatch.setattr(
        ai_service, "web_search",
        lambda db, subject, max_results=8: [
            {"url": "https://www.matcotools.com/p/P300", "title": "SOCKET P300"}
        ],
    )
    monkeypatch.setattr(
        agent, "_piece_page",
        lambda u: {"candidates": [{
            "model": "P300", "name": "SOCKET P300", "msrp": 9.0,
            "image": None, "brand": "Matco Tools", "size": None,
        }]},
    )
    seen = {"hunt_note": False}
    base = {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "3 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 3, "pieces": [],
    }
    with_makeup = dict(base, makeup=[{"type": "sockets", "size_from": 100, "size_to": 300, "qty": 3}])
    turns = [
        [("open_page", {"url": url})],
        [("submit", {"proposal": base})],
        [("submit", {"proposal": with_makeup})],
    ]

    def fake_turn(db, *, instructions, input_items, tools, **kwargs):
        index = fake_turn.state
        fake_turn.state += 1
        if any(
            "SYSTEM HUNT" in str(item.get("content") or "")
            for item in input_items
        ):
            seen["hunt_note"] = True
        calls = turns[min(index, len(turns) - 1)]
        return {
            "output": [
                {
                    "type": "function_call",
                    "name": name,
                    "arguments": json.dumps(args),
                    "call_id": f"call-{index}-{i}",
                }
                for i, (name, args) in enumerate(calls)
            ]
        }

    fake_turn.state = 0
    monkeypatch.setattr(ai_service, "run_agent_turn", fake_turn)
    result = agent.run_agent_lookup(db, brand="Matco Tools", model="SBUPM246V")
    assert seen["hunt_note"] is True
    assert result is not None
    assert result["agent_status"] == "verified"
    assert len(result["pieces"]) == 3

def test_pattern_candidates_fill_numbering_holes():
    models = {f"bup{n}m6v" for n in (10, 11, 12, 14, 16, 19)}
    models |= {f"bdup{n}m6v" for n in (10, 11, 12)}
    models |= {"bxp3v", "bxp6v", "mt4779b"}
    found = agent._pattern_candidates(models)
    assert "bup13m6v" in found and "bup15m6v" in found
    assert "bup17m6v" in found and "bup18m6v" in found
    assert not any(c.startswith("bxp") for c in found)
    assert agent._pattern_candidates({"a1", "b2"}) == []


def test_auto_pattern_hunt_finds_the_missing_socket(db, monkeypatch):
    # Round 14: SK12X appears in NO contents card and NO
    # data — it exists only as the hole in the SK10X/SK11X/
    # SK13X/SK14X run. The system derives it, finds its page,
    # and the makeup witnesses it (P+M). SK15X sits outside
    # the observed run, so the run honestly stays partial.
    from app.modules.billing import ai_service

    monkeypatch.setattr(ai_service, "ai_configured", lambda db: True)
    url = "https://www.matcotools.com/catalog/product/sbupm246v"
    data_rec = {
        "url": "https://www.matcotools.com/arc/getProductsData",
        "status": 200,
        "arrays": [],
        "data": {"payLoad": {"products": [
            {"modelCode": "SK11X", "displayName": "SOCKET SK11X",
             "productPrice": {"minListPrice": 8.0}},
            {"modelCode": "SK13X", "displayName": "SOCKET SK13X",
             "productPrice": {"minListPrice": 9.0}},
            {"modelCode": "SK14X", "displayName": "SOCKET SK14X",
             "productPrice": {"minListPrice": 9.5}},
        ]}},
    }
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (_cards_page(["SK10X", "SK11X"], total=6), [], [data_rec], "rendered"),
    )

    def fake_search(db, subject, max_results=8):
        model = subject.rsplit(" ", 1)[-1]
        return [{"url": f"https://www.matcotools.com/p/{model}", "title": model}]

    monkeypatch.setattr(ai_service, "web_search", fake_search)

    def fake_piece_page(u):
        model = u.rsplit("/", 1)[-1].upper()
        return {"candidates": [{
            "model": model, "name": f"SOCKET {model}", "msrp": 9.0,
            "image": None, "brand": "Matco Tools", "size": None,
        }]}

    monkeypatch.setattr(agent, "_piece_page", fake_piece_page)
    seen = {"pattern_note": False}
    proposal = {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "6 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 6,
        "makeup": [{"type": "sockets", "size_from": 10, "size_to": 15, "qty": 6}],
        "pieces": [],
    }
    turns = [
        [("open_page", {"url": url})],
        [("submit", {"proposal": proposal})],
        [("submit", {"proposal": proposal})],
    ]

    def fake_turn(db, *, instructions, input_items, tools, **kwargs):
        index = fake_turn.state
        fake_turn.state += 1
        if any(
            "SYSTEM PATTERN HUNT" in str(item.get("content") or "")
            for item in input_items
        ):
            seen["pattern_note"] = True
        calls = turns[min(index, len(turns) - 1)]
        return {
            "output": [
                {
                    "type": "function_call",
                    "name": name,
                    "arguments": json.dumps(args),
                    "call_id": f"call-{index}-{i}",
                }
                for i, (name, args) in enumerate(calls)
            ]
        }

    fake_turn.state = 0
    monkeypatch.setattr(ai_service, "run_agent_turn", fake_turn)
    result = agent.run_agent_lookup(db, brand="Matco Tools", model="SBUPM246V")
    assert seen["pattern_note"] is True
    assert result is not None
    assert "SK12X" in {p["model"] for p in result["pieces"]}


def test_second_collection_pass_witnesses_page_only_pieces(db, monkeypatch):
    # Round 17: SK12X's page is opened (P) but the first
    # contents union never serves its card. A later partial
    # submit re-arms the collection; the rotated contents
    # now carry its card (C) and the set verifies.
    from app.modules.billing import ai_service

    monkeypatch.setattr(ai_service, "ai_configured", lambda db: True)
    url = "https://www.matcotools.com/catalog/product/sbupm246v"
    data_rec = {
        "url": "https://www.matcotools.com/arc/getProductsData",
        "status": 200,
        "arrays": [],
        "data": {"payLoad": {"products": [
            {"modelCode": "SK11X", "displayName": "SOCKET SK11X",
             "productPrice": {"minListPrice": 8.0}},
            {"modelCode": "SK13X", "displayName": "SOCKET SK13X",
             "productPrice": {"minListPrice": 9.0}},
        ]}},
    }
    calls = {"n": 0}

    def fake_load(u):
        calls["n"] += 1
        cards = ["SK10X", "SK11X", "SK13X"]
        if calls["n"] >= 3:
            cards = ["SK10X", "SK11X", "SK12X", "SK13X"]
        return (_cards_page(cards, total=4), [], [data_rec], "rendered")

    monkeypatch.setattr(agent, "_load_page", fake_load)
    monkeypatch.setattr(
        agent, "_piece_page",
        lambda u: {"candidates": [{
            "model": "SK12X", "name": "SOCKET SK12X", "msrp": 9.0,
            "image": None, "brand": "Matco Tools", "size": None,
        }]},
    )
    proposal = {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "4 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 4, "pieces": [],
    }
    turns = [
        [("open_page", {"url": url})],
        [("open_piece", {"url": "https://www.matcotools.com/p/SK12X"})],
        [("submit", {"proposal": proposal})],
        [("submit", {"proposal": proposal})],
        [("submit", {"proposal": proposal})],
    ]

    def fake_turn(db, *, instructions, input_items, tools, **kwargs):
        index = fake_turn.state
        fake_turn.state += 1
        calls_list = turns[min(index, len(turns) - 1)]
        return {
            "output": [
                {
                    "type": "function_call",
                    "name": name,
                    "arguments": json.dumps(args),
                    "call_id": f"call-{index}-{i}",
                }
                for i, (name, args) in enumerate(calls_list)
            ]
        }

    fake_turn.state = 0
    monkeypatch.setattr(ai_service, "run_agent_turn", fake_turn)
    result = agent.run_agent_lookup(db, brand="Matco Tools", model="SBUPM246V")
    assert result is not None
    assert result["agent_status"] == "verified"
    assert {p["model"] for p in result["pieces"]} == {
        "SK10X", "SK11X", "SK12X", "SK13X"
    }


def _sentence_page(cards, sentence, total=4):
    card_html = "".join(
        f'<div class="card"><a href="/p/{m}">3/8 DRIVE SOCKET Part No: {m}</a></div>'
        for m in cards
    )
    return (
        f"<html><head><title>{total} PIECE SOCKET SET SOKSET</title></head>"
        f"<body><div class=\"desc\">{sentence}</div>"
        f'<div><h2>Set Details</h2>{card_html}</div></body></html>'
    )


def test_text_makeup_parses_the_manufacturers_sentence():
    # Round 18: the real SBUPM246V contents sentence. Ranges
    # count once per depth named; the inch list counts its
    # sizes; 20 + 3 = 23 against a stated 24 (the adapter is
    # the unparseable single) — inside the slack, so it fires.
    corpus = (
        "Set includes 10mm-19mm standard and deep universal "
        "impact sockets, 3\", 6\" and 12\" impact extensions "
        "and a 0.375\" universal impact adapter."
    )
    groups = agent._text_groups(corpus)
    assert sum(g["count"] for g in groups) == 23
    pieces = [
        {"model": "BUP13M6V", "name": "13MM UNIVERSAL IMPACT SOCKET"},
        {"model": "BXP3V", "name": "0.375 DRIVE 3 IMPACT EXTENSION"},
        {"model": "MT4779B", "name": "IMPACT WRENCH MT4779B"},
    ]
    witnessed = agent._text_makeup_witnesses(
        corpus, pieces, 24,
        product_name="24 PIECE UNIVERSAL IMPACT SOCKET FOAM SET",
    )
    assert witnessed == {"bup13m6v", "bxp3v"}


def test_text_makeup_witnesses_page_only_pieces(db, monkeypatch):
    # Round 18: no driver makeup at all — the page's own
    # sentence witnesses the two page-only pieces (P+M) and
    # the set verifies.
    run = agent._Run(db, brand="Matco Tools", model="SOKSET", upc="")
    url = "https://www.matcotools.com/catalog/product/sokset"
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (_sentence_page(
            ["S10KX", "S11KX"], "Set includes 10mm-13mm metric sockets."
        ), [], [], "rendered"),
    )
    run.tool_open_page({"url": url})
    for model, name in (("S12KX", "12MM SOCKET"), ("S13KX", "13MM SOCKET")):
        run.piece_pages[agent.norm_model(model)] = {
            "found": True, "name": name, "msrp": 9.0, "model": model,
            "image_url": None, "brand": "Matco Tools",
            "drive": None, "size": None,
        }
    out = json.loads(run.tool_submit({"proposal": {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SOKSET",
                    "name": "4 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 4, "pieces": [],
    }}))
    assert out["verdict"] == "verified"
    assert out["confirmed"] == 4


def test_text_makeup_stays_silent_when_it_cannot_account(db, monkeypatch):
    # Control: the sentence accounts for only 2 of the 4
    # stated pieces — outside the slack, so it witnesses
    # nothing and the page-only pieces stay unconfirmed.
    run = agent._Run(db, brand="Matco Tools", model="SOKSET", upc="")
    url = "https://www.matcotools.com/catalog/product/sokset"
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (_sentence_page(
            ["S10KX", "S11KX"], "Set includes 10mm-11mm metric sockets."
        ), [], [], "rendered"),
    )
    run.tool_open_page({"url": url})
    for model, name in (("S12KX", "12MM SOCKET"), ("S13KX", "13MM SOCKET")):
        run.piece_pages[agent.norm_model(model)] = {
            "found": True, "name": name, "msrp": 9.0, "model": model,
            "image_url": None, "brand": "Matco Tools",
            "drive": None, "size": None,
        }
    out = json.loads(run.tool_submit({"proposal": {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SOKSET",
                    "name": "4 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 4, "pieces": [],
    }}))
    assert out["verdict"] == "partial"
    assert out["confirmed"] == 2


def test_text_makeup_ignores_size_prose_outside_the_contents_sentence():
    # Round 19, from the live probe of the real SBUPM246V
    # page: the page text carries size statements everywhere
    # (specs, other products) — round 18's whole-page parse
    # totalled 49 against a stated 24 and stayed silent. Only
    # the window opening at the contents trigger is parsed,
    # and the true sentence never names the sockets: the
    # unnamed range group falls back to the title's keyword.
    corpus = (
        "Fits bolts 4mm - 5mm and 6mm - 15mm ranges in other "
        "kits. Torque range 2, 4 and 6 foot pounds. "
        "Includes sizes: 10mm - 19mm standard and deep "
        "universal, 3\", 6\", and 12\" impact extensions, and "
        "a 0.375\" universal impact adapter. "
    )
    groups = agent._text_groups(corpus, "socket")
    assert sum(g["count"] for g in groups) == 23
    pieces = [
        {"model": "BUP13M6V", "name": "13MM UNIVERSAL IMPACT SOCKET"},
        {"model": "BXP12V", "name": "0.375 DRIVE 12 IMPACT EXTENSION"},
    ]
    witnessed = agent._text_makeup_witnesses(
        corpus, pieces, 24,
        product_name="24 PIECE UNIVERSAL IMPACT SOCKET FOAM SET",
    )
    assert witnessed == {"bup13m6v", "bxp12v"}


def test_text_makeup_judges_each_contents_window_on_its_own():
    # Round 20, from the second live probe: the real page
    # carries several "includes" windows — this set's own
    # statement (23 of 24) plus another product's blurb
    # (a 6mm-15mm range = 20). Pooled they totalled 48 and
    # the gate stayed silent; judged per window, only the
    # true statement accounts for the stated count.
    corpus = (
        "Accessory kit includes 6mm - 15mm sockets. "
        "Includes sizes: 10mm - 19mm standard and deep "
        "universal, 3\", 6\", and 12\" impact extensions, and "
        "a 0.375\" universal impact adapter."
    )
    pieces = [
        {"model": "BUP13M6V", "name": "13MM UNIVERSAL IMPACT SOCKET"},
        {"model": "BXP12V", "name": "0.375 DRIVE 12 IMPACT EXTENSION"},
        {"model": "OTH7M", "name": "7MM SOCKET"},
    ]
    witnessed = agent._text_makeup_witnesses(
        corpus, pieces, 24,
        product_name="24 PIECE UNIVERSAL IMPACT SOCKET FOAM SET",
    )
    assert witnessed == {"bup13m6v", "bxp12v"}


def test_contents_text_survives_a_raw_reload(db, monkeypatch):
    # Round 21: the first load renders (sentence present),
    # a later reload of the same page comes back raw (no
    # sentence). The accumulated text keeps the witness.
    run = agent._Run(db, brand="Matco Tools", model="SOKSET", upc="")
    url = "https://www.matcotools.com/catalog/product/sokset"
    loads = [
        _sentence_page(["S10KX", "S11KX"], "Set includes 10mm-13mm metric sockets."),
        _sentence_page(["S10KX", "S11KX"], "No contents statement here."),
    ]
    calls = {"n": 0}

    def fake_load(u):
        html = loads[min(calls["n"], len(loads) - 1)]
        calls["n"] += 1
        return (html, [], [], "rendered")

    monkeypatch.setattr(agent, "_load_page", fake_load)
    run.tool_open_page({"url": url})
    run.tool_open_page({"url": url})
    for model, name in (("S12KX", "12MM SOCKET"), ("S13KX", "13MM SOCKET")):
        run.piece_pages[agent.norm_model(model)] = {
            "found": True, "name": name, "msrp": 9.0, "model": model,
            "image_url": None, "brand": "Matco Tools",
            "drive": None, "size": None,
        }
    out = json.loads(run.tool_submit({"proposal": {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SOKSET",
                    "name": "4 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 4, "pieces": [],
    }}))
    assert out["verdict"] == "verified"
    assert out["confirmed"] == 4


def test_family_candidates_come_from_a_sibling_and_the_size_list():
    # Round 23, traced run #17: BXP6V confirmed, its 3" and
    # 12" siblings never surfaced — no numbering run of 3+
    # names them. One sibling + the sentence's size list does.
    corpus = (
        "Set includes sizes: 10mm - 19mm standard and deep "
        'universal, 3", 6", and 12" impact extensions, and '
        '0.375" universal impact adapter'
    )
    confirmed = [
        {"model": "BXP6V", "name": '6" EXTENSION'},
        {"model": "BUP10M6V", "name": "10MM SOCKET"},
    ]
    candidates = agent._family_candidates(confirmed, corpus)
    assert candidates == ["BXP3V", "BXP12V"]


def test_piece_page_falls_back_to_the_title_when_no_structured_data(monkeypatch):
    # Round 24, from the 106TMUA trace: shop.snapon.com
    # exposes no structured product data — grounded parses
    # title + text but returns zero candidates, so every
    # piece page read as not-found. The title's own
    # 'Name | MODEL | Store' statement is the page's
    # product fact and builds the candidate.
    monkeypatch.setattr(
        agent.grounded, "fetch_product_page",
        lambda url: {
            "candidates": [],
            "title": '1/4" Drive 12-Point SAE 9/16" Flank Drive Shallow Universal Socket | TMU181A | Snap-on Store',
            "text": '... Price $63.00 ...',
        },
    )
    page = agent._piece_page("https://shop.snapon.com/product/x/TMU181A")
    assert len(page["candidates"]) == 1
    candidate = page["candidates"][0]
    assert candidate["model"] == "TMU181A"
    assert candidate["msrp"] == 63.00
    assert "9/16" in candidate["name"]


def test_piece_size_reads_sae_fractions_not_the_drive():
    # Round 24: '1/4" Drive ... 9/16" ...' — the size is
    # the largest fraction, not the drive's numerator.
    piece = {"model": "", "name": '1/4" Drive 12-Point SAE 9/16" Flank Drive Shallow Universal Socket'}
    assert agent.referee._piece_size(piece) == 0.5625
    metric = {"model": "", "name": "19MM DEEP SOCKET"}
    assert agent.referee._piece_size(metric) == 19.0


def test_auto_hunt_opens_no_evidence_pieces(db, monkeypatch):
    # Round 25, the 106TMUA shape: the driver names a piece
    # it read in a catalog document — no evidence anywhere
    # in the run. The SYSTEM HUNT opens its page like the
    # data-only hunt; the second submit's makeup witnesses
    # it (P+M) and the set verifies.
    from app.modules.billing import ai_service

    monkeypatch.setattr(ai_service, "ai_configured", lambda db: True)
    url = "https://www.matcotools.com/catalog/product/sbupm246v"
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (_cards_page(["P100", "P200"], total=3), [], [], "rendered"),
    )
    monkeypatch.setattr(
        ai_service, "web_search",
        lambda db, subject, max_results=8: [
            {"url": "https://www.matcotools.com/p/P300", "title": "SOCKET P300"}
        ],
    )
    monkeypatch.setattr(
        agent, "_piece_page",
        lambda u: {"candidates": [{
            "model": "P300", "name": "SOCKET P300", "msrp": 9.0,
            "image": None, "brand": "Matco Tools", "size": None,
        }]},
    )
    base = {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "3 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 3,
        "pieces": [{"model": "P300", "name": "SOCKET P300"}],
    }
    with_makeup = dict(
        base, makeup=[{"type": "sockets", "size_from": 100, "size_to": 300, "qty": 3}]
    )
    turns = [
        [("open_page", {"url": url})],
        [("submit", {"proposal": base})],
        [("submit", {"proposal": with_makeup})],
    ]
    monkeypatch.setattr(ai_service, "run_agent_turn", _script(turns))
    result = agent.run_agent_lookup(db, brand="Matco Tools", model="SBUPM246V")
    assert result is not None
    assert result["agent_status"] == "verified"
    assert len(result["pieces"]) == 3


def test_piece_sizes_include_the_name_size_for_sae_codes():
    # Round 25: TMU181A's model digits are a code (181);
    # its name states the real size as a fraction.
    sizes = agent.referee._piece_sizes(
        {"model": "TMU181A", "name": '1/4" Drive 9/16" Shallow Universal Socket'}
    )
    assert 0.5625 in sizes and 0.25 in sizes


def test_not_found_cannot_erase_a_judged_partial(db, monkeypatch):
    # Round 26, 106TMUA trace #3: a partial was judged, the
    # driver wandered and submitted not_found — the run
    # reported the product missing. A judged found verdict
    # stands; the not_found is refused with the standing
    # verdict handed back.
    run = agent._Run(db, brand="Snap-on", model="106TMUA", upc="")
    run.best = (
        {"status": "found"},
        {"status": "partial", "confirmed": [{"model": "TMU81B"}]},
    )
    out = json.loads(run.tool_submit({"proposal": {"status": "not_found"}}))
    assert out["verdict"] == "partial"
    assert out["confirmed"] == 1
    assert run.verdict is None or run.verdict.get("status") != "not_found"
    # With nothing judged yet, not_found works as before.
    fresh = agent._Run(db, brand="Snap-on", model="ZZZZ9", upc="")
    out = json.loads(fresh.tool_submit({"proposal": {"status": "not_found"}}))
    assert out["verdict"] == "not_found"


def test_oversized_mixed_array_cannot_confirm_its_extras(db, monkeypatch):
    # Round 27, the SETW3B bake-off failure: the product page
    # carries a 10-product bundle (the true pieces plus
    # sunglasses, impact wrenches, fellow sets) that OVERLAPS
    # the visible contents cards. Round 15 stamped the whole
    # bundle strong-D and the extras confirmed in all three
    # runs. An array bigger than the set now witnesses per
    # product — extras fall to weak d and never confirm.
    from app.modules.billing import ai_service

    monkeypatch.setattr(ai_service, "ai_configured", lambda db: True)
    url = "https://www.matcotools.com/catalog/product/SETW3B"

    def _prod(code, name, price):
        return {"modelCode": code, "displayName": name,
                "productPrice": {"minListPrice": price}}

    contents_rec = {
        "url": "https://www.matcotools.com/arc/getProductsData",
        "status": 200, "arrays": [],
        "data": {"payLoad": {"products": [
            _prod("P100", "TORQUE WRENCH P100", 50.0),
            _prod("P200", "TORQUE WRENCH P200", 60.0),
            _prod("P300", "TORQUE WRENCH P300", 70.0),
        ]}},
    }
    bundle_rec = {
        "url": "https://www.matcotools.com/arc/getProductsList",
        "status": 200, "arrays": [],
        "data": {"payLoad": {"products": [
            _prod("P100", "TORQUE WRENCH P100", 50.0),
            _prod("P200", "TORQUE WRENCH P200", 60.0),
            _prod("P300", "TORQUE WRENCH P300", 70.0),
            _prod("GLS999", "BULLEY BAIT SUNGLASSES", 20.0),
            _prod("MT9999", "IMPACT WRENCH MT9999", 99.0),
        ]}},
    }
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (
            _cards_page(["P100", "P200", "P300"], total=3),
            [], [contents_rec, bundle_rec], "rendered",
        ),
    )
    proposal = {
        "status": "found",
        "product": {"brand": "Matco Tools", "model": "SETW3B",
                    "name": "3 PIECE TORQUE WRENCH SET"},
        "is_set": True, "stated_piece_count": 3, "pieces": [],
    }
    turns = [
        [("open_page", {"url": url})],
        [("submit", {"proposal": proposal})],
    ]
    monkeypatch.setattr(ai_service, "run_agent_turn", _script(turns))
    result = agent.run_agent_lookup(db, brand="Matco Tools", model="SETW3B")
    assert result is not None
    assert result["agent_status"] == "verified"
    models = {p["model"] for p in result["pieces"]}
    assert models == {"P100", "P200", "P300"}


def test_hunt_falls_back_to_the_sibling_url(db, monkeypatch):
    # Round 28, traced run #19: the exact-model search for
    # two true pieces returned a catalog PDF and a junk
    # search page — no URL carrying the model — and the
    # hunt died there, even though the piece's page lives
    # at the obvious sibling of the set's own URL. When
    # search cannot surface the page, the hunt derives the
    # sibling from the target page's own path.
    run = agent._Run(db, brand="Matco Tools", model="SBUPM246V", upc="")
    target = (
        "https://www.matcotools.com/catalog/product/sbupm246v/"
        "24-piece-3-8-drive-adv-universal-impact-socket-foam-set"
    )
    assert run._sibling_url(target, "BUP13M6V") == (
        "https://www.matcotools.com/catalog/product/bup13m6v/"
    )
    monkeypatch.setattr(
        run, "tool_site_search",
        lambda args: json.dumps(
            [{"url": "https://cdn.example/2016_MatcoCatalog.pdf"}]
        ),
    )
    opened = []

    def fake_open_piece(args):
        opened.append(args["url"])
        found = args["url"].rstrip("/").endswith("bup13m6v")
        return json.dumps({"found": found, "piece": "bup13m6v"})

    monkeypatch.setattr(run, "tool_open_piece", fake_open_piece)
    hunted = run.hunt_models(["BUP13M6V"], "matcotools.com", target)
    assert hunted == ["BUP13M6V"]
    assert opened[-1] == "https://www.matcotools.com/catalog/product/bup13m6v/"


_SNAPON_SET_PAGE = (
    "<html><head><title>12 pc 3/8\" Drive Socket Set | 212FSMY | "
    "Snap-on Store</title></head><body><h1>12 pc socket set</h1>"
    "</body></html>"
)

_SNAPON_MEMBERS_PAGE = """
<html><head><title>Snap-on Store</title></head><body><ul>
<li class="sets-members-item"><a href="/product/supplemental/x/FSM81"><div class="product-for-list"><div class="image"><img src="https://snap-on-products-hr.imgix.net/FSM81.jpg?w=180&amp;h=180"></div><div class="text"><h3><span>3/8" Drive 6-Point Metric 8 mm Shallow Socket</span></h3><div class="sku-price-container"><p class="item-sku">FSM81</p><p class="item-price">$22.40</p></div></div></div></a></li>
<li class="sets-members-item"><a href="/product/supplemental/x/FSM91"><div class="product-for-list"><div class="image"><img src="https://snap-on-products-hr.imgix.net/FSM91.jpg?w=180&amp;h=180"></div><div class="text"><h3><span>3/8" Drive 6-Point Metric 9 mm Shallow Socket</span></h3><div class="sku-price-container"><p class="item-sku">FSM91</p><p class="item-price">$22.40</p></div></div></div></a></li>
</ul></body></html>
"""


def test_collect_members_confirms_the_manufacturers_list(db, monkeypatch):
    # Round 29: the Snap-on SET MEMBERS page is the set's
    # own contents list. collect_members reads it in code;
    # the members join the assembly and confirm as contents
    # (class C) — no piece pages, no driver transcription.
    run = agent._Run(db, brand="Snap-on", model="212FSMY", upc="")
    pages = {
        "https://shop.snapon.com/product/212FSMY": _SNAPON_SET_PAGE,
        "https://shop.snapon.com/product-members/members/212FSMY": (
            _SNAPON_MEMBERS_PAGE
        ),
    }
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (pages[u], [], [], "rendered"),
    )
    run.tool_open_page({"url": "https://shop.snapon.com/product/212FSMY"})
    out = json.loads(run.tool_collect_members({}))
    assert out["members_found"] == 2
    verdict = json.loads(run.tool_submit({"proposal": {
        "status": "found",
        "product": {"brand": "Snap-on", "model": "212FSMY",
                    "name": "12 pc 3/8\" Drive Socket Set"},
        "is_set": True, "stated_piece_count": 12, "pieces": [],
    }}))
    # Two of twelve confirmed from the members list alone;
    # the run stays honestly partial on the count.
    assert verdict["confirmed"] == 2
    assert verdict["verdict"] == "partial"


def test_mirror_piece_page_witnesses_nothing(db, monkeypatch):
    # Round 29, from the 106TMUA traces: a piece "confirmed"
    # through the Vietnam mirror of the Snap-on store,
    # priced in VND. A piece page witnesses (P) only from
    # the brand's own ground — the domain of the pages this
    # run opened for the product, or the recipe's domains.
    run = agent._Run(db, brand="Snap-on", model="106TMUA", upc="")
    monkeypatch.setattr(
        agent, "_load_page",
        lambda u: (
            "<html><head><title>6 pc Universal Socket Set | 106TMUA | "
            "Snap-on Store</title></head><body></body></html>",
            [], [], "rendered",
        ),
    )
    run.tool_open_page({"url": "https://shop.snapon.com/product/106TMUA"})
    run.piece_pages["tmu81b"] = {
        "found": True, "url": "https://www.snapon.com.vn/product/TMU81B",
        "model": "TMU81B", "name": "1/4\" DRIVE UNIVERSAL SOCKET 1/4",
        "msrp": 100.0, "image_url": None, "brand": "Snap-on",
        "drive": None, "size": None,
    }
    run.piece_pages["tmu181a"] = {
        "found": True, "url": "https://shop.snapon.com/product/TMU181A",
        "model": "TMU181A", "name": "1/4\" DRIVE UNIVERSAL SOCKET 9/16",
        "msrp": 63.0, "image_url": None, "brand": "Snap-on",
        "drive": None, "size": None,
    }
    out = json.loads(run.tool_submit({"proposal": {
        "status": "found",
        "product": {"brand": "Snap-on", "model": "106TMUA",
                    "name": "6 pc Universal Socket Set"},
        "is_set": True, "stated_piece_count": 6,
        "makeup": [{"type": "socket", "size_from": "1/4",
                    "size_to": "9/16", "qty": 6}],
        "pieces": [
            {"model": "TMU81B", "name": "1/4\" DRIVE UNIVERSAL SOCKET 1/4"},
            {"model": "TMU181A", "name": "1/4\" DRIVE UNIVERSAL SOCKET 9/16"},
        ],
    }}))
    # The official-store piece confirms on makeup + its own
    # page; the mirror piece holds makeup alone and does not.
    assert out["confirmed"] == 1
    assert any(u["model"] == "TMU81B" for u in out["unconfirmed"])
