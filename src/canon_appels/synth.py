"""Générateur de corpus synthétique : appels fictifs annotés, pour évaluer la chaîne sans
aucune donnée réelle.

Chaque appel part d'un scénario tiré au hasard (graine fixe) : intention, dates, agences,
catégorie, montants, issue, sentiment. Le dialogue est rédigé à partir de variantes, dont
certaines volontairement indirectes (sans les mots-clés des règles), ambiguës, ou avec une
correction en cours d'appel, pour que l'évaluation compare réellement les systèmes. La
vérité terrain (intention, entités normalisées avec rôle, issue, sentiment, scores de deux
« experts », conversion observée) découle du scénario, jamais du pipeline. Les notes
d'agent simulent la saisie manuelle actuelle (baseline « sans IA ») : courtes, abrégées,
souvent incomplètes.

Toutes les personnes, numéros et références sont fictifs : numéros dans la plage réservée à
la fiction (06 39 98 xx xx), adresses e-mail en example.com, entreprise « Exemple Location ».
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

from canon_appels.normalize.numbers import number_to_words
from canon_appels.pii import FIRST_NAMES, LAST_NAMES
from canon_appels.text import strip_accents

COMPANY = "Exemple Location"
AGENTS = ("Julie", "Karim", "Sophie", "Thomas", "Inès")
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
          "décembre")
PLACES = {
    "CENTRE": ("au centre-ville", "à l'agence du centre"),
    "GARE": ("à la gare", "à l'agence de la gare"),
    "AEROPORT": ("à l'aéroport", "à l'aérogare"),
    "PORT": ("au port", "à la gare maritime", "au terminal ferry"),
}
NEAR = {"CENTRE": "du centre-ville", "GARE": "de la gare", "AEROPORT": "de l'aéroport", "PORT": "du port"}
CATEGORIES = {
    "citadine": (("une citadine", "une petite voiture"), 38),
    "compacte": (("une compacte", "une voiture compacte"), 46),
    "berline": (("une berline", "une grande voiture"), 62),
    "suv": (("un SUV", "un 4x4"), 70),
    "monospace": (("un monospace", "un 7 places"), 78),
    "utilitaire": (("un utilitaire", "une camionnette"), 55),
}
DURATIONS = {3: "trois jours", 7: "une semaine", 14: "deux semaines"}
WEEKDAYS = {4: "vendredi", 5: "samedi"}
INTENT_WEIGHTS = {"reservation": 30, "devis": 22, "modification": 12, "incident": 12, "reclamation": 12, "information": 12}
SALES = {"reservation", "devis", "modification"}


def fr_day(d: date) -> str:
    return f"{'1er' if d.day == 1 else d.day} {MONTHS[d.month - 1]}"


def fr_range(d1: date, d2: date) -> str:
    first = "1er" if d1.day == 1 else str(d1.day)
    if d1.month == d2.month:
        return f"du {first} au {fr_day(d2)}"
    return f"du {fr_day(d1)} au {fr_day(d2)}"


@dataclass
class Call:
    rng: random.Random
    call_date: date
    direction: str = "inbound"
    turns: list[tuple[str, str]] = field(default_factory=list)
    entities: list[dict] = field(default_factory=list)
    intents: list[str] = field(default_factory=list)
    outcome: str = "sans_suite"
    sentiment: str = "neutral"
    difficulty: str = "standard"
    notes: str = ""

    def say(self, speaker: str, text: str) -> None:
        self.turns.append((speaker, text))

    def label(self, type_: str, role: str | None, value: object) -> None:
        if not any(e["type"] == type_ and e["role"] == role and e["normalized"] == value for e in self.entities):
            self.entities.append({"type": type_, "role": role, "normalized": value})

    def amount(self, value: int) -> str:
        return f"{value} euros" if self.rng.random() < 0.6 else f"{number_to_words(value)} euros"

    def reference(self) -> str:
        ref = f"EX-{self.rng.randint(10000, 99999)}"
        self.label("reference", None, ref)
        return ref

    def has(self, type_: str, role: str | None = None) -> bool:
        return any(e["type"] == type_ and (role is None or e["role"] == role) for e in self.entities)


def _greeting(c: Call, agent: str, topic: str = "") -> None:
    if c.direction == "outbound":
        c.say("agent", f"Bonjour, {agent} de {COMPANY}, je reviens vers vous suite à votre demande {topic}sur notre site.")
        c.say("client", "Ah oui bonjour, merci de me recontacter.")
    else:
        c.say("agent", f"{COMPANY} bonjour, {agent} à l'appareil, que puis-je pour vous ?")


def _identity(c: Call, first: str, last: str) -> None:
    c.say("agent", "Je peux avoir votre nom et un numéro pour vous joindre ?")
    phone = f"06 39 98 {c.rng.randint(0, 99):02d} {c.rng.randint(0, 99):02d}"
    mail = ""
    if c.rng.random() < 0.3:
        mail = f", et mon mail c'est {strip_accents(first).lower()}.{strip_accents(last).lower()}@example.com"
    c.say("client", f"Oui, je m'appelle {first} {last}, mon numéro c'est le {phone}{mail}.")


def _rental_dates(c: Call) -> tuple[date, date]:
    pickup = c.call_date + timedelta(days=c.rng.randint(2, 80))
    return pickup, pickup + timedelta(days=c.rng.choice((2, 3, 4, 5, 7, 7, 10, 14)))


def _places(c: Call, both: bool) -> str:
    codes = list(PLACES)
    p1 = c.rng.choice(codes)
    p2 = c.rng.choice(codes) if c.rng.random() < 0.6 else p1
    c.label("lieu", "pickup", p1)
    if not both:
        return f"Je la prendrais {c.rng.choice(PLACES[p1])}."
    c.label("lieu", "return", p2)
    return f"Je la récupère {c.rng.choice(PLACES[p1])} et je la rends {c.rng.choice(PLACES[p2])}."


def _sales_call(c: Call, intent: str, agent: str) -> None:
    rng = c.rng
    category = rng.choice(list(CATEGORIES))
    surfaces, daily = CATEGORIES[category]
    cat_text = rng.choice(surfaces)
    pickup, ret = _rental_dates(c)
    if intent == "reservation" and rng.random() < 0.08:
        c.difficulty = "correction"
    span = fr_range(pickup, ret)
    phrasing = rng.random()
    if c.difficulty != "correction" and phrasing < 0.1:
        # Retour exprimé en durée : l'extracteur par règles ne le déduit pas (omission attendue).
        c.difficulty = "duree"
        length = rng.choice(list(DURATIONS))
        ret = pickup + timedelta(days=length)
        span = f"à partir du {fr_day(pickup)}, pour {DURATIONS[length]}"
    elif c.difficulty != "correction" and phrasing < 0.18:
        # Départ relatif : date juste, mais confiance plus faible (champ retenu pour validation).
        c.difficulty = "date_relative"
        weekday = rng.choice(list(WEEKDAYS))
        pickup = c.call_date + timedelta(days=(weekday - c.call_date.weekday() - 1) % 7 + 1)
        ret = pickup + timedelta(days=rng.choice((3, 7)))
        span = f"{WEEKDAYS[weekday]} prochain, avec un retour le {fr_day(ret)}"
    c.label("date", "pickup", pickup.isoformat())
    c.label("date", "return", ret.isoformat())
    c.label("vehicule", "category", category)
    c.intents = [intent]
    _greeting(c, agent, "de devis " if intent == "devis" else "")
    hello = "Oui, " if c.direction == "outbound" else "Bonjour, "

    variant = rng.random()
    if c.difficulty == "correction":
        wrong = pickup - timedelta(days=1)
        c.say("client", f"{hello}je voudrais réserver {cat_text} à partir du {fr_day(wrong)}, non pardon, "
                        f"{fr_range(pickup, ret)}.")
    elif intent == "reservation":
        if variant < 0.35:
            c.say("client", f"{hello}je voudrais réserver une voiture {span}, plutôt {cat_text}.")
        elif variant < 0.6:
            c.say("client", f"{hello}je voudrais louer {cat_text} {span}.")
        elif variant < 0.85:
            c.difficulty = "indirecte"
            c.say("client", f"{hello}il me faudrait {cat_text} pour nos vacances, {span}.")
        else:
            c.difficulty = "ambigue"
            c.intents = ["reservation", "devis"]
            c.say("client", f"{hello}je voudrais savoir combien coûterait {cat_text} {span}, et la réserver si ça "
                            f"rentre dans mon budget.")
    else:
        if variant < 0.4:
            c.say("client", f"{hello}je voudrais un devis pour {cat_text} {span}.")
        elif variant < 0.75:
            c.say("client", f"{hello}quels sont vos tarifs pour {cat_text} {span} ?")
        else:
            c.difficulty = "indirecte"
            c.say("client", f"{hello}j'aimerais avoir une idée de ce que représente {cat_text} {span}.")

    places_text = _places(c, both=rng.random() < 0.75)
    if rng.random() < 0.07:
        # L'agent évoque une autre agence avant que le client ne choisisse la sienne.
        c.difficulty = "autre_agence"
        chosen = next(e["normalized"] for e in c.entities if e["type"] == "lieu" and e["role"] == "pickup")
        other = rng.choice([code for code in PLACES if code != chosen])
        c.say("agent", f"Très bien. Nous avons une agence {PLACES[other][0]}, mais vous la récupéreriez où ?")
    else:
        c.say("agent", "Très bien. Vous la récupéreriez dans quelle agence ?")
    c.say("client", places_text)
    if rng.random() < 0.6:
        n = rng.randint(2, 7 if category == "monospace" else 5)
        c.label("passagers", None, n)
        c.say("agent", "Combien serez-vous ?")
        c.say("client", f"Nous serons {n if rng.random() < 0.5 else number_to_words(n)} personnes.")
    days = (ret - pickup).days
    quote = int(round(days * daily * rng.uniform(0.9, 1.15) / 5) * 5)
    if rng.random() < 0.4:
        budget = int(round(quote * rng.uniform(0.85, 1.3) / 50) * 50)
        c.label("montant", "budget", budget)
        c.say("client", f"J'ai un budget de {c.amount(budget)} maximum.")
    c.label("montant", "quoted", quote)
    c.say("agent", f"Pour ces dates, ça vous fera {c.amount(quote)} au total, assurance de base comprise.")
    if rng.random() < 0.5:
        _identity(c, rng.choice(sorted(FIRST_NAMES)), rng.choice(sorted(LAST_NAMES)))

    roll = rng.random()
    if intent == "reservation":
        outcome = "reservation_confirmee" if roll < 0.35 else "devis_envoye" if roll < 0.6 else (
            "rappel_planifie" if roll < 0.8 else "sans_suite")
    else:
        outcome = "devis_envoye" if roll < 0.55 else "rappel_planifie" if roll < 0.75 else (
            "reservation_confirmee" if roll < 0.85 else "sans_suite")
    _close_sales(c, outcome)

    cat_short = {"citadine": "citadine", "compacte": "compacte", "berline": "berline", "suv": "SUV",
                 "monospace": "7pl", "utilitaire": "utilitaire"}[category]
    c.notes = rng.choice((
        f"{'Résa' if intent == 'reservation' else 'Devis'} {cat_short} {pickup:%d/%m} au {ret:%d/%m}",
        f"{'Résa' if intent == 'reservation' else 'Devis'} {cat_short}",
        f"Demande {cat_short}, {quote}€",
        "Client à rappeler",
        "",
    ))


def _close_sales(c: Call, outcome: str) -> None:
    c.outcome = outcome
    if outcome == "reservation_confirmee":
        c.say("client", "Parfait, je la prends.")
        if "devis" in c.intents and "reservation" not in c.intents:
            c.intents.append("reservation")
        c.say("agent", f"C'est noté, votre réservation est confirmée, la référence est {c.reference()}.")
        c.say("client", "Merci beaucoup, au revoir.")
        c.sentiment = "positive"
    elif outcome == "devis_envoye":
        c.say("client", "Je vais réfléchir, vous pouvez m'envoyer ça par mail ?")
        c.say("agent", "Bien sûr, je vous envoie le devis par mail tout de suite.")
    elif outcome == "rappel_planifie":
        c.label("date", "callback", (c.call_date + timedelta(days=1)).isoformat())
        c.say("client", "Je dois en parler en famille, vous pouvez me rappeler demain ?")
        c.say("agent", "Pas de souci, je vous rappelle demain dans la matinée.")
    else:
        c.say("client", "C'est trop cher pour moi, tant pis.")
        c.say("agent", "Je comprends, n'hésitez pas si vous changez d'avis. Bonne journée.")


def _modification_call(c: Call, agent: str) -> None:
    rng = c.rng
    c.intents = ["modification"]
    _greeting(c, agent)
    new_return = c.call_date + timedelta(days=rng.randint(1, 12))
    c.label("date", "return", new_return.isoformat())
    ref = c.reference()
    if rng.random() < 0.65:
        c.say("client", f"Bonjour, j'ai une réservation chez vous, la {ref}, et je voudrais la prolonger "
                        f"jusqu'au {fr_day(new_return)}.")
    else:
        c.difficulty = "indirecte"
        c.say("client", f"Bonjour, c'est pour le dossier {ref} : on aimerait rester un peu plus longtemps, "
                        f"jusqu'au {fr_day(new_return)}.")
    supplement = rng.randint(2, 9) * 20
    c.label("montant", "quoted", supplement)
    c.say("agent", f"Je regarde... c'est possible, cela fera {c.amount(supplement)} de plus.")
    if rng.random() < 0.7:
        c.outcome = "reservation_confirmee"
        c.say("client", "Parfait, merci.")
        c.say("agent", "C'est confirmé, votre location est prolongée, vous recevrez un mail.")
    else:
        c.outcome = "rappel_planifie"
        c.say("client", "Je dois voir avec mon employeur pour les congés.")
        c.say("agent", "Entendu, je vous rappelle cet après-midi pour finaliser.")
    c.notes = rng.choice((f"Prolongation {ref}", "Modif dossier", f"Prolong. {new_return:%d/%m}", ""))


def _incident_call(c: Call, agent: str) -> None:
    rng = c.rng
    c.intents = ["incident"]
    _greeting(c, agent)
    variant = rng.random()
    if variant < 0.4:
        ref = c.reference()
        c.say("client", f"Bonjour, j'ai loué chez vous, dossier {ref}, et la voiture ne démarre plus.")
    elif variant < 0.75:
        place = rng.choice(list(NEAR))
        c.label("lieu", None, place)
        c.say("client", f"Bonjour, j'ai crevé un pneu, je suis à côté {NEAR[place]}.")
    else:
        c.difficulty = "indirecte"
        c.say("client", "Bonjour, il y a un souci avec le véhicule, un bruit bizarre et de la fumée qui sort du capot.")
    if rng.random() < 0.3:
        c.sentiment = "negative"
        c.say("client", "Je suis furieux, c'est la deuxième fois que ça arrive.")
    c.outcome = "incident_pris_en_charge"
    c.say("agent", rng.choice(("Ne vous inquiétez pas, je vous envoie une dépanneuse dans l'heure.",
                               "Nous allons vous apporter un véhicule de remplacement rapidement.")))
    c.say("client", "D'accord, j'attends.")
    c.notes = rng.choice(("Panne client", "Pb véhicule", "Dépanneuse envoyée", ""))


def _reclamation_call(c: Call, agent: str) -> None:
    rng = c.rng
    c.intents = ["reclamation"]
    _greeting(c, agent)
    amount = rng.randint(5, 40) * 10
    c.label("montant", "disputed", amount)
    variant = rng.random()
    if variant < 0.4:
        c.say("client", f"Bonjour, on m'a prélevé {c.amount(amount)} sur ma carte alors que la voiture n'avait "
                        f"aucun dommage.")
    elif variant < 0.75:
        ref = c.reference()
        c.say("client", f"Bonjour, je n'ai toujours pas été remboursé de ma caution de {c.amount(amount)}, "
                        f"dossier {ref}.")
    else:
        c.difficulty = "indirecte"
        c.say("client", f"Bonjour, je regarde ma facture et il y a {c.amount(amount)} de frais que je ne comprends pas.")
    if rng.random() < 0.6:
        c.sentiment = "negative"
        c.say("client", "Franchement, ce n'est vraiment pas normal.")
    c.outcome = "reclamation_enregistree"
    c.say("agent", "Je comprends, j'enregistre votre réclamation et je transmets au service facturation.")
    c.notes = rng.choice((f"Récla {amount}€", "Client mécontent facture", "Litige", ""))


def _information_call(c: Call, agent: str) -> None:
    rng = c.rng
    c.intents = ["information"]
    _greeting(c, agent)
    variant = rng.random()
    if variant < 0.4:
        place = rng.choice(list(PLACES))
        c.label("lieu", None, place)
        c.say("client", f"Bonjour, quels sont vos horaires d'ouverture {rng.choice(PLACES[place])} ?")
        c.say("agent", "Nous sommes ouverts de 8 heures à 19 heures, tous les jours.")
    elif variant < 0.7:
        c.say("client", "Bonjour, est-ce qu'on peut louer avec un permis de moins de deux ans ?")
        c.say("agent", "Oui, c'est possible, avec un supplément jeune conducteur.")
    else:
        c.difficulty = "indirecte"
        c.say("client", "Bonjour, je voulais savoir comment ça se passe pour la caution, c'est une empreinte bancaire ?")
        c.say("agent", "Oui, c'est possible de faire une simple empreinte, rien n'est débité.")
    c.outcome = "information_donnee"
    if rng.random() < 0.5:
        c.sentiment = "positive"
        c.say("client", "Super, merci beaucoup !")
    else:
        c.say("client", "D'accord, merci, au revoir.")
    c.notes = rng.choice(("Info horaires", "Question client", "Renseignement", ""))


def _expert_view(c: Call, intent: str, rng: random.Random) -> tuple[list[float], bool]:
    """Priorité « vraie » (avec bruit propre à chaque expert) et conversion observée."""
    sales = intent in SALES
    pickup = next((date.fromisoformat(e["normalized"]) for e in c.entities if e["type"] == "date" and e["role"] == "pickup"), None)
    days = (pickup - c.call_date).days if pickup else None
    amount = any(e["type"] == "montant" and e["role"] in ("budget", "quoted") for e in c.entities)
    latent = 40.0 if c.direction == "inbound" else 30.0
    latent += 20 if sales else -15
    if sales and days is not None:
        latent += 14 if days <= 14 else 6 if days <= 45 else -2
    latent += 7 if sales and amount else 0
    if sales:
        latent += {"devis_envoye": 11, "rappel_planifie": 10, "reservation_confirmee": -18, "sans_suite": -14}.get(c.outcome, 0)
    latent -= 5 if c.sentiment == "negative" else 0
    experts = [round(max(0.0, min(100.0, latent + rng.gauss(0, 7)))) for _ in range(2)]
    logit = (-0.8 + (1.0 if sales else -3.0) + (0.9 if days is not None and days <= 14 else 0.0) + (0.4 if amount else 0.0)
             + {"reservation_confirmee": 3.0, "devis_envoye": 0.5, "rappel_planifie": 0.3, "sans_suite": -2.5}.get(c.outcome, 0.0)
             - (0.7 if c.sentiment == "negative" else 0.0) + rng.gauss(0, 0.5))
    return experts, rng.random() < 1 / (1 + math.exp(-logit))


def generate(n: int = 240, seed: int = 7, start: date = date(2026, 5, 4)) -> list[dict]:
    rng = random.Random(seed)
    records = []
    for i in range(n):
        call_date = start + timedelta(days=rng.randint(0, 55))
        started = datetime.combine(call_date, time(rng.randint(8, 18), rng.choice((0, 10, 20, 30, 40, 50))))
        agent_index = rng.randrange(len(AGENTS))
        c = Call(rng, call_date)
        if rng.random() < 0.04:
            c.difficulty = "inexploitable"
            c.intents = ["information"]
            c.say("agent", f"{COMPANY}, bonjour ?")
            c.say("client", "Allô... allô ?")
        else:
            intent = rng.choices(list(INTENT_WEIGHTS), weights=list(INTENT_WEIGHTS.values()))[0]
            if intent in ("reservation", "devis") and rng.random() < 0.3:
                c.direction = "outbound"
            builder = {"modification": _modification_call, "incident": _incident_call, "reclamation": _reclamation_call,
                       "information": _information_call}.get(intent)
            if builder:
                builder(c, AGENTS[agent_index])
            else:
                _sales_call(c, intent, AGENTS[agent_index])
        experts, converted = _expert_view(c, c.intents[0], rng)

        segments, clock = [], rng.randint(300, 900)
        for speaker, text in c.turns:
            length = int(400 + 330 * len(text.split()) * rng.uniform(0.85, 1.2))
            segments.append({"speaker": speaker, "text": text, "start_ms": clock, "end_ms": clock + length})
            clock += length + rng.randint(150, 700)
        records.append({
            "call_id": f"syn-{i + 1:04d}",
            "direction": c.direction,
            "started_at": started.isoformat() + "+02:00",
            "duration_seconds": max(1, round(clock / 1000)),
            "result": "unanalyzable" if c.difficulty == "inexploitable" else "answered",
            "agent_key": f"agent_{agent_index + 1}",
            "customer_key": f"client_{rng.randint(1, 10**9)}",
            "context": {"previous_calls": rng.choice((0, 0, 0, 0, 0, 0, 0, 0, 1, 2)), "lead_status": None},
            "segments": segments,
            "labels": {
                "primary_intent": c.intents[0],
                "intents": c.intents,
                "entities": c.entities,
                "outcome": c.outcome,
                "sentiment": c.sentiment,
                "expert_scores": experts,
                "converted": converted,
                "difficulty": c.difficulty,
            },
            "agent_notes": c.notes,
        })
    return records


def write_corpus(records: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
