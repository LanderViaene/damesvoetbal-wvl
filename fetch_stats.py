import json
import time
import requests
from datetime import datetime

# =====================================================================
# VUL HIER DE REEKS-ID'S IN VAN DIT SEIZOEN (zie stappenplan onderaan)
# =====================================================================
REEKSEN = {
    "1e Provinciale": "CHP_135374",
    "2e Provinciale": "CHP_135380",
    "3e Provinciale A": "CHP_135716",
}

API_URL = "https://datalake-prod2018.rbfa.be/graphql"
HEADERS = {
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Origin": "https://voetbalvlaanderen.be",
    "Referer": "https://voetbalvlaanderen.be/"
}

# GraphQL query om wedstrijden van een reeks op te halen
QUERY_CALENDAR = """
query GetSeriesCalendar($seriesId: ID!, $language: Language!) {
  seriesCalendar(seriesId: $seriesId, language: $language) {
    id
    state
    homeTeam { name }
    awayTeam { name }
  }
}
"""

# GraphQL query om wedstrijdblad (goals, kaarten, selectie) op te halen
QUERY_MATCH_DETAIL = """
query GetMatchDetail($matchId: ID!, $language: Language!) {
  matchDetail(matchId: $matchId, language: $language) {
    id
    homeTeam {
      name
      lineup {
        player { id firstName lastName }
        events { type }
      }
    }
    awayTeam {
      name
      lineup {
        player { id firstName lastName }
        events { type }
      }
    }
  }
}
"""


def post_graphql(query, variables):

    response = requests.post(
        API_URL,
        json={"query": query, "variables": variables},
        headers=HEADERS,
        timeout=30
    )

    print("HTTP-status:", response.status_code)
    print("Content-Type:", response.headers.get("Content-Type"))
    print("Serverantwoord:", response.text[:1000])

    response.raise_for_status()

    try:
        return response.json()
    except requests.exceptions.JSONDecodeError:
        raise RuntimeError(
            "RBFA heeft geen geldige JSON teruggestuurd."
        )


def main():
    players_db = {}

    for reeks_naam, series_id in REEKSEN.items():
        if "VUL_HIER" in series_id:
            print(f"Overslaan van {reeks_naam}: geen geldig ID ingevuld.")
            continue

        print(f"Ophalen wedstrijden voor {reeks_naam}...")
        cal_data = post_graphql(QUERY_CALENDAR, {"seriesId": series_id, "language": "nl"})
        matches = cal_data.get("data", {}).get("seriesCalendar", [])

        for match in matches:
            # Enkel afgewerkte wedstrijden verwerken
            if match.get("state") != "FINISHED":
                continue

            match_id = match["id"]
            time.sleep(1.5)  # Pauze om de RBFA-server niet te overbelasten

            try:
                detail_data = post_graphql(QUERY_MATCH_DETAIL, {"matchId": match_id, "language": "nl"})
                match_detail = detail_data.get("data", {}).get("matchDetail", {})

                for side in ["homeTeam", "awayTeam"]:
                    team_info = match_detail.get(side, {})
                    club_naam = team_info.get("name", "Onbekend")
                    lineup = team_info.get("lineup", [])

                    for entry in lineup:
                        p = entry.get("player", {})
                        pid = p.get("id")
                        if not pid:
                            continue

                        full_name = f"{p.get('firstName', '')} {p.get('lastName', '')}".strip()

                        if pid not in players_db:
                            players_db[pid] = {
                                "id": pid,
                                "naam": full_name,
                                "club": club_naam,
                                "reeks": reeks_naam,
                                "wedstrijden": 0,
                                "doelpunten": 0,
                                "geel": 0,
                                "rood": 0
                            }

                        # Speelster stond op het wedstrijdblad = +1 wedstrijd
                        players_db[pid]["wedstrijden"] += 1

                        for ev in entry.get("events", []):
                            ev_type = ev.get("type", "").upper()
                            if "GOAL" in ev_type and "OWN" not in ev_type:
                                players_db[pid]["doelpunten"] += 1
                            elif "YELLOW" in ev_type:
                                players_db[pid]["geel"] += 1
                            elif "RED" in ev_type:
                                players_db[pid]["rood"] += 1

            except Exception as e:
                print(f"Fout bij wedstrijd {match_id}: {e}")

    # Gemiddelde berekenen en lijst sorteren op doelpunten
    result_list = []
    for p in players_db.values():
        w = p["wedstrijden"]
        g = p["doelpunten"]
        p["gemiddelde"] = round(g / w, 2) if w > 0 else 0.0
        result_list.append(p)

    result_list.sort(key=lambda x: (x["doelpunten"], x["gemiddelde"]), reverse=True)

    output = {
        "laatste_update": datetime.now().strftime("%d-%m-%Y %H:%M"),
        "speelsters": result_list
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Klaar! {len(result_list)} speelsters opgeslagen in data.json.")

if __name__ == "__main__":
    main()
