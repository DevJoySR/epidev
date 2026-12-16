# Documentation utilisateur — EpiDev

> Version de travail rédigée à partir des maquettes. Les captures et les détails seront complétés une fois l'application développée.

EpiDev est une plateforme pour suivre des cours, passer des QCM et obtenir des certificats (espace **étudiant**), pour suivre ses groupes et leurs résultats (espace **professeur**), et pour gérer utilisateurs, contenus et assistance (espace **administrateur**).

## 1. Accéder à la plateforme

### Se connecter
1. Saisissez votre adresse e-mail et votre mot de passe.
2. Cliquez sur **Se connecter**.

Si l'adresse ou le mot de passe est faux, le message « Adresse e-mail ou mot de passe incorrect. » s'affiche. Si la page de connexion est restée ouverte trop longtemps (ou si les cookies ont été effacés), le message « La page de connexion a expiré » demande simplement de saisir de nouveau vos identifiants. Il ne dit pas lequel des deux est faux : c'est voulu, pour que personne ne puisse savoir quelles adresses ont un compte.

**Trop de tentatives.** Après plusieurs mots de passe faux, la connexion est bloquée quelques minutes et le message « Trop de tentatives de connexion. Pour protéger les comptes, réessayez dans … min. » indique l'attente. Pendant ce délai, même le bon mot de passe est refusé : actualiser la page ou ouvrir un autre onglet ne raccourcit pas l'attente. Le blocage est toujours temporaire (15 minutes au plus avec les réglages par défaut) et se lève seul. Si vous vous êtes déjà connecté avec succès depuis ce navigateur (dans les 30 derniers jours), les essais d'une autre personne sur votre compte, même depuis le même réseau (école, box), ne vous bloquent pas : seules vos propres erreurs comptent. Effacer les cookies du navigateur, ou changer de mot de passe, retire cette protection jusqu'à la prochaine connexion réussie. Sur un ordinateur partagé, cette protection ne vaut que pour le dernier compte connecté sur ce navigateur et ne permet jamais de se connecter sans mot de passe. Si le message revient alors que vous n'avez fait aucune erreur, prévenez l'administrateur : quelqu'un essaie peut-être de deviner votre mot de passe.

**Session de 12 heures.** Votre session se ferme d'elle-même après 12 heures : reconnectez-vous, votre progression et vos réponses déjà enregistrées sont conservées. « Déconnexion » la ferme tout de suite, ce qui est conseillé sur un poste partagé.

### Première connexion
Les comptes ne se créent pas depuis la plateforme : l'administrateur les ajoute par import CSV et vous transmet un mot de passe temporaire.
1. Connectez-vous avec votre adresse e-mail et ce mot de passe temporaire : la page **Définissez votre mot de passe** s'ouvre automatiquement.
2. Saisissez votre nouveau mot de passe, puis saisissez-le une seconde fois dans **Confirmez le mot de passe**. Il doit contenir au moins 10 caractères (128 au plus), dont au moins une lettre et un chiffre, et être différent du mot de passe temporaire. Le bouton **Afficher** permet de vérifier ce que vous tapez.
3. Cliquez sur **Enregistrer mon mot de passe** : vous arrivez sur votre tableau de bord. Les connexions suivantes se font avec ce nouveau mot de passe ; le mot de passe temporaire ne fonctionne plus.

Tant que vous n'avez pas enregistré votre mot de passe, aucune autre page de la plateforme ne s'ouvre, même si vous tapez son adresse : vous revenez à cette page. Si un message d'erreur s'affiche (mots de passe différents, mot de passe trop court…), corrigez et validez de nouveau ; rien n'est modifié tant que le formulaire est refusé. Si vous n'êtes pas la bonne personne, ou pour arrêter là, cliquez sur **Se déconnecter** : le mot de passe temporaire restera valable pour votre prochaine connexion.

### Mot de passe oublié
Aucun lien n'est envoyé par e-mail. Contactez votre administrateur : il réinitialise votre mot de passe et vous transmet un **mot de passe temporaire**. Connectez-vous avec ce mot de passe temporaire : comme à la première connexion, la page **Définissez votre mot de passe** s'ouvre et vous choisissez un nouveau mot de passe (voir « Première connexion »). L'ancien mot de passe ne fonctionne plus, et tous les navigateurs où vous étiez connecté sont déconnectés.

## 2. Espace étudiant

### Tableau de bord
Il affiche uniquement les cours ouverts pour votre groupe, leur avancement et la prochaine étape accessible de chaque cours. La grande carte bleue du haut met en avant l'action la plus utile : **Commencer le cours** si vous n'avez encore rien commencé, **Reprendre la leçon** pour continuer là où vous en étiez, ou **Passer le QCM** quand la prochaine étape est un QCM. Elle propose d'abord un cours à commencer ou à reprendre ; la leçon bonus (ou de rattrapage) d'un cours terminé, facultative, ne passe qu'en dernier, sous le nom **Voir la leçon bonus**. Sous chaque cours, **Consulter la prochaine leçon** et **Passer le QCM** ouvrent directement cette étape ; un cours terminé propose **Voir la leçon bonus** ou **Revoir le cours**. L'activité récente affiche également le score et le résultat des QCM soumis. La barre de recherche permet de retrouver un cours. Dans le menu à gauche, la page où vous vous trouvez est signalée par un liseré bleu (et, pour un lecteur d'écran, comme page courante) ; sur téléphone, le menu s'ouvre avec le bouton **Menu**.

### Suivre un cours
- **Mes cours** affiche les formations ouvertes pour votre groupe. Un cours garde la même couleur de pastille ici et dans le tableau de bord. Chaque carte indique son état : **Non commencé**, **En cours** ou **Terminé**. Au-dessus des cartes, les boutons **Tous**, **Non commencés**, **En cours** et **Terminés** filtrent la liste d'après cet état (le même que celui du badge) ; **Tous** remet la liste complète. La barre de recherche s'ajoute au filtre, et la page indique quand aucun cours ne correspond. Elle liste aussi les leçons et les QCM du parcours avec leur état : cliquez sur une étape **En cours** ou **Validée** pour l'ouvrir ; une étape **Verrouillée** ne s'ouvre pas tant que les étapes précédentes ne sont pas validées (leçon terminée, QCM réussi).
- Le bouton en bas de la carte dit ce qu'il fait : **Commencer le cours** (rien n'est encore fait), **Reprendre la leçon** (cours entamé) ou **Passer le QCM** ouvrent la prochaine étape du cours ; quand tout est fait, **Revoir le cours** ouvre la page du cours (**Voir le cours** si le cours n'a aucune étape à faire) ; si un cours terminé a une leçon bonus ou de rattrapage à lire, le bouton, discret car cette leçon est facultative, s'appelle **Voir la leçon bonus** ou **Voir la leçon de rattrapage**. Le titre d'une carte, ici ou dans le tableau de bord, ouvre aussi la page du cours.
- La page du cours indique votre progression, vos leçons terminées et restantes, vos QCM réussis, puis le **programme** complet avec l'état de chaque étape : la prochaine étape à faire porte l'étiquette **Prochaine étape** et un liseré bleu, les étapes terminées sont en vert, les étapes verrouillées en gris et sans lien. Le bouton **Commencer le cours**, **Reprendre la leçon** ou **Passer le QCM** mène à la prochaine étape (**Voir la leçon bonus** ou **Voir la leçon de rattrapage** quand il ne reste que cette leçon facultative). À 100 %, la page affiche **Cours terminé**.

### Lire une leçon
- Le contenu (texte, images, vidéos) est au centre, dans une colonne de largeur confortable pour la lecture ; le **sommaire** à droite (sous la leçon sur un téléphone) montre toutes les étapes du cours, votre progression et, par l'étiquette **Prochaine étape**, ce qu'il reste à faire, même si vous relisez une leçon déjà terminée. Le fil d'Ariane, en haut, ramène à **Mes cours** ou à la page du cours. Le contenu HTML importé est nettoyé avant affichage et ses médias sont servis avec les mêmes contrôles d'accès que la leçon.
- Quand vous avez lu la leçon, cliquez sur **Terminer la leçon** : la page se recentre sur la carte **Suite du parcours**, qui confirme « Leçon enregistrée comme terminée. » et annonce l'étape suivante ouverte ; le lien vers cette étape est déjà sélectionné (touche Entrée pour y aller). Pour la dernière leçon d'un cours, la carte indique que le cours est terminé et propose **Retour au programme du cours**. Ouvrir une leçon ne suffit pas à la terminer. Recliquer ou recharger la page ne change rien : une leçon n'est terminée qu'une fois. Pendant l'envoi, le bouton est grisé et change de libellé (« Enregistrement… ») : inutile de cliquer deux fois. Il en va de même pour **Soumettre le QCM** (« Correction en cours… ») et pour l'envoi d'un ticket (« Envoi en cours… »).
- **Leçon suivante** ou **Passer le QCM** vous mène ensuite à l'étape suivante, **Précédent** à la précédente. Votre progression est enregistrée : vous la retrouvez après vous être déconnecté, sur n'importe quel ordinateur.
- Les leçons de rattrapage et bonus apparaissent après le QCM final quand votre score les débloque ; elles se lisent et se terminent de la même façon, sans compter dans la progression.

### Passer un QCM
- Dans **Mes cours**, chaque carte liste les QCM du cours avec leur statut : **Verrouillé**, **Non commencé**, **En cours**, **Réussi** ou **Échoué**. Un QCM s'ouvre quand toutes les étapes précédentes du cours sont faites ; cliquez sur son titre.
- La page du QCM indique le nombre de questions, le **seuil de réussite**, si le QCM est repassable, votre meilleur score et vos tentatives passées. Cliquez sur **Commencer le QCM**.
- Une question est affichée à la fois, avec votre position (ex. « Question 3 / 10 ») et une barre de progression. Il n'y a pas de limite de temps.
- **Choix unique** : une seule réponse (bouton rond). **Choix multiples** : cochez toutes les bonnes réponses (cases carrées) ; la question n'est réussie que si vous cochez toutes les bonnes réponses et aucune mauvaise.
- **Précédent**, **Question suivante** et **Terminer le QCM** enregistrent votre réponse à chaque fois : vous pouvez revenir en arrière, recharger la page ou fermer l'onglet et reprendre plus tard (**Reprendre la tentative**) sans rien perdre. La touche Entrée dans un choix passe à la question suivante. Sur téléphone, ces boutons restent en bas de l'écran.
- **Terminer le QCM** (disponible dès la première question) ne soumet rien : il ouvre un récapitulatif avec le nombre de questions répondues et sans réponse. Les questions sans réponse sont listées (elles comptent comme fausses) ; le récapitulatif rappelle aussi le seuil et si le QCM est repassable. Cliquez sur **Soumettre le QCM** pour confirmer : la tentative est corrigée aussitôt et ne peut plus être modifiée.
- Le QCM est réussi à partir du seuil indiqué (70 % par défaut). S'il est repassable, vous pouvez le repasser autant de fois que vous voulez : la meilleure note est retenue, et un QCM réussi le reste même après un échec.

### Consulter ses résultats
Après la soumission, votre **score** s'affiche en grand avec **Réussi** ou **Échoué**, puis le seuil, le nombre de questions réussies et la **correction détaillée** : pour chaque question, vos réponses et les bonnes réponses. Après une réussite, un message de félicitations s'ajoute ; après un échec, un message rappelle le seuil et si vous pouvez repasser le QCM. Si la réussite du QCM final vous a valu un certificat, le bouton **Voir mon certificat** ouvre la page « Mes certificats » sur ce certificat ; il n'apparaît pas pour un QCM intermédiaire ni pour un échec. Les bonnes réponses ne sont jamais affichées avant la soumission. Vous retrouvez chaque résultat depuis la page du QCM (**Voir la correction**). L'activité récente du tableau de bord affiche aussi le score des QCM soumis.

### Notifications
Le menu **Notifications** liste les nouveautés : nouvelle leçon, QCM réussi, réponse à votre ticket, certificat obtenu. Chaque notification porte sa date et son heure, en heure de Paris (« 14/12/2026 à 10:05 »).

### Progression et certificats
Le menu **Progression** présente votre avancement global et l'état de chaque cours : **En cours**, **Terminé** ou **Certificat obtenu**. Le menu **Mes certificats** liste vos certificats et ceux qui restent à débloquer.

Vous obtenez le certificat d'un cours lorsque vous l'avez terminé à 100 % (toutes les leçons terminées, tous les QCM réussis) et que son **QCM final** est réussi. Il est délivré automatiquement, une seule fois, et une notification vous l'annonce. Une nouvelle tentative ou une modification ultérieure du cours ne le retire pas. Cliquez sur **Télécharger PDF** (ou **↓ Télécharger**) pour enregistrer le certificat : il porte votre nom, le cours, la date, le numéro (`CERT-001`…) et votre meilleur score au QCM final. Un cours sans QCM final n'a pas de certificat : il s'affiche **Terminé**.

### Demander de l'aide
1. Ouvrez **Assistance** pour voir vos tickets (statut **Actif** ou **Résolu**).
2. Cliquez sur **+ Nouveau ticket**, renseignez le sujet (5 à 150 caractères), la catégorie et la description du problème (10 à 5 000 caractères, avec les étapes pour le reproduire).
3. Cliquez sur **Soumettre** : un message confirme l'envoi. Actualiser la page n'envoie pas le ticket une seconde fois.
4. Vous êtes notifié quand l'administrateur répond : cliquez sur le sujet d'un ticket pour lire vos messages et ses réponses. Les dates du ticket (ouverture, messages, résolution) sont en heure de Paris, comme chez l'administrateur.

Seul l'administrateur répond aux tickets et les passe à **Résolu**. Il peut ensuite les archiver : cette action est distincte de la résolution et conserve le ticket et tout son historique, sans suppression définitive. Vous ne voyez jamais les tickets des autres utilisateurs.

### Autres options
- **Mode sombre** : bascule l'affichage clair / sombre.
- **Déconnexion** : ferme votre session.

## 3. Espace administrateur

### Vue d'ensemble
Indicateurs clés (apprenants, cours actifs, QCM terminés, tickets actifs), suivi récent des apprenants par groupe, actions rapides (**Importer des utilisateurs**, **Importer un cours**) et tickets en attente.

### Utilisateurs
- Recherchez un utilisateur par nom ; la liste indique son e-mail et son groupe.
- **Importer un fichier CSV** pour ajouter des utilisateurs en lot : c'est le seul moyen de créer un compte étudiant ou professeur.
- **Réinitialiser le mot de passe** d'un étudiant ou d'un professeur (bouton dans la colonne **Accès**, après confirmation) : la plateforme affiche **une seule fois** un nouveau mot de passe temporaire. Notez-le et transmettez-le à la personne : il ne pourra pas être retrouvé en quittant la page. L'ancien mot de passe ne fonctionne plus, toutes les sessions déjà ouvertes de ce compte sont fermées, et la personne devra choisir un nouveau mot de passe à sa prochaine connexion. Les comptes administrateur n'ont pas ce bouton.

### Importer des utilisateurs (CSV)
1. Créez d'abord les groupes des étudiants dans **Cours et groupes** : l'import n'en crée pas.
2. Préparez le fichier dans un tableur et enregistrez-le au format **CSV UTF-8** (256 Ko et 200 utilisateurs au maximum). La première ligne contient les noms de colonnes :

   | Colonne | Contenu |
   |---|---|
   | `email` | Adresse e-mail, unique (obligatoire) |
   | `prenom` | Prénom (obligatoire) |
   | `nom` | Nom (obligatoire) |
   | `groupe` | Pour un étudiant : nom exact d'un groupe existant (obligatoire). Pour un professeur : laisser vide, ses groupes lui sont attribués ensuite |
   | `niveau` | Facultatif : `0` ou vide pour un étudiant, `1` pour un professeur. Un administrateur ne peut pas être importé |

   ```csv
   email,prenom,nom,groupe,niveau
   lea.martin@exemple.fr,Léa,Martin,Web A,0
   paul.durand@exemple.fr,Paul,Durand,,1
   ```
3. Dans **Utilisateurs**, cliquez sur **Importer un fichier CSV**, choisissez le fichier puis **Importer**.
4. Lisez le bilan :
   - **Comptes créés** : chaque compte avec son **mot de passe temporaire**. Notez-les et transmettez-les maintenant : ils ne sont affichés qu'une seule fois. La personne devra choisir son mot de passe personnel à sa première connexion : tant qu'elle ne l'a pas fait, la colonne **Accès** de la liste des utilisateurs indique « Modification requise » (puis « Mot de passe défini »).
   - **Lignes refusées** : numéro de la ligne dans le fichier et motifs (adresse invalide, groupe inconnu, rôle non autorisé…). Corrigez ces lignes et importez-les de nouveau : les autres comptes sont déjà créés.
5. Une adresse déjà utilisée par un compte n'est jamais créée une deuxième fois. Une adresse écrite sur plusieurs lignes du fichier fait refuser **toutes** ces lignes : gardez la bonne ligne, supprimez les autres, puis importez-la de nouveau.

Si le fichier entier est refusé (vide, mauvais format, colonnes manquantes ou inconnues, trop volumineux), aucun compte n'est créé et le message indique quoi corriger.

### Cours et groupes
Consultez les cours avec leur statut (**Brouillon** ou **Publié**) et leur nombre de groupes et de leçons. **Importer un cours (HTML et médias)** ouvre l'import (voir ci-dessous), **Aperçu** affiche un cours tel qu'il a été importé, brouillon compris, et **Publier** le rend visible aux élèves de ses groupes en leur envoyant une notification. Une nouvelle publication ne crée pas de notification en double ; **Dépublier** masque le cours sans effacer les notifications déjà reçues.

**Date d'ouverture par groupe** : en associant un cours à un groupe, choisissez si besoin la date et l'heure d'ouverture (heure de Paris ; vide = ouvert tout de suite). Le tableau **Ouverture des cours par groupe** montre l'état de chaque cours pour chaque groupe (**Brouillon**, **Ouvert** ou **Ouvre le …**) : modifiez la date puis cliquez sur **Enregistrer**, ou cliquez sur **Ouvrir maintenant**. Chaque groupe peut avoir sa propre heure ; les élèves sont prévenus à l'ouverture, et d'un report si le cours est déjà publié.

**Supprimer un groupe** : seul un groupe **sans élève** peut être supprimé. S'il en compte encore, la suppression est refusée et le message indique combien d'élèves y restent : changez-les d'abord de groupe depuis la page **Utilisateurs**. Un groupe vide supprimé perd ses professeurs et ses cours ; aucun compte n'est supprimé.

**Copier une leçon** : dans l'aperçu d'un cours, **Dupliquer cette leçon** n'est proposé que pour un cours en **brouillon**. La copie est refusée dans un cours publié, et dans un brouillon que des élèves ont déjà commencé (par exemple un cours dépublié), car elle s'insérerait dans leur parcours : leur progression baisserait et les étapes suivantes, QCM réussis compris, se verrouilleraient. Pour préparer une nouvelle version d'un cours suivi, utilisez **Dupliquer ce cours** : la copie est un brouillon sans élève.

**Professeurs des groupes** : un professeur ne voit que les groupes que vous lui attribuez. Choisissez un professeur et un groupe, puis cliquez sur **Attribuer le groupe** ; le tableau liste les groupes de chaque professeur, et **Retirer** lui enlève un groupe (les élèves et leurs résultats ne changent pas). Supprimer un groupe le retire aussi à ses professeurs et à ses cours, sans supprimer les comptes des élèves.

Après chaque action, un message confirme le résultat ou explique le refus. Si une page affiche « Le formulaire a expiré ou ne vient pas de cette page », rechargez-la puis recommencez : chaque formulaire de l'administration contient un jeton de sécurité, qui empêche un autre site de les envoyer à votre place.

### Importer un cours (HTML et médias)
1. Préparez le fichier HTML du cours, enregistré en **UTF-8**, avec l'extension `.html` (1 Mo au maximum). Chaque leçon est une balise `<section data-lesson="Titre de la leçon">`, dans l'ordre du cours (50 leçons au maximum) ; sans ces balises, tout le fichier forme une seule leçon, qui prend le titre du cours. Quand le fichier a des leçons, rien ne doit se trouver en dehors d'elles. Une balise `<script>`, `<iframe>`, `<style>`… jamais fermée fait refuser le fichier.
2. Citez chaque image ou vidéo par son **seul nom de fichier**, écrit exactement comme le fichier (majuscules comprises) :

   ```html
   <section data-lesson="Les variables">
     <p>Une variable garde une valeur.</p>
     <img src="schema.png" alt="Schéma d'une variable">
   </section>
   <section data-lesson="En vidéo">
     <video src="demo.mp4"></video>
   </section>
   ```
3. Dans **Cours et groupes**, cliquez sur **Importer un cours (HTML et médias)**. Renseignez le titre (obligatoire), la catégorie et la description (facultatives), puis cochez les groupes du cours (facultatif : le cours pourra être associé plus tard).
4. Choisissez le fichier HTML, puis, dans le champ des médias, **toutes** les images et vidéos qu'il cite (20 fichiers au maximum) :
   - images **PNG** (`.png`, 5 Mo au maximum chacune) ;
   - vidéos **MP4** (`.mp4`, 50 Mo au maximum chacune) ;
   - 200 Mo au total par envoi.

   Les formats JPG, JPEG, WebP, GIF et SVG ne sont pas acceptés.
5. Cliquez sur **Vérifier et importer** et lisez le bilan : chaque fichier est **Accepté** ou **Refusé**, avec ses motifs. Au moindre refus, **rien n'est créé** : corrigez les fichiers, puis renvoyez-les tous.

L'import est refusé si :
- un média cité par le HTML n'a pas été envoyé, ou si un média envoyé n'est cité nulle part ;
- le HTML cite une adresse externe (`https://…`) ou un chemin (`../image.png`, `/dossier/image.png`) : seuls les médias envoyés avec le cours sont acceptés ;
- deux médias portent le même nom (sans tenir compte des majuscules) ou ont exactement le même contenu ;
- un fichier est vide, trop volumineux, d'un format non accepté, ou si son contenu ne correspond pas à son extension (une image renommée en `.mp4`, par exemple) ;
- un nom de fichier contient autre chose que des lettres sans accent, des chiffres, « . », « _ » et « - ».

Pour la sécurité des élèves, les scripts, les attributs `on…` (`onclick`, `onerror`…), les styles, les cadres (`<iframe>`) et les liens `javascript:` sont **retirés** du HTML : le bilan indique ce qui a été retiré. Les liens vers des sites web (`https://…`) et les adresses e-mail (`mailto:`) sont conservés.

Le cours importé est un **brouillon** : il n'est visible par aucun élève et aucune notification n'est envoyée. Vérifiez-le avec **Aperçu**, puis publiez-le depuis **Cours et groupes** quand il est prêt.

### Leçons et QCM
Les leçons d'un cours viennent de son fichier HTML (voir **Importer un cours** ci-dessus). Les QCM s'importent depuis un fichier JSON (ci-dessous).

### Importer un QCM (JSON)
1. Choisissez un cours qu'**aucun élève n'a encore commencé** (aucune leçon terminée, aucun QCM tenté), qu'il soit en brouillon ou publié. Un cours déjà commencé apparaît dans la liste, grisé, avec la mention « import impossible », même s'il a été dépublié : un nouveau QCM s'insérerait dans le parcours des élèves, ferait baisser leur progression et verrouillerait de nouveau les étapes qu'ils ont faites. Pour ajouter un QCM à un cours suivi, dupliquez le cours (la copie est un brouillon) et importez le QCM dans la copie. Si le cours est publié, ses élèves reçoivent une notification « Nouveau QCM ».
2. Préparez le fichier, enregistré en **UTF-8** avec l'extension `.json` (256 Ko au maximum) :

   ```json
   {
     "title": "QCM — Boucles",
     "after_lesson": "Les boucles",
     "pass_threshold": 70,
     "retakable": true,
     "questions": [
       {
         "question": "Que vaut list(range(3)) ?",
         "multiple": false,
         "lesson": "Les boucles",
         "answers": ["[0, 1, 2]", "[1, 2, 3]"],
         "correct": ["[0, 1, 2]"]
       }
     ]
   }
   ```

   | Champ | Contenu |
   |---|---|
   | `title` | Titre du QCM (obligatoire), différent de ceux des autres QCM du cours |
   | `after_lesson` | Facultatif : titre exact de la leçon après laquelle placer le QCM. Sans ce champ, le QCM est placé à la fin du cours : c'est le QCM final |
   | `pass_threshold` | Facultatif : pourcentage de réussite, de 0 à 100 (70 par défaut) |
   | `retakable` | Facultatif : `true` (par défaut) pour autoriser plusieurs tentatives, `false` pour une seule |
   | `questions` | 1 à 100 questions, posées dans l'ordre du fichier |
   | `question` | Énoncé (obligatoire), différent de celui des autres questions |
   | `multiple` | Facultatif : `false` (par défaut) pour une seule bonne réponse, `true` pour plusieurs |
   | `code` | Facultatif : extrait de code affiché sous l'énoncé |
   | `lesson` | Facultatif : titre exact de la leçon du cours dont vient la question |
   | `answers` | 2 à 10 réponses différentes, affichées dans cet ordre |
   | `correct` | Bonnes réponses, recopiées **à l'identique** de `answers` (majuscules comprises) : une seule si `multiple` vaut `false`, au moins une sinon |
3. Dans **Leçons et QCM**, cliquez sur **Importer un QCM**, choisissez le cours et le fichier, puis **Vérifier et importer**.
4. Lisez le bilan :
   - **QCM importé** : nombre de questions et de réponses, place du QCM dans le cours, et lien **Voir les questions et les réponses importées** pour tout vérifier, bonnes réponses comprises. Cet aperçu n'est visible que par les administrateurs.
   - **Import refusé** : aucune question n'est enregistrée. Chaque erreur indique où la trouver (par exemple « Question 3 · champ `correct` · élément 2 ») ; corrigez-les toutes, puis importez de nouveau le fichier.

Le fichier est refusé s'il contient un champ inconnu (souvent une faute de frappe), une valeur du mauvais type (`"70"` au lieu de `70`, `1` au lieu de `true`), un texte vide, une réponse en double, une bonne réponse absente de `answers`, ou une leçon introuvable ou dont le titre est porté par plusieurs leçons. Les élèves ne voient le QCM qu'une fois le cours publié, et ne découvrent les bonnes réponses qu'après avoir soumis leur tentative. Si un élève commence le cours pendant votre import, l'import est annulé et un message vous l'indique.

### Notes et résultats
Tableau des étudiants avec cours, score et statut :
- **Réussi** / **Échoué** : QCM soumis, selon le seuil ;
- **En cours** : tentative commencée, non soumise ;
- **Non commencé** : aucune tentative.

Le filtre **Tous les statuts** restreint la liste.

### Tickets d'assistance
1. Retrouvez un ticket : tapez dans la recherche sa **référence** (`TK-007`, le dièse est facultatif), un mot de son **sujet** ou le **nom du demandeur**, puis **Rechercher**. Les boutons **Actifs**, **Résolus**, **Archivés** et **Tous** filtrent la liste ; le nombre affiché sur chacun est celui des tickets trouvés dans ce statut, et le bouton coloré est le filtre en cours. La recherche et le filtre restent quand vous rechargez la page, ouvrez un ticket puis revenez. La recherche ignore la casse mais pas les accents (« Léa » ne se trouve pas avec « lea »). Si rien ne correspond, la page le dit et propose d'effacer la recherche ou de voir les tickets trouvés dans les autres statuts.
2. Ouvrez un ticket (toute la ligne est cliquable) pour lire la demande. Le titre de la page indique son état : **Répondre au ticket** (actif), **Ticket résolu** ou **Ticket archivé**.
3. Rédigez votre réponse et cliquez sur **Envoyer la réponse** : l'auteur est prévenu et le ticket reste **Actif**. Une fois le problème traité, cliquez sur **Résoudre le ticket** et confirmez : le ticket passe à **Résolu** et n'accepte plus de réponse.
4. Depuis un ticket résolu, confirmez **Archiver le ticket** pour le déplacer dans les tickets archivés. Le ticket et ses messages restent conservés ; aucune suppression définitive n'est proposée.
5. Depuis un ticket archivé, confirmez **Restaurer le ticket** pour le remettre parmi les tickets résolus, avec tout son historique. L'auteur du ticket le voit toujours au statut **Résolu**.
6. Le lien en bas du ticket (« ← Retour aux tickets actifs · recherche « … » ») ramène à la même liste, filtre et recherche compris. Les dates sont en heure de Paris (« 14/12/2026 à 10:05 »).

## 4. Espace professeur

Le professeur suit les élèves des groupes que l'administrateur lui a attribués : il ne voit pas les autres groupes et ne peut pas s'attribuer un groupe lui-même. Sans groupe attribué, ses pages sont vides.

### Tableau de bord
- Indicateurs clés : élèves suivis, groupes attribués, QCM consultés, progression moyenne.
- **Suivi de mes élèves** : résultats récents de vos groupes. **Progression** est l'avancement de l'élève dans le cours (étapes terminées sur étapes du cours, par exemple 3 sur 4 = 75 %) ; **Note du QCM** est son meilleur score au QCM, affiché à part ; **Résultat** indique Réussi ou Échoué. Seuls les QCM soumis y figurent : un élève qui n'a pas encore passé le QCM apparaît dans **Mes élèves**, avec sa progression.
- **Accès rapides** : **Voir mes élèves** et **Voir les résultats**.
- **Progression des groupes** : avancement de chacun de vos groupes.
- La barre de recherche permet de retrouver un élève ou un groupe.

### Mes groupes
Une carte par groupe attribué par l'administrateur, avec son nombre d'élèves et la liste de ses cours (les brouillons sont signalés ; un groupe sans cours l'indique). Le seul lien **Voir les élèves** de la carte ouvre la liste des élèves de ce groupe.

### Notes et résultats
Tableau **Résultats de mes élèves** avec élève, cours, score et statut :
- **Réussi** / **Échoué** : QCM soumis, selon le seuil ;
- **En cours** : tentative commencée, non soumise ;
- **Non commencé** : aucune tentative.

Le filtre **Tous les statuts** restreint la liste.

### Mes élèves
Liste des élèves de vos groupes, avec leur groupe, le cours et leur progression. Le sélecteur **Filtrer par groupe** affiche le groupe filtré (**Voir les élèves** d'un groupe l'a déjà sélectionné) ; choisissez un autre groupe, ou **Tous les groupes** pour revoir tous vos élèves. La recherche se combine avec le groupe, et l'adresse de la page garde les deux : actualiser la page ne les perd pas. Les élèves des autres groupes ne sont jamais visibles, et leur adresse e-mail n'est pas affichée.

### Cours suivis
Cours attribués à vos groupes, avec le nombre de leçons, d'élèves et la progression moyenne. Un cours en **brouillon** apparaît avec 0 % : il n'est pas encore visible par les élèves. Vous voyez tous les cours attribués à vos groupes, brouillons compris, y compris ceux importés par un autre professeur ou par un administrateur.

### Importer un cours
Depuis **Cours suivis**, cliquez sur **Importer un cours**. Le formulaire est le même que celui de l'administrateur (fichier HTML et médias PNG et MP4, voir **Importer un cours** dans l'espace administrateur), mais il ne propose que **vos** groupes : cochez-en au moins un.
- Le cours est créé en **brouillon** : un administrateur le publie ensuite pour vos élèves.
- Si aucun groupe ne vous est attribué, la page l'indique et aucun import n'est possible : demandez à un administrateur de vous attribuer un groupe.
- Vous ne pouvez pas modifier ni publier un cours importé : adressez-vous à un administrateur.

### Assistance
**Mes tickets** liste vos demandes d'assistance et leur statut (**Actif** ou **Résolu**).
1. Cliquez sur **+ Nouveau ticket**, renseignez le sujet (5 à 150 caractères), la catégorie et la description (10 à 5 000 caractères), puis **Soumettre**.
2. Cliquez sur le sujet d'un ticket pour lire vos messages et les **réponses de l'administrateur**. Les dates sont en heure de Paris.

Seul l'administrateur répond aux tickets et les passe à **Résolu**. Vous ne voyez jamais les tickets des autres utilisateurs.

### Autres options
- **Mode sombre** : bascule l'affichage clair / sombre.
- **Déconnexion** : ferme votre session.

## 5. Questions fréquentes

*(À compléter après les premiers retours d'utilisateurs.)*

| Question | Réponse |
|---|---|
| Je ne reçois pas l'e-mail de réinitialisation | Aucun e-mail n'est envoyé : demandez à votre administrateur de réinitialiser votre mot de passe (voir « Mot de passe oublié ») |
| Mon cours est à 100 % mais je n'ai pas de certificat | Le certificat est délivré quand le cours a un QCM final réussi ; un cours sans QCM final s'affiche « Terminé », sans certificat |
| Une leçon est verrouillée | Terminez d'abord les étapes précédentes du cours (leçons terminées, QCM réussi) |
| La vidéo ne se lance pas | Créez un ticket depuis **Assistance** |
