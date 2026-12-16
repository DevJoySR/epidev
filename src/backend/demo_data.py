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
            "icone": "</>",
            "couleur": "blue",
            "progression": 65,
        },
        {
            "titre": "Python pour débutants",
            "categorie": "Programmation",
            "description": "Variables · Conditions · Boucles",
            "icone": "Py",
            "couleur": "green",
            "progression": 38,
        },
        {
            "titre": "SQL & Bases de données",
            "categorie": "Bases de données",
            "description": "Requêtes · Jointures",
            "icone": "SQL",
            "couleur": "orange",
            "progression": 85,
        },
    ],
    "activites": [
        {"icone": "✓", "texte": "QCM HTML validé — 90 %"},
        {"icone": "●", "texte": "Nouvelle leçon disponible : Flexbox"},
    ],
}
