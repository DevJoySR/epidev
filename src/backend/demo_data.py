"""Données de démonstration des pages, en attendant leur lecture en base."""

# Les clés sont les variables que lit le gabarit tableau_de_bord.html.
DEMO_DASHBOARD = {
    "prenom": "Emma",
    "dernier_cours": "Développement Web",
    "derniere_lecon": "Leçon 4 : Les bases du CSS",
    "derniere_progression": 65,
    "cours": [
        {
            "titre": "Développement Web",
            "categorie": "Développement",
            "description": "HTML · CSS · JavaScript",
            "icone": "code",
            "couleur": "blue",
            "progression": 65,
        },
        {
            "titre": "Python pour débutants",
            "categorie": "Programmation",
            "description": "Variables · Conditions · Boucles",
            "icone": "terminal",
            "couleur": "green",
            "progression": 38,
        },
        {
            "titre": "SQL & Bases de données",
            "categorie": "Bases de données",
            "description": "Requêtes · Jointures",
            "icone": "database",
            "couleur": "orange",
            "progression": 85,
        },
    ],
    "activites": [
        {"icone": "circle-check", "texte": "QCM HTML validé — 90 %"},
        {"icone": "play", "texte": "Nouvelle leçon disponible : Flexbox"},
    ],
}
