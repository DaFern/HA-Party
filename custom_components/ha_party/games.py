"""Optional game rules. Only project the current prompt and explicit reveals."""

from uuid import uuid4


def _number(data, key, low, high, default):
    value = data.get(key, default)
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Use {low}–{high} for {key}.")
    return value


def settings(data):
    if not isinstance(data, dict) or data.get("kind") not in ("quiz", "music", "board"):
        raise ValueError("Choose a game type.")
    kind = data["kind"]
    scoring = data.get("scoring", "none")
    if scoring not in ("individual", "team", "none"):
        raise ValueError("Choose how to score this game.")
    config = {"kind": kind, "scoring": scoring}
    if kind == "board":
        if scoring == "none":
            raise ValueError("Choose individual or team scoring for a scoreboard.")
        return config
    bank = data.get("bank")
    if not isinstance(bank, str) or len(bank) != 32:
        raise ValueError("Choose a private question pack.")
    rounds = _number(data, "rounds", 1, 20, 1)
    config.update(bank=bank, rounds=rounds, short=_number(data, "short", 1, rounds, 1),
                  questions=_number(data, "questions", 1, 50, 1),
                  seconds=_number(data, "seconds", 5, 300, 30),
                  writing=_number(data, "writing", 0, 120, 10))
    if kind == "music" and scoring != "none":
        config.update(artist=_number(data, "artist", 0, 10, 1),
                      title=_number(data, "title", 0, 10, 1))
        if not (config["artist"] or config["title"]):
            raise ValueError("Award points for artist or title, or turn scoring off.")
    return config


def validate(rows, banks):
    for row in rows:
        config = row.get("game")
        if not config or config["kind"] == "board":
            continue
        bank = banks.get(config["bank"])
        if not bank or bank["kind"] != config["kind"]:
            raise ValueError("Choose a matching question pack.")
        if config["questions"] * config["rounds"] > len(bank["items"]):
            raise ValueError("Not enough questions. Choose fewer rounds or questions per round.")


def start(live, config, banks):
    """Freeze pace and question order for this activity, not for its template."""
    game = live["current"]["game"] = {
        "config": config, "scores": {}, "undo": [], "finalists": [],
        "phase": "board", "index": -1, "awards": {}, "rounds": 0,
    }
    if config["kind"] == "board":
        return
    rounds = config["short"] if live["pace"] == "short" else config["rounds"]
    key = config["bank"]
    used = set(live.get("used", {}).get(key, []))
    total = rounds * config["questions"]
    size = len(banks[key]["items"])
    order = sorted(range(size), key=used.__contains__)
    # Only fresh spare questions are eligible for sudden death.
    game.update(phase="ready", rounds=rounds, order=order[:max(total, size - len(used))], total=total)


def leaders(game):
    scores = game["scores"]
    best = max(scores.values(), default=0)
    return [name for name, points in scores.items() if points == best]


def finish(live, current):
    results = live.setdefault("results", {})
    game = current["game"]
    if game["scores"]:
        results[current["id"]] = {"name": current["name"], "scores": game["scores"],
                                  "winners": leaders(game)}
    else:
        results.pop(current["id"], None)


def _ask(live, game, stamp):
    config = game["config"]
    index = game["index"] + 1
    if index >= len(game["order"]):
        game.update(phase="board", awards={})
        return
    used = live.setdefault("used", {}).setdefault(config["bank"], [])
    item = game["order"][index]
    if item not in used:
        used.append(item)
    game.update(index=index, phase="asking", due=stamp + config["seconds"],
                question=uuid4().hex, awards={})


def _values(game):
    config = game["config"]
    if game["phase"] == "board":
        return {"point": 1}
    if game["phase"] != "revealed" and not (game["phase"] == "final" and game.get("marked")):
        return {}
    if config["kind"] == "quiz":
        return {"correct": 1}
    return {key: config[key] for key in ("artist", "title") if config[key]}


def _score(game, cmd):
    scores, undo = game["scores"], game["undo"]
    if game["config"]["scoring"] == "none":
        raise ValueError("Scoring is off.")
    action = cmd.get("action")
    if action == "add":
        name = cmd.get("name")
        if (game["finalists"] or len(scores) >= 64 or not isinstance(name, str)
                or not name.isprintable() or not 1 <= len(name.strip()) <= 40
                or name.strip().casefold() in {s.casefold() for s in scores}):
            raise ValueError("Choose a new player or team name (1–40 characters) before a tiebreak.")
        scores[name.strip()] = 0
        return
    if action == "undo":
        if not undo:
            raise ValueError("No points to undo.")
        name, value, question, part = undo.pop()
        scores[name] -= value
        if question == game.get("question") and part in game["awards"].get(name, []):
            game["awards"][name].remove(part)
        return
    name, part = cmd.get("name"), cmd.get("part")
    values = _values(game)
    if (not isinstance(name, str) or name not in scores
            or game["finalists"] and name not in game["finalists"]
            or not isinstance(part, str) or part not in values):
        raise ValueError("Choose an eligible player and score.")
    if game["phase"] != "board":
        awarded = game["awards"].setdefault(name, [])
        if part in awarded:
            raise ValueError("Already awarded for this question.")
        awarded.append(part)
    scores[name] += values[part]
    undo.append([name, values[part], game.get("question"), part])
    del undo[:-200]


def command(live, cmd, stamp):
    current = live["current"]
    if (not current or not (game := current.get("game"))
            or cmd.get("session") != live["session"] or cmd.get("activity") != current["id"]):
        raise ValueError("This game is no longer running.")
    action = cmd.get("action")
    phase = game["phase"]
    if action in ("add", "award", "undo"):
        _score(game, cmd)
    elif action == "pause" and phase == "asking":
        # Negative remaining answer time means we're already in writing time.
        game.update(phase="paused", left=max(-game["config"]["writing"], game["due"] - stamp))
    elif action == "resume" and phase == "paused":
        game.update(phase="asking", due=stamp + game.pop("left"))
    elif action == "repeat" and phase in ("asking", "paused"):
        game.update(phase="asking", due=stamp + game["config"]["seconds"])
    elif action == "reveal" and phase in ("asking", "paused"):
        game["phase"] = "revealed"
    elif (action == "next" and phase in ("ready", "revealed")
          or action == "skip" and phase in ("asking", "paused")):
        if game["index"] + 1 >= game["total"]:
            game.update(phase="final", marked=phase == "revealed")
        else:
            _ask(live, game, stamp)
    elif action == "tie" and phase in ("board", "final") and len(leaders(game)) > 1:
        game.update(finalists=leaders(game), undo=[])
        if "order" in game:
            _ask(live, game, stamp)
    else:
        raise ValueError("That game control is unavailable.")


def item(state, game):
    return state["banks"][game["config"]["bank"]]["items"][game["order"][game["index"]]]


def view(state):
    """Never expose the pack, order, audio IDs, undo records or future prompts."""
    current = state["live"]["current"]
    if not current or not (game := current.get("game")):
        return None
    config, phase = game["config"], game["phase"]
    result = {k: game[k] for k in ("phase", "rounds", "scores", "finalists", "awards")}
    result.update(kind=config["kind"], scoring=config["scoring"], undo=bool(game["undo"]),
                  winners=leaders(game), points=_values(game) if config["scoring"] != "none" else {})
    if phase in ("asking", "paused", "revealed"):
        row = item(state, game)
        rnd, offset = divmod(game["index"], config["questions"])
        result.update(round=rnd + 1, number=offset + 1, count=config["questions"],
                      question=game["question"], last=game["index"] + 1 >= game["total"],
                      prompt=row.get("question", "Name the artist and title"),
                      audio="clip" in row, writing=config["writing"])
        if phase == "asking":
            result["due"] = game["due"]
        elif phase == "paused":
            result["left"] = game["left"]
        else:
            result["answer"] = (row["answer"] if config["kind"] == "quiz"
                                else f'{row["artist"]} · {row["title"]}')
    return result
