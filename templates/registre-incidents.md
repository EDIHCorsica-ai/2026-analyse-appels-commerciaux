# Registre des incidents et dérives

Une entrée par incident (panne, erreur écrite dans le CRM, fuite de donnée évitée) ou dérive (baisse de qualité, effet saisonnier, écart entre agents, biais). Pas de donnée personnelle : identifiants pseudonymisés uniquement.

| N° | Date | Type | Constat | Impact | Cause | Action corrective | Version corrigée | Clos le | Responsable (rôle) |
|---|---|---|---|---|---|---|---|---|---|
| INC-001 | AAAA-MM-JJ | dérive | Exemple : hausse des appels en faible confiance de 8 % à 20 % en une semaine | Charge de validation humaine doublée | Nouvelle agence absente du pack métier | Ajout de l'agence et de ses alias, nouvelle évaluation | 1.1.0 | AAAA-MM-JJ | responsable-technique |

## Types

- **incident** : panne d'une étape, contrat rejeté, valeur fausse écrite dans le CRM, donnée personnelle non masquée.
- **dérive** : indicateur qui se dégrade dans la durée (qualité, latence, coût, part de faible confiance).
- **biais** : écart systématique entre agents, canaux, périodes ou profils de clients.

## Seuils de déclenchement (à adapter)

- Part d'appels en faible confiance : plus de 1,5 fois la valeur de référence sur 7 jours.
- Toute valeur critique fausse constatée dans le CRM après écriture automatique.
- Toute donnée personnelle retrouvée dans un export, un journal ou un contrat.
- Latence p95 au-dessus de la cible sur 24 h.
