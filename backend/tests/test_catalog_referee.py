"""Rebuild Phase 2 — the referee, tested on the incident.

The fixtures are the SBUPM246V case itself (2026-11-20):
the contaminated list the old pipeline certified (12 real
pieces + 6 Similar-Products impact wrenches), the hand-
verified true 24, and a 23-of-24 near miss. The referee must
reject the first, verify the second, and name the gap in the
third — in plain code, with no AI anywhere near the verdict.
"""

from app.modules.catalog import referee

_PRICES = {
    "BUP10M6V": 31.95, "BUP11M6V": 35.95, "BUP12M6V": 31.95,
    "BUP13M6V": 31.95, "BUP14M6V": 32.95, "BUP15M6V": 31.95,
    "BUP16M6V": 32.95, "BUP17M6V": 31.95, "BUP18M6V": 31.95,
    "BUP19M6V": 35.95,
    "BDUP10M6V": 34.95, "BDUP11M6V": 34.95, "BDUP12M6V": 34.95,
    "BDUP13M6V": 34.95, "BDUP14M6V": 34.95, "BDUP15M6V": 34.95,
    "BDUP16M6V": 37.95, "BDUP17M6V": 37.95, "BDUP18M6V": 37.95,
    "BDUP19M6V": 37.95,
    "BXP3V": 13.95, "BXP6V": 20.95, "BXP12V": 34.95, "BUP2BV": 34.95,
}

_NAMES = {}
for _model in _PRICES:
    if _model.startswith("BDUP"):
        _NAMES[_model] = f"{_model[4:-3]}MM DEEP UNIVERSAL IMPACT SOCKET"
    elif _model.startswith("BXP"):
        _NAMES[_model] = "EXTENSION BAR"
    elif _model == "BUP2BV":
        _NAMES[_model] = "ADAPTER"
    else:
        _NAMES[_model] = f"{_model[3:-3]}MM UNIVERSAL IMPACT SOCKET"

_MAKEUP = [
    {"type": "standard sockets", "size_from": 10, "size_to": 19, "qty": 10},
    {"type": "deep sockets", "size_from": 10, "size_to": 19, "qty": 10},
    {"type": "extensions", "size_from": None, "size_to": None, "qty": 3},
    {"type": "adapter", "size_from": None, "size_to": None, "qty": 1},
]


def _piece(model, msrp=None):
    return {
        "model": model,
        "name": _NAMES.get(model, model),
        "msrp": _PRICES.get(model, 499.95) if msrp is None else msrp,
        "image_url": None,
        "qty": 1,
        "source": "set_contents",
        "evidence": [{"id": "ev1", "quote": model}],
    }


def _pages(models, drive="3/8"):
    return {
        referee.norm_model(m): {
            "found": True,
            "msrp": _PRICES.get(m),
            "image_url": None,
            "brand": "Matco Tools",
            "drive": drive,
        }
        for m in models
    }


def _proposal(pieces):
    return {
        "product": {
            "brand": "Matco Tools",
            "model": "SBUPM246V",
            "name": "24-Piece 3/8 Drive ADV Universal Impact Socket Set",
            "size": "3/8 in drive",
            "msrp": 499.95,
        },
        "is_set": True,
        "stated_piece_count": 24,
        "makeup": _MAKEUP,
        "pieces": pieces,
    }


def test_evidence_stated_count_forces_set_treatment():
    # The 2026-11-20 live failure: the agent proposed a
    # 10-piece set as a bare product (no is_set, no stated
    # count, no pieces) and the referee verified the fields.
    # When the run's own pages stated the count, the proposal
    # is judged as that set whatever it claims.
    proposal = {
        "product": {
            "brand": "Mac Tools",
            "model": "SMDM106TR",
            "name": "Socket Set",
            "msrp": 100.0,
        },
        "is_set": False,
        "pieces": [],
    }
    verdict = referee.judge(proposal, evidence_stated_count=10)
    assert verdict["status"] == "partial"
    assert any("0 of 10 pieces confirmed" in gap for gap in verdict["gaps"])
    # And with no evidence count, a bare product still verifies
    # on its fields alone — the rule only binds what the
    # evidence itself stated.
    verdict = referee.judge(proposal)
    assert verdict["status"] == "verified"


def test_the_true_24_verify():
    pieces = [_piece(m) for m in _PRICES]
    verdict = referee.judge(
        _proposal(pieces), piece_pages=_pages(list(_PRICES))
    )
    assert verdict["status"] == "verified"
    assert len(verdict["confirmed"]) == 24
    assert verdict["gaps"] == []
    total = sum(p["msrp"] for p in verdict["confirmed"])
    assert round(total, 2) == 795.80


def test_the_contaminated_list_is_rejected_with_named_gaps():
    real = [
        "BUP11M6V", "BUP12M6V", "BUP14M6V", "BUP16M6V", "BUP19M6V",
        "BDUP10M6V", "BDUP11M6V", "BDUP12M6V", "BDUP14M6V",
        "BDUP16M6V", "BDUP19M6V", "BXP6V",
    ]
    junk = ["MT4779M", "MT4779B", "MT4779G", "MT4779P", "MT4779SG", "MT4765G"]
    pieces = [_piece(m) for m in real + junk]
    pages = _pages(real)
    for model in junk:
        pages[referee.norm_model(model)] = {
            "found": True,
            "msrp": 499.95,
            "image_url": None,
            "brand": "Matco Tools",
            "drive": "1/2",
        }
    verdict = referee.judge(
        _proposal(pieces),
        cross_sell_models=set(junk),
        contents_models=set(real),
        piece_pages=pages,
    )
    assert verdict["status"] == "partial"
    dropped = {d["model"] for d in verdict["dropped"]}
    assert dropped == set(junk)
    assert len(verdict["confirmed"]) == 12
    gap_text = " ".join(verdict["gaps"])
    assert "12 of 24" in gap_text
    # The makeup gaps name the exact missing sizes.
    assert "13, 15, 17, 18" in gap_text


def test_23_of_24_is_partial_and_names_the_adapter():
    models = [m for m in _PRICES if m != "BUP2BV"]
    verdict = referee.judge(
        _proposal([_piece(m) for m in models]),
        piece_pages=_pages(models),
    )
    assert verdict["status"] == "partial"
    assert len(verdict["confirmed"]) == 23
    assert any("adapter" in gap for gap in verdict["gaps"])


def test_makeup_that_does_not_add_up_is_ignored_not_enforced():
    proposal = _proposal([_piece(m) for m in _PRICES])
    proposal["makeup"] = [
        {"type": "standard sockets", "size_from": 10, "size_to": 19, "qty": 9},
        {"type": "deep sockets", "size_from": 10, "size_to": 19, "qty": 10},
        {"type": "extensions", "size_from": None, "size_to": None, "qty": 3},
        {"type": "adapter", "size_from": None, "size_to": None, "qty": 1},
    ]
    verdict = referee.judge(proposal, piece_pages=_pages(list(_PRICES)))
    assert verdict["makeup_applied"] is False
    assert any("makeup ignored" in w for w in verdict["warnings"])
    # The pure count check still verifies the set.
    assert verdict["status"] == "verified"


def test_a_piece_with_no_evidence_is_never_confirmed():
    pieces = [_piece(m) for m in _PRICES]
    pieces[0]["evidence"] = []
    verdict = referee.judge(
        _proposal(pieces), piece_pages=_pages(list(_PRICES))
    )
    assert verdict["status"] == "partial"
    assert len(verdict["confirmed"]) == 23
    assert verdict["unconfirmed"][0]["model"] == "BUP10M6V"


def test_foreign_language_product_never_verifies():
    # Ryan's live test, 2026-11-20: a Mac set recorded
    # entirely in Japanese from a foreign mirror.
    proposal = {
        "product": {
            "brand": "MAC TOOLS（マックツールズ）",
            "model": "SMM12SBRPT",
            "name": "12Pc. スプラインソケット セット",
            "msrp": 100.0,
        },
        "is_set": False,
        "pieces": [],
    }
    verdict = referee.judge(proposal)
    assert verdict["status"] == "partial"
    assert any("not in English" in gap for gap in verdict["gaps"])


def test_contaminated_piece_name_is_dropped():
    pieces = [_piece(m) for m in _PRICES]
    pieces[0]["name"] = "9mm 6Pt. メトリック"
    verdict = referee.judge(
        _proposal(pieces), piece_pages=_pages(list(_PRICES))
    )
    assert verdict["status"] == "partial"
    dropped_models = {d["model"] for d in verdict["dropped"]}
    assert pieces[0]["model"] in dropped_models


def _membership_proposal(pieces):
    return {
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "24 PIECE SOCKET SET"},
        "is_set": True,
        "stated_piece_count": 2,
        "pieces": pieces,
    }


def _ev():
    return [{"id": "S1", "quote": "q"}]


def test_membership_data_only_piece_is_unconfirmed():
    # Round 10, from the live traced runs: a piece seen only
    # in the page's data does not confirm on data alone.
    # Round 15 splits the data witness: D is an array that
    # overlaps the visible contents (the set's own contents
    # data — it DOES confirm); d is any other array on the
    # page (related-products data — it does not).
    verdict = referee.judge(
        _membership_proposal([
            {"model": "P1", "name": "SOCKET P1", "evidence": _ev()},
            {"model": "MT4779B", "name": "IMPACT WRENCH", "evidence": _ev()},
        ]),
        membership={"p1": {"C"}, "mt4779b": {"d"}},
    )
    assert [p["model"] for p in verdict["confirmed"]] == ["P1"]
    assert verdict["unconfirmed"][0]["model"] == "MT4779B"
    assert "membership" in verdict["unconfirmed"][0]["reason"]


def test_membership_contents_data_alone_confirms():
    # The set's own contents data (D) is a membership
    # statement by the manufacturer's page itself.
    verdict = referee.judge(
        _membership_proposal([
            {"model": "P1", "name": "SOCKET P1", "evidence": _ev()},
            {"model": "P2", "name": "SOCKET P2", "evidence": _ev()},
        ]),
        membership={"p1": {"D"}, "p2": {"C"}},
    )
    assert verdict["status"] == "verified"


def test_membership_weak_data_plus_page_never_confirms():
    # Traced run #10 (round 15): six MT4779* impact wrenches
    # rode the target page's related-products data (d) and
    # the system hunt opened their pages (P) — d+P confirmed
    # them as pieces of a socket set. That channel is closed:
    # weak data plus an opened page is not membership.
    verdict = referee.judge(
        _membership_proposal([
            {"model": "P1", "name": "SOCKET P1", "evidence": _ev()},
            {"model": "MT4779B", "name": "IMPACT WRENCH", "evidence": _ev()},
        ]),
        membership={"p1": {"C"}, "mt4779b": {"d", "P"}},
    )
    assert [p["model"] for p in verdict["confirmed"]] == ["P1"]
    assert verdict["unconfirmed"][0]["model"] == "MT4779B"


def test_membership_two_witnesses_confirm():
    verdict = referee.judge(
        _membership_proposal([
            {"model": "P1", "name": "SOCKET P1", "evidence": _ev()},
            {"model": "P2", "name": "SOCKET P2", "evidence": _ev()},
        ]),
        membership={"p1": {"D", "P"}, "p2": {"C"}},
    )
    assert verdict["status"] == "verified"
    assert len(verdict["confirmed"]) == 2


def test_membership_makeup_is_a_witness_only_when_it_sums():
    proposal = _membership_proposal([
        {"model": "P1", "name": "SOCKET P1", "evidence": _ev()},
        {"model": "P2", "name": "SOCKET P2", "evidence": _ev()},
    ])
    proposal["makeup"] = [{"type": "socket", "qty": 2}]
    verdict = referee.judge(
        proposal, membership={"p1": {"P"}, "p2": {"C"}}
    )
    assert verdict["status"] == "verified"
    # A makeup that does not sum to the stated count cannot
    # arbitrate membership.
    proposal["makeup"] = [{"type": "socket", "qty": 5}]
    verdict = referee.judge(
        proposal, membership={"p1": {"P"}, "p2": {"C"}}
    )
    assert [p["model"] for p in verdict["confirmed"]] == ["P2"]


def test_a_set_is_not_a_piece():
    # Round 13, from traced run #8: SAUPM306V and SETW3B —
    # other sets riding the target page's related data —
    # were hunted, page-opened (D+P) and confirmed as pieces
    # of SBUPM246V. A candidate whose name announces a
    # multi-piece set is dropped unless the visible contents
    # list itself carries it.
    proposal = _membership_proposal([
        {"model": "P1", "name": "SOCKET P1", "evidence": _ev()},
        {"model": "SAUPM306V", "name": "30 PIECE SOCKET SET", "evidence": _ev()},
    ])
    verdict = referee.judge(
        proposal, membership={"p1": {"C"}, "saupm306v": {"D", "P"}}
    )
    assert [p["model"] for p in verdict["confirmed"]] == ["P1"]
    assert verdict["dropped"][0]["model"] == "SAUPM306V"
    # The sub-set pardon: carried by the contents list (C),
    # a set-named line item is a genuine component.
    verdict = referee.judge(
        proposal, membership={"p1": {"C"}, "saupm306v": {"C"}}
    )
    assert len(verdict["confirmed"]) == 2


def test_makeup_sizes_written_as_strings_do_not_crash():
    # Round 16, traced run #11: the driver wrote the makeup
    # sizes as "10mm" strings and _matches_group's bare
    # float() raised ValueError — the submit died, the loop
    # swallowed it as a tool error, and the whole run
    # returned nothing. Sizes parse tolerantly now (units
    # and fractions included), and the M witness still works.
    proposal = _membership_proposal([
        {"model": "P100", "name": "SOCKET P100", "evidence": _ev()},
        {"model": "P200", "name": "SOCKET P200", "evidence": _ev()},
    ])
    proposal["makeup"] = [
        {"type": "sockets", "size_from": "100mm", "size_to": "200mm", "qty": "2"}
    ]
    verdict = referee.judge(proposal, membership={"p100": {"P"}, "p200": {"C"}})
    assert verdict["status"] == "verified"
    assert referee._num("3/8\"") == 0.375
    assert referee._num("10mm") == 10.0
    assert referee._num("ten") is None


def test_makeup_witness_is_guarded_against_variants():
    # Round 22, traced run #16: variant SKUs and an impact
    # wrench confirmed on makeup fits. The referee now
    # guards M itself: contents-witnessed pieces set the
    # family template; a foreign-suffix variant loses M,
    # a slot claimed twice goes to the predicted SKU, and
    # M no longer pairs with weak related data (d).
    pieces = [
        {"model": "BUP10M6V", "name": "10MM SOCKET", "evidence": _ev()},
        {"model": "BUP11M6V", "name": "11MM SOCKET", "evidence": _ev()},
        {"model": "BUP12M6V", "name": "12MM SOCKET", "evidence": _ev()},
        {"model": "BUP13M6V", "name": "13MM SOCKET", "evidence": _ev()},
        {"model": "BUP13M6ZZ", "name": "13MM SOCKET", "evidence": _ev()},
        {"model": "BUP15M6V", "name": "15MM SOCKET", "evidence": _ev()},
        {"model": "BUPE15M6V", "name": "15MM SOCKET", "evidence": _ev()},
    ]
    proposal = {
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "7 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 7, "pieces": pieces,
        "makeup": [{"type": "socket", "size_from": 10, "size_to": 19, "qty": 7}],
    }
    membership = {
        "bup10m6v": {"C"}, "bup11m6v": {"C"}, "bup12m6v": {"D"},
        "bup13m6v": {"P"}, "bup13m6zz": {"P"}, "bup15m6v": {"P"},
        "bupe15m6v": {"P"},
    }
    verdict = referee.judge(proposal, membership=membership)
    confirmed = {p["model"] for p in verdict["confirmed"]}
    assert confirmed == {
        "BUP10M6V", "BUP11M6V", "BUP12M6V", "BUP13M6V", "BUP15M6V"
    }
    unconfirmed = {u["model"] for u in verdict["unconfirmed"]}
    assert unconfirmed == {"BUP13M6ZZ", "BUPE15M6V"}


def test_catch_all_makeup_group_witnesses_nothing():
    # Round 22: a makeup group with no keyword and no size
    # bounds matches everything, so it witnesses nothing —
    # an unrelated wrench on weak data stays unconfirmed.
    proposal = {
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "2 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 2,
        "pieces": [
            {"model": "BUP10M6V", "name": "10MM SOCKET", "evidence": _ev()},
            {"model": "MT4779M", "name": "IMPACT WRENCH", "evidence": _ev()},
        ],
        "makeup": [{"type": "pieces", "qty": 2}],
    }
    membership = {"bup10m6v": {"C"}, "mt4779m": {"d"}}
    verdict = referee.judge(proposal, membership=membership)
    assert {p["model"] for p in verdict["confirmed"]} == {"BUP10M6V"}


def test_boundless_kind_group_cannot_witness_a_sized_piece():
    # Round 28, traced run #20: the driver's makeup lumped
    # the extensions into one boundless group ("impact
    # extension x4" — the set holds 3 extensions and an
    # adapter), and that group witnessed BXP2V, a 2"
    # extension the set does not contain, on makeup + its
    # hunted page. Inside a size-aware makeup a kind-only
    # group asserts nothing about which sizes belong.
    proposal = {
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "5 PIECE SET"},
        "is_set": True, "stated_piece_count": 5,
        "pieces": [
            {"model": "SOK10X", "name": "10MM SOCKET", "evidence": _ev()},
            {"model": "BXP3V", "name": "EXTENSION BAR", "evidence": _ev()},
            {"model": "BXP6V", "name": "EXTENSION BAR", "evidence": _ev()},
            {"model": "BXP12V", "name": "EXTENSION BAR", "evidence": _ev()},
            {"model": "BXP2V", "name": "EXTENSION BAR", "evidence": _ev()},
        ],
        "makeup": [
            {"type": "socket", "size_from": 10, "size_to": 19, "qty": 1},
            {"type": "impact extension", "qty": 4},
        ],
    }
    membership = {
        "sok10x": {"C"}, "bxp3v": {"C"}, "bxp6v": {"C"},
        "bxp12v": {"C"}, "bxp2v": {"P"},
    }
    verdict = referee.judge(proposal, membership=membership)
    confirmed = {p["model"] for p in verdict["confirmed"]}
    assert "BXP2V" not in confirmed
    assert confirmed == {"SOK10X", "BXP3V", "BXP6V", "BXP12V"}


def test_slot_rivals_without_a_template_use_family_support():
    # Round 28, traced run #20: BUP15M6V and its variant
    # BUPE15M6V both held only makeup + opened pages, and
    # too few contents-witnessed sizes existed to form the
    # family template, so the round-22 slot competition
    # named no winner and both confirmed. The fallback:
    # the family the contents data itself vouches for
    # (BUP, twice) wins the slot over a family it never
    # mentions (BUPE, zero).
    pieces = [
        {"model": "BUP10M6V", "name": "10MM SOCKET", "evidence": _ev()},
        {"model": "BUP11M6V", "name": "11MM SOCKET", "evidence": _ev()},
        {"model": "BUP15M6V", "name": "15MM SOCKET", "evidence": _ev()},
        {"model": "BUPE15M6V", "name": "15MM SOCKET", "evidence": _ev()},
    ]
    proposal = {
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "4 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 4, "pieces": pieces,
        "makeup": [{"type": "socket", "size_from": 10, "size_to": 19, "qty": 4}],
    }
    membership = {
        "bup10m6v": {"D"}, "bup11m6v": {"C"},
        "bup15m6v": {"P"}, "bupe15m6v": {"P"},
    }
    verdict = referee.judge(proposal, membership=membership)
    confirmed = {p["model"] for p in verdict["confirmed"]}
    assert confirmed == {"BUP10M6V", "BUP11M6V", "BUP15M6V"}
    assert {u["model"] for u in verdict["unconfirmed"]} == {"BUPE15M6V"}


def test_makeup_shortfall_is_advisory_when_the_list_verifies():
    # Round 28, the SETW3B trace: exactly the 3 true
    # wrenches, contents-witnessed and count-exact, were
    # stamped partial because the driver had built two
    # makeup size groups out of the wrenches' torque
    # numbers and the confirmed pieces did not fill them.
    # The makeup is the driver's own reading; when the
    # witnessed list verifies, its shortfalls are notes.
    proposal = {
        "product": {"brand": "Matco Tools", "model": "SETW3B",
                    "name": "3 PIECE ELECTRONIC TORQUE WRENCH SET"},
        "is_set": True, "stated_piece_count": 3,
        "pieces": [
            {"model": "ETWA20FKBB", "name": "ELECTRONIC TORQUE WRENCH", "evidence": _ev()},
            {"model": "ETWB100FKBB", "name": "ELECTRONIC TORQUE WRENCH", "evidence": _ev()},
            {"model": "ETWC300FKBB", "name": "ELECTRONIC TORQUE WRENCH", "evidence": _ev()},
        ],
        "makeup": [
            {"type": "electronic torque wrench", "size_from": 10, "size_to": 10, "qty": 1},
            {"type": "electronic torque wrench", "size_from": 30, "size_to": 30, "qty": 1},
            {"type": "electronic torque wrench", "qty": 1},
        ],
    }
    membership = {
        "etwa20fkbb": {"C"}, "etwb100fkbb": {"C"}, "etwc300fkbb": {"C"},
    }
    verdict = referee.judge(proposal, membership=membership)
    assert verdict["status"] == "verified"
    assert len(verdict["confirmed"]) == 3
    assert verdict["gaps"] == []
    assert any("makeup note" in w for w in verdict["warnings"])


def test_a_lone_size_bound_is_enforced():
    # Round 28: a group carrying only size_to had the
    # bound silently ignored before — a 27mm socket fit a
    # "up to 19" group on the kind word alone.
    proposal = {
        "product": {"brand": "Matco Tools", "model": "SBUPM246V",
                    "name": "2 PIECE SOCKET SET"},
        "is_set": True, "stated_piece_count": 2,
        "pieces": [
            {"model": "SOK10X", "name": "10MM SOCKET", "evidence": _ev()},
            {"model": "SOK27X", "name": "27MM SOCKET", "evidence": _ev()},
        ],
        "makeup": [{"type": "socket", "size_to": 19, "qty": 2}],
    }
    membership = {"sok10x": {"C"}, "sok27x": {"P"}}
    verdict = referee.judge(proposal, membership=membership)
    assert {p["model"] for p in verdict["confirmed"]} == {"SOK10X"}


# --- Round 30: the SMM12SBRPT trace (2026-11-21) --------
# One run, three defects: the manufacturer's page stated
# 15 for a 12-piece set (its card count includes the rail
# and add-ons); the set's socket RAIL (SRMS12MMPT, a bare
# contents token) confirmed as the 12th piece; and the
# true 9mm socket was dropped as "different brand"
# because its own page prints the brand "MacTools" while
# its siblings print "Mac Tools".

_SMM_SOCKETS = [
    "M5SMMRPT", "M5.5SMMRPT", "M6SMMRPT", "M7SMMRPT",
    "M8SMMRPT", "M9SMMRPT", "M10SMMRPT", "M11SMMRPT",
    "M12SMMRPT", "M13SMMRPT", "M14SMMRPT", "M15SMMRPT",
]


def _smm_piece(model, name='1/4" Drive, Spline Socket', msrp=13.99):
    return {
        "model": model,
        "name": name,
        "msrp": msrp,
        "image_url": None,
        "qty": 1,
        "evidence": [{"id": "ev1", "quote": model}],
    }


def _smm_proposal(pieces):
    return {
        "product": {
            "brand": "Mac Tools",
            "model": "SMM12SBRPT",
            "name": '12 Pc. 12Pt. 1/4"Dr. Metric Spline Socket Set',
            "size": '1/4" drive',
            "msrp": 159.99,
        },
        "is_set": True,
        "stated_piece_count": 15,
        "pieces": pieces,
    }


def _smm_membership(models):
    return {referee.norm_model(m): {"C"} for m in models}


def test_brand_spacing_is_not_a_different_brand():
    pieces = [_smm_piece("M9SMMRPT")]
    pages = {
        referee.norm_model("M9SMMRPT"): {
            "found": True,
            "msrp": 13.99,
            "image_url": None,
            "brand": "MacTools",
            "drive": '1/4"',
        }
    }
    proposal = _smm_proposal(pieces)
    proposal["stated_piece_count"] = 12
    verdict = referee.judge(
        proposal,
        piece_pages=pages,
        membership=_smm_membership(["M9SMMRPT"]),
    )
    assert not any(
        d["reason"] == "different brand" for d in verdict["dropped"]
    )
    # A genuinely different brand still drops.
    pages[referee.norm_model("M9SMMRPT")]["brand"] = "GearWrench"
    verdict = referee.judge(
        proposal,
        piece_pages=pages,
        membership=_smm_membership(["M9SMMRPT"]),
    )
    assert any(d["reason"] == "different brand" for d in verdict["dropped"])


def test_the_name_count_outranks_the_page_card_count():
    pieces = [_smm_piece(m) for m in _SMM_SOCKETS]
    verdict = referee.judge(
        _smm_proposal(pieces),
        evidence_stated_count=15,
        membership=_smm_membership(_SMM_SOCKETS),
    )
    assert verdict["status"] == "verified"
    assert len(verdict["confirmed"]) == 12
    assert verdict["gaps"] == []


def test_a_bare_accessory_line_cannot_confirm():
    pieces = [
        _smm_piece(m, name="" if m == "M5.5SMMRPT" else '1/4" Drive, Spline Socket',
                   msrp=None if m == "M5.5SMMRPT" else 13.99)
        for m in _SMM_SOCKETS
    ]
    pieces.append(_smm_piece("SRMS12MMPT", name="", msrp=None))
    models = _SMM_SOCKETS + ["SRMS12MMPT"]
    verdict = referee.judge(
        _smm_proposal(pieces),
        evidence_stated_count=15,
        membership=_smm_membership(models),
    )
    assert verdict["status"] == "verified"
    confirmed = {referee.norm_model(p["model"]) for p in verdict["confirmed"]}
    assert referee.norm_model("SRMS12MMPT") not in confirmed
    # The bare same-family socket (thin facts) still counts.
    assert referee.norm_model("M5.5SMMRPT") in confirmed
    assert any(
        d["model"] == "SRMS12MMPT" and "accessory" in d["reason"]
        for d in verdict["dropped"]
    )


def test_a_priced_foreign_family_piece_is_not_an_accessory():
    # SBUPM's extensions are a foreign family WITH prices
    # and names — the accessory rule must not touch them.
    pieces = [_piece(m) for m in list(_PRICES)[:5]]
    pieces.append(_piece("BXP3V"))
    proposal = _proposal(pieces)
    proposal["product"]["name"] = "Socket Set"
    proposal["stated_piece_count"] = 6
    proposal["makeup"] = []
    models = [p["model"] for p in pieces]
    verdict = referee.judge(
        proposal,
        membership={referee.norm_model(m): {"C"} for m in models},
    )
    assert verdict["status"] == "verified"
    assert len(verdict["confirmed"]) == 6


# --- Round 31: the SMM12SBRPT re-trace on round-30 code -
# The rail came back: assembly dressed SRMS12MMPT in the
# sockets' shared name ("1/4" Drive, Spline Socket"), so
# the round-30 "no name" bareness test acquitted it; and
# the page's scraped heading count (15) still outranked
# every real count. The brand feed's own list for the set
# is closed and finite: 13 lines, one of them the rail.

def test_a_blanket_named_accessory_still_drops():
    pieces = [_smm_piece(m) for m in _SMM_SOCKETS]
    pieces.append(
        _smm_piece("SRMS12MMPT", name='1/4" Drive, Spline Socket', msrp=None)
    )
    models = _SMM_SOCKETS + ["SRMS12MMPT"]
    verdict = referee.judge(
        _smm_proposal(pieces),
        membership=_smm_membership(models),
    )
    assert any(
        d["model"] == "SRMS12MMPT" and "accessory" in d["reason"]
        for d in verdict["dropped"]
    )
    assert referee.norm_model("SRMS12MMPT") not in {
        referee.norm_model(p["model"]) for p in verdict["confirmed"]
    }


def test_a_closed_list_states_the_count():
    pieces = [_smm_piece(m) for m in _SMM_SOCKETS]
    pieces.append(
        _smm_piece("SRMS12MMPT", name='1/4" Drive, Spline Socket', msrp=None)
    )
    models = _SMM_SOCKETS + ["SRMS12MMPT"]
    verdict = referee.judge(
        _smm_proposal(pieces),
        evidence_stated_count=15,
        membership=_smm_membership(models),
        contents_models=set(models),
        contents_count=13,
        contents_complete=True,
    )
    assert verdict["status"] == "verified"
    assert len(verdict["confirmed"]) == 12
    assert verdict["gaps"] == []


def test_a_distinct_named_accessory_does_not_shrink_the_count():
    pieces = [_smm_piece(m) for m in _SMM_SOCKETS]
    pieces.append(_smm_piece("RAILX1", name="SOCKET RAIL", msrp=None))
    proposal = _smm_proposal(pieces)
    proposal["product"]["name"] = "Metric Spline Socket Set"
    models = _SMM_SOCKETS + ["RAILX1"]
    verdict = referee.judge(
        proposal,
        membership=_smm_membership(models),
        contents_models=set(models),
        contents_count=13,
        contents_complete=True,
    )
    # The rail drops, but because it carries a distinct
    # name it might be a real piece — the count stays at
    # the list's 13 and the set is honestly partial.
    assert any(
        d["model"] == "RAILX1" and "accessory" in d["reason"]
        for d in verdict["dropped"]
    )
    assert verdict["status"] == "partial"
    assert any("12 of 13" in gap for gap in verdict["gaps"])
