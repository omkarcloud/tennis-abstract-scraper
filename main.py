"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from tennis_abstract import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # Novak Djokovic's full profile: country, birth date, plays, current and peak rank, Elo,
    # titles, career splits, head-to-heads and every per-match stat table of his page.
    save("players_profile.json", run(schemas.PlayerSchema, api.player_profile, player='NovakDjokovic'))

    # Every player whose name matches "djokovic": the id each player call takes, name, tour and link.
    save("players_search.json", run(schemas.PlayersSearchSchema, api.players_search, query='djokovic'))

    # The newest 100 matches of his career: date, tournament, surface, round, score, opponent,
    # both ranks and the serve stats of both players.
    save("players_matches.json", run(schemas.PlayerMatchesSchema, api.player_matches, player='NovakDjokovic'))
