"""Textes des messages d'erreur et d'information des formulaires."""

LOGIN_MISSING_FIELDS_ERROR = (
    "Veuillez renseigner votre adresse e-mail et votre mot de passe."
)
LOGIN_NOT_ACTIVE_ERROR = "La connexion n'est pas encore activée."
# Même message pour une adresse inconnue et un mauvais mot de passe : il ne
# dit jamais si le compte existe.
LOGIN_INVALID_CREDENTIALS_ERROR = "Adresse e-mail ou mot de passe incorrect."
LOGIN_INVALID_ROLE_ERROR = "Votre compte possède un rôle invalide."
# Jeton anti-CSRF absent ou faux (page trop ancienne, ou envoi depuis un
# autre site) : la page réaffichée porte un jeton valide.
LOGIN_INVALID_FORM_ERROR = (
    "La page de connexion a expiré. Veuillez saisir de nouveau vos "
    "identifiants."
)
# {minutes} : attente arrondie à la minute supérieure (en-tête Retry-After).
LOGIN_THROTTLED_ERROR = (
    "Trop de tentatives de connexion. Pour protéger les comptes, "
    "réessayez dans {minutes} min."
)
LOGIN_UNAVAILABLE_ERROR = (
    "La connexion est momentanément indisponible. "
    "Réessayez dans quelques instants."
)

PASSWORD_RESET_MISSING_EMAIL_ERROR = (
    "Veuillez renseigner votre adresse e-mail."
)
PASSWORD_RESET_NOT_ACTIVE_MESSAGE = (
    "Aucun lien n'est envoyé par e-mail : demandez à votre administrateur "
    "de réinitialiser votre mot de passe. Il vous remettra un mot de passe "
    "temporaire, à remplacer dès votre prochaine connexion."
)

REGISTRATION_MISSING_FIELDS_ERROR = "Veuillez remplir tous les champs."
REGISTRATION_PASSWORD_MISMATCH_ERROR = (
    "Les mots de passe ne correspondent pas."
)
REGISTRATION_NOT_ACTIVE_ERROR = "L'inscription n'est pas encore activée."

# Premier mot de passe (compte importé avec un mot de passe temporaire).
FIRST_PASSWORD_MISSING_FIELDS_ERROR = (
    "Veuillez saisir le nouveau mot de passe et sa confirmation."
)
FIRST_PASSWORD_MISMATCH_ERROR = (
    "Le mot de passe et sa confirmation ne sont pas identiques."
)
FIRST_PASSWORD_TOO_SHORT_ERROR = (
    "Le mot de passe doit contenir au moins {min_length} caractères."
)
FIRST_PASSWORD_TOO_LONG_ERROR = (
    "Le mot de passe ne peut pas dépasser {max_length} caractères."
)
FIRST_PASSWORD_WEAK_ERROR = (
    "Le mot de passe doit contenir au moins une lettre et un chiffre."
)
FIRST_PASSWORD_SAME_AS_TEMPORARY_ERROR = (
    "Le nouveau mot de passe doit être différent du mot de passe temporaire."
)
FIRST_PASSWORD_INVALID_FORM_ERROR = (
    "Le formulaire n'est plus valide : saisissez de nouveau votre mot de "
    "passe."
)

SUPPORT_MISSING_FIELDS_ERROR = (
    "Veuillez renseigner le sujet, la catégorie et la description."
)

# Import CSV des utilisateurs (espace administrateur) : erreurs du fichier.
USER_IMPORT_MISSING_FILE_ERROR = "Veuillez choisir un fichier CSV."
USER_IMPORT_NOT_CSV_ERROR = "Le fichier doit avoir l'extension .csv."
USER_IMPORT_TOO_LARGE_ERROR = (
    "Le fichier est trop volumineux : {max_kilobytes} Ko au maximum."
)
USER_IMPORT_EMPTY_FILE_ERROR = "Le fichier est vide."
USER_IMPORT_NOT_UTF8_ERROR = (
    "Le fichier doit être enregistré en UTF-8 (« CSV UTF-8 » dans le tableur)."
)
USER_IMPORT_MALFORMED_ERROR = (
    "Le fichier n'est pas un CSV valide (ligne {line_number}) : "
    "vérifiez les guillemets et les séparateurs."
)
USER_IMPORT_MISSING_COLUMNS_ERROR = (
    "Colonnes obligatoires manquantes : {columns}."
)
USER_IMPORT_UNKNOWN_COLUMNS_ERROR = "Colonnes non reconnues : {columns}."
USER_IMPORT_DUPLICATE_COLUMNS_ERROR = "Colonnes en double : {columns}."
USER_IMPORT_NO_ROWS_ERROR = (
    "Le fichier ne contient aucune ligne d'utilisateur sous l'en-tête."
)
USER_IMPORT_TOO_MANY_ROWS_ERROR = (
    "Le fichier contient plus de {max_rows} utilisateurs : "
    "découpez-le en plusieurs fichiers."
)

# Import CSV des utilisateurs : motifs de rejet d'une ligne.
USER_IMPORT_COLUMN_COUNT_REASON = (
    "Nombre de valeurs incorrect : {found} au lieu de {expected}."
)
USER_IMPORT_MISSING_EMAIL_REASON = "L'adresse e-mail est obligatoire."
USER_IMPORT_INVALID_EMAIL_REASON = "L'adresse e-mail n'est pas valide."
USER_IMPORT_MISSING_FIRST_NAME_REASON = "Le prénom est obligatoire."
USER_IMPORT_MISSING_LAST_NAME_REASON = "Le nom est obligatoire."
USER_IMPORT_TOO_LONG_REASON = (
    "La colonne « {column} » dépasse {max_length} caractères."
)
USER_IMPORT_ADMIN_LEVEL_REASON = (
    "Le niveau 2 (administrateur) ne peut pas être importé."
)
USER_IMPORT_INVALID_LEVEL_REASON = (
    "Le niveau doit valoir 0 (étudiant) ou 1 (professeur)."
)
USER_IMPORT_MISSING_GROUP_REASON = (
    "Le groupe est obligatoire pour un étudiant."
)
USER_IMPORT_UNKNOWN_GROUP_REASON = (
    "Le groupe « {group_name} » n'existe pas : créez-le d'abord."
)
USER_IMPORT_TEACHER_GROUP_REASON = (
    "Un professeur n'a pas de groupe dans l'import : laissez la colonne "
    "« groupe » vide (ses groupes lui sont attribués par l'administrateur)."
)
USER_IMPORT_DUPLICATE_IN_FILE_REASON = (
    "Adresse e-mail présente plusieurs fois dans le fichier (lignes "
    "{line_numbers}) : aucune de ces lignes n'est importée."
)
USER_IMPORT_ALREADY_EXISTS_REASON = (
    "Un compte existe déjà avec cette adresse e-mail."
)

# Import d'un cours HTML et de ses médias (SCRUM-13) : erreurs du formulaire.
COURSE_IMPORT_MISSING_TITLE_ERROR = "Le titre du cours est obligatoire."
COURSE_IMPORT_TITLE_TOO_LONG_ERROR = (
    "Le titre du cours dépasse {max_length} caractères."
)
COURSE_IMPORT_DESCRIPTION_TOO_LONG_ERROR = (
    "La description du cours dépasse {max_length} caractères."
)
COURSE_IMPORT_CATEGORY_TOO_LONG_ERROR = (
    "La catégorie du cours dépasse {max_length} caractères."
)
COURSE_IMPORT_MISSING_GROUP_ERROR = (
    "Choisissez au moins un de vos groupes pour ce cours."
)
COURSE_IMPORT_UNKNOWN_GROUP_ERROR = "Un des groupes choisis n'existe pas."
COURSE_IMPORT_TOO_MANY_MEDIA_ERROR = (
    "Trop de médias : {max_media} fichiers au maximum par import."
)
COURSE_IMPORT_CSRF_ERROR = (
    "Le formulaire a expiré ou ne vient pas de cette page : "
    "rechargez la page puis recommencez l'import."
)
COURSE_IMPORT_REQUEST_TOO_LARGE_ERROR = (
    "L'envoi dépasse {max_megabytes} Mo au total : "
    "réduisez la taille ou le nombre des médias."
)
COURSE_IMPORT_STORAGE_ERROR = (
    "L'enregistrement du cours a échoué : aucun cours n'a été créé. "
    "Réessayez, puis prévenez l'équipe technique si l'erreur persiste."
)
COURSE_IMPORT_ALREADY_SUBMITTED_ERROR = (
    "Ce formulaire d'import a déjà été envoyé (page rechargée ou envoyée "
    "deux fois) : aucun nouveau cours n'a été créé. Vérifiez la liste des "
    "cours, puis, pour un autre import, choisissez de nouveau les fichiers."
)

# Import d'un cours : motifs de refus d'un fichier (HTML ou média).
COURSE_IMPORT_MISSING_HTML_REASON = "Veuillez choisir le fichier HTML du cours."
COURSE_IMPORT_UNSAFE_NAME_REASON = (
    "Nom de fichier refusé : lettres, chiffres, « . », « _ » et « - » "
    "seulement, sans dossier ni « .. »."
)
COURSE_IMPORT_NOT_HTML_REASON = (
    "Le fichier du cours doit avoir l'extension .html."
)
COURSE_IMPORT_FILE_TOO_LARGE_REASON = (
    "Fichier trop volumineux : {max_megabytes} Mo au maximum pour ce format."
)
COURSE_IMPORT_EMPTY_FILE_REASON = "Fichier vide."
COURSE_IMPORT_NOT_UTF8_REASON = (
    "Le fichier HTML doit être enregistré en UTF-8."
)
COURSE_IMPORT_BINARY_HTML_REASON = (
    "Le fichier n'est pas un document HTML (contenu binaire)."
)
COURSE_IMPORT_EMPTY_HTML_REASON = (
    "Le fichier HTML ne contient aucun texte ni média à afficher."
)
COURSE_IMPORT_CONTENT_OUTSIDE_LESSON_REASON = (
    "Du contenu se trouve hors des balises <section data-lesson> : "
    "placez tout le cours dans ses leçons."
)
COURSE_IMPORT_NESTED_LESSON_REASON = (
    "La leçon « {detail} » est placée dans une autre leçon."
)
COURSE_IMPORT_MISSING_LESSON_TITLE_REASON = (
    "Une balise <section data-lesson> n'a pas de titre."
)
COURSE_IMPORT_LESSON_TITLE_TOO_LONG_REASON = (
    "Le titre de leçon « {detail}… » dépasse {max_length} caractères."
)
COURSE_IMPORT_EMPTY_LESSON_REASON = "La leçon « {detail} » est vide."
COURSE_IMPORT_INVALID_LESSON_KIND_REASON = (
    "La leçon « {detail} » a un data-kind inconnu : seuls « remedial » "
    "(rattrapage) et « bonus » sont acceptés."
)
COURSE_IMPORT_MISSING_UNLOCK_THRESHOLD_REASON = (
    "La leçon spéciale « {detail} » n'a pas de seuil : ajoutez "
    "data-unlock-threshold, un entier de 0 à 100."
)
COURSE_IMPORT_INVALID_UNLOCK_THRESHOLD_REASON = (
    "Le seuil data-unlock-threshold de la leçon « {detail} » doit être un "
    "entier de 0 à 100."
)
COURSE_IMPORT_UNEXPECTED_UNLOCK_THRESHOLD_REASON = (
    "La leçon « {detail} » a un seuil data-unlock-threshold sans data-kind : "
    "un seuil n'est accepté que pour une leçon de rattrapage ou bonus."
)
COURSE_IMPORT_DUPLICATE_SPECIAL_LESSON_REASON = (
    "Le cours contient plusieurs leçons « {detail} » : une seule leçon de "
    "rattrapage et une seule leçon bonus sont acceptées."
)
COURSE_IMPORT_NO_NORMAL_LESSON_REASON = (
    "Le cours doit contenir au moins une leçon normale (sans data-kind)."
)
COURSE_IMPORT_TOO_MANY_LESSONS_REASON = (
    "Le cours contient {detail} leçons : {max_lessons} au maximum."
)
COURSE_IMPORT_UNCLOSED_REMOVED_ELEMENT_REASON = (
    "La balise {detail} n'est jamais fermée : tout ce qui la suit serait "
    "perdu. Fermez-la ou retirez-la du fichier."
)
COURSE_IMPORT_EXTERNAL_REFERENCE_REASON = (
    "Référence externe non autorisée : « {reference} » (seuls les médias "
    "envoyés avec le cours sont acceptés)."
)
COURSE_IMPORT_INVALID_REFERENCE_REASON = (
    "Référence refusée : « {reference} » n'est pas un simple nom de fichier."
)
COURSE_IMPORT_MISSING_MEDIA_REASON = (
    "Média introuvable : « {reference} » est cité par le HTML mais n'a pas "
    "été envoyé (la casse compte)."
)
COURSE_IMPORT_IMAGE_EXPECTED_REASON = (
    "Le média « {reference} » est cité comme une image (<img> ou poster) : "
    "il doit être une image PNG."
)
COURSE_IMPORT_VIDEO_EXPECTED_REASON = (
    "Le média « {reference} » est cité comme une vidéo (<video> ou "
    "<source>) : il doit être une vidéo MP4."
)
COURSE_IMPORT_UNSUPPORTED_MEDIA_REASON = (
    "Format non autorisé : seuls les fichiers .png (images) et .mp4 "
    "(vidéos) sont acceptés."
)
COURSE_IMPORT_TYPE_MISMATCH_REASON = (
    "Le contenu du fichier ne correspond pas à son extension {extension}."
)
COURSE_IMPORT_DUPLICATE_NAME_REASON = (
    "Nom de fichier envoyé plusieurs fois (la casse ne compte pas) : "
    "aucun de ces fichiers n'est accepté."
)
COURSE_IMPORT_DUPLICATE_CONTENT_REASON = (
    "Même contenu que « {other_name} » : envoyez chaque média une seule fois."
)
COURSE_IMPORT_UNREFERENCED_MEDIA_REASON = (
    "Ce média n'est cité par aucune balise du fichier HTML."
)

# Import d'un QCM (SCRUM-14) : erreurs du fichier entier.
QUIZ_IMPORT_MISSING_FILE_ERROR = "Veuillez choisir le fichier JSON du QCM."
QUIZ_IMPORT_NOT_JSON_ERROR = "Le fichier du QCM doit avoir l'extension .json."
QUIZ_IMPORT_TOO_LARGE_ERROR = (
    "Le fichier du QCM est trop volumineux : {max_kilobytes} Ko au maximum."
)
QUIZ_IMPORT_EMPTY_FILE_ERROR = "Le fichier du QCM est vide."
QUIZ_IMPORT_NOT_UTF8_ERROR = (
    "Le fichier du QCM doit être enregistré en UTF-8."
)
QUIZ_IMPORT_INVALID_JSON_ERROR = (
    "Le fichier n'est pas un JSON valide (ligne {line}, colonne {column}) : "
    "vérifiez les virgules, les guillemets, les crochets et les accolades."
)
QUIZ_IMPORT_TOO_DEEP_ERROR = (
    "Le fichier JSON est trop imbriqué pour décrire un QCM."
)
QUIZ_IMPORT_DUPLICATE_KEY_ERROR = (
    "Le champ « {field} » est écrit deux fois dans un même objet : "
    "gardez-en un seul."
)
QUIZ_IMPORT_NUMBER_TOO_LONG_ERROR = (
    "Le fichier contient un nombre entier démesuré, qui ne peut appartenir à "
    "aucun champ d'un QCM."
)
QUIZ_IMPORT_NOT_A_NUMBER_ERROR = (
    "Les valeurs NaN et Infinity ne sont pas acceptées dans un QCM."
)
QUIZ_IMPORT_LONE_SURROGATE_ERROR = (
    "Le fichier contient un caractère Unicode invalide : une séquence "
    "d'échappement isolée entre \\uD800 et \\uDFFF."
)
QUIZ_IMPORT_NOT_OBJECT_ERROR = (
    "Le fichier doit contenir un seul objet JSON, entre accolades, qui décrit "
    "le QCM."
)
QUIZ_IMPORT_CSRF_ERROR = (
    "Le formulaire d'import du QCM a expiré ou ne vient pas de cette page : "
    "rechargez la page puis recommencez."
)
QUIZ_IMPORT_STORAGE_ERROR = (
    "L'enregistrement du QCM a échoué : aucune question n'a été enregistrée. "
    "Réessayez, puis prévenez l'équipe technique si l'erreur persiste."
)
QUIZ_IMPORT_COURSE_CHANGED_ERROR = (
    "Le cours a été modifié pendant l'import : aucune question n'a été "
    "enregistrée, recommencez l'import."
)

# Import d'un QCM : erreurs du formulaire.
QUIZ_IMPORT_MISSING_COURSE_ISSUE = "Choisissez le cours du QCM."
QUIZ_IMPORT_UNKNOWN_COURSE_ISSUE = "Le cours choisi n'existe pas."
QUIZ_IMPORT_STARTED_COURSE_ISSUE = (
    "Des élèves ont déjà commencé ce cours (leçon terminée ou QCM tenté) : "
    "un nouveau QCM s'insérerait dans leur parcours, ferait baisser leur "
    "progression et reverrouillerait les étapes suivantes. Dupliquez le "
    "cours pour préparer une nouvelle version avec ce QCM."
)
QUIZ_IMPORT_COURSE_STARTED_MEANWHILE_ERROR = (
    "Un élève a commencé ce cours pendant l'import : aucune question n'a "
    "été enregistrée. Dupliquez le cours pour y ajouter ce QCM."
)
QUIZ_IMPORT_DUPLICATE_TITLE_ISSUE = (
    "Ce cours a déjà un QCM intitulé « {title} » : changez le titre ou "
    "vérifiez qu'il n'a pas déjà été importé."
)
QUIZ_ADDED_NOTIFICATION_TITLE = "Nouveau QCM : {title}."
QUIZ_ADDED_NOTIFICATION_MESSAGE = (
    "Un nouveau QCM est disponible dans votre cours."
)

# Import d'un QCM : erreurs du contenu (leur emplacement est affiché à part).
QUIZ_IMPORT_UNKNOWN_FIELD_ISSUE = (
    "Champ inconnu : « {field} » (vérifiez son orthographe)."
)
QUIZ_IMPORT_MISSING_FIELD_ISSUE = "Champ obligatoire absent : « {field} »."
QUIZ_IMPORT_TEXT_EXPECTED_ISSUE = (
    "« {field} » doit être un texte entre guillemets."
)
QUIZ_IMPORT_INTEGER_EXPECTED_ISSUE = (
    "« {field} » doit être un nombre entier, sans guillemets."
)
QUIZ_IMPORT_BOOLEAN_EXPECTED_ISSUE = "« {field} » doit valoir true ou false."
QUIZ_IMPORT_LIST_EXPECTED_ISSUE = (
    "« {field} » doit être une liste, entre crochets."
)
QUIZ_IMPORT_OBJECT_EXPECTED_ISSUE = (
    "Chaque question doit être un objet JSON, entre accolades."
)
QUIZ_IMPORT_EMPTY_TEXT_ISSUE = "« {field} » ne peut pas être vide."
QUIZ_IMPORT_TEXT_TOO_LONG_ISSUE = (
    "« {field} » dépasse {max_length} caractères."
)
QUIZ_IMPORT_THRESHOLD_RANGE_ISSUE = (
    "« pass_threshold » doit être compris entre 0 et 100."
)
QUIZ_IMPORT_NO_QUESTIONS_ISSUE = "Le QCM doit contenir au moins une question."
QUIZ_IMPORT_TOO_MANY_QUESTIONS_ISSUE = (
    "Le QCM contient {count} questions : {max_questions} au maximum."
)
QUIZ_IMPORT_ANSWER_COUNT_ISSUE = (
    "Une question doit proposer entre {min_answers} et {max_answers} "
    "réponses ({count} ici)."
)
QUIZ_IMPORT_DUPLICATE_ANSWER_ISSUE = (
    "La réponse « {answer} » est proposée plusieurs fois."
)
QUIZ_IMPORT_DUPLICATE_QUESTION_ISSUE = (
    "Même énoncé que la question {other_number} : chaque question doit être "
    "unique."
)
QUIZ_IMPORT_NO_CORRECT_ISSUE = (
    "Indiquez au moins une bonne réponse dans « correct »."
)
QUIZ_IMPORT_SINGLE_CHOICE_ISSUE = (
    "Question à choix unique (« multiple » vaut false) : exactement une bonne "
    "réponse attendue, {count} indiquée(s)."
)
QUIZ_IMPORT_UNKNOWN_CORRECT_ISSUE = (
    "La bonne réponse « {answer} » ne figure pas dans « answers » : le texte "
    "doit être identique."
)
QUIZ_IMPORT_DUPLICATE_CORRECT_ISSUE = (
    "La bonne réponse « {answer} » est indiquée plusieurs fois."
)
QUIZ_IMPORT_UNKNOWN_LESSON_ISSUE = (
    "Aucune leçon de ce cours ne s'intitule « {title} »."
)
QUIZ_IMPORT_AMBIGUOUS_LESSON_ISSUE = (
    "Plusieurs leçons de ce cours s'intitulent « {title} » : le QCM ne peut "
    "pas savoir laquelle est visée."
)
QUIZ_IMPORT_SPECIAL_LESSON_ISSUE = (
    "« {title} » est une leçon de rattrapage ou bonus, hors du parcours : "
    "un QCM ne peut pas être placé après elle."
)

QUIZ_ATTEMPT_CSRF_ERROR = (
    "Le formulaire du QCM a expiré ou ne vient pas de cette page : "
    "rechargez la page puis recommencez."
)
QUIZ_ATTEMPT_NOT_STARTABLE_ERROR = (
    "Ce QCM n'est pas repassable : vous avez déjà soumis une tentative."
)
QUIZ_ATTEMPT_CLOSED_ERROR = (
    "Cette tentative a déjà été soumise, par exemple depuis un autre "
    "onglet : votre réponse n'a pas été enregistrée."
)
QUIZ_ATTEMPT_INVALID_ANSWER_ERROR = (
    "Réponse refusée : cochez uniquement les réponses proposées, et une "
    "seule pour une question à choix unique."
)
QUIZ_ATTEMPT_STORAGE_ERROR = (
    "L'enregistrement a échoué : rien n'a été modifié. Réessayez dans un "
    "instant, puis prévenez l'équipe technique si l'erreur persiste."
)

# Lecture et validation d'une leçon (SCRUM-15)
LESSON_COMPLETED_MESSAGE = "Leçon enregistrée comme terminée."
LESSON_COMPLETION_CSRF_ERROR = (
    "Le formulaire de la leçon a expiré ou ne vient pas de cette page : "
    "rechargez la page puis recommencez."
)
LESSON_COMPLETION_STORAGE_ERROR = (
    "La leçon n'a pas pu être enregistrée comme terminée : rien n'a été "
    "modifié. Réessayez dans un instant, puis prévenez l'équipe technique "
    "si l'erreur persiste."
)

CSRF_FORM_ERROR = (
    "Le formulaire a expiré ou ne vient pas de cette page : rechargez la "
    "page puis recommencez."
)

# Actions de l'administrateur (SCRUM-36), affichées par flash après la
# redirection : jamais dans l'adresse, qu'un lien piégé pourrait remplir.
ADMIN_INVALID_FORM_ERROR = "Le formulaire envoyé est incomplet ou invalide."
ADMIN_STORAGE_ERROR = (
    "L'enregistrement a échoué : rien n'a été modifié. Réessayez, puis "
    "prévenez l'équipe technique si l'erreur persiste."
)
ADMIN_COURSE_NOT_FOUND_ERROR = "Ce cours n'existe pas."
ADMIN_COURSE_TITLE_ERROR = (
    "Le titre du cours est obligatoire ; titre, catégorie et description "
    "ne doivent pas dépasser leur longueur maximale."
)
ADMIN_COURSE_UPDATED_MESSAGE = "Les informations du cours ont été modifiées."
ADMIN_COURSE_DUPLICATED_MESSAGE = "Le cours a été copié en brouillon."
LESSON_EDIT_SUCCESS_MESSAGE = "La leçon a été modifiée."
LESSON_DUPLICATED_MESSAGE = "La leçon a été copiée dans son cours."
LESSON_DUPLICATION_ERROR = (
    "Seules les leçons du parcours peuvent être copiées."
)
LESSON_DUPLICATION_PUBLISHED_COURSE_ERROR = (
    "Copie impossible : ce cours est publié. Ajouter une leçon à son "
    "parcours ferait régresser la progression des élèves et verrouillerait "
    "les étapes suivantes, QCM réussis compris. Dupliquez plutôt le cours "
    "entier : la copie est un brouillon modifiable."
)
LESSON_DUPLICATION_STARTED_COURSE_ERROR = (
    "Copie impossible : des élèves ont déjà commencé ce cours (leçon "
    "terminée ou QCM tenté), même s'il est repassé en brouillon. Ajouter une "
    "leçon à son parcours ferait régresser leur progression. Dupliquez "
    "plutôt le cours entier : la copie est un brouillon modifiable."
)
LESSON_EDIT_INVALID_FORM_ERROR = (
    "Le titre et le contenu sont obligatoires et doivent respecter "
    "les limites de taille."
)
LESSON_EDIT_TOO_MANY_MEDIA_ERROR = (
    "Le nombre maximal de médias ajoutés est dépassé."
)
LESSON_EDIT_INVALID_MEDIA_ERROR = (
    "Un média est invalide. Seuls les fichiers PNG et MP4 valides sont acceptés."
)
LESSON_EDIT_UNKNOWN_MEDIA_ERROR = (
    "Le contenu référence un média absent ou d'un type incompatible."
)
ADMIN_COURSE_PUBLISHED_MESSAGE = "Le cours a été publié."
ADMIN_COURSE_UNPUBLISHED_MESSAGE = "Le cours a été dépublié."
ADMIN_GROUP_NAME_ERROR = (
    "Le nom du groupe est obligatoire et ne doit pas dépasser "
    "{max_length} caractères."
)
ADMIN_GROUP_DUPLICATE_ERROR = "Ce nom de groupe existe déjà."
ADMIN_GROUP_CREATED_MESSAGE = "Le groupe a été créé."
ADMIN_GROUP_NOT_FOUND_ERROR = "Ce groupe n'existe pas."
ADMIN_GROUP_DELETED_MESSAGE = "Le groupe a été supprimé."
ADMIN_GROUP_NOT_EMPTY_ERROR = (
    "Suppression refusée : {count} élève(s) appartiennent encore à ce "
    "groupe. Changez-les d'abord de groupe (page Utilisateurs) ; rien n'a "
    "été modifié."
)
ADMIN_ASSIGNMENT_NOT_FOUND_ERROR = (
    "Le groupe ou le cours sélectionné est introuvable."
)
ADMIN_ASSIGNMENT_DUPLICATE_ERROR = "Ce cours est déjà associé à ce groupe."
ADMIN_ASSIGNMENT_DONE_MESSAGE = "Le cours a été associé au groupe."
ADMIN_SCHEDULE_UPDATED_MESSAGE = (
    "L'horaire d'ouverture du cours a été mis à jour."
)
ADMIN_SCHEDULE_NOT_FOUND_ERROR = (
    "L'association entre ce groupe et ce cours est introuvable."
)
ADMIN_STUDENT_GROUP_CHANGED_MESSAGE = "Le groupe de l'élève a été changé."
ADMIN_STUDENT_GROUP_UNCHANGED_MESSAGE = "L'élève est déjà dans ce groupe."
ADMIN_STUDENT_GROUP_NOT_FOUND_ERROR = (
    "L'élève ou le groupe sélectionné est introuvable."
)
ADMIN_COURSE_REMOVED_MESSAGE = "Le cours a été retiré du groupe."
ADMIN_TEACHER_NOT_FOUND_ERROR = (
    "Le professeur ou le groupe sélectionné est introuvable."
)
ADMIN_TEACHER_ALREADY_ASSIGNED_ERROR = (
    "Ce professeur suit déjà ce groupe."
)
ADMIN_TEACHER_ASSIGNED_MESSAGE = "Le groupe a été attribué au professeur."
ADMIN_TEACHER_NOT_ASSIGNED_ERROR = "Ce professeur ne suit pas ce groupe."
ADMIN_TEACHER_REMOVED_MESSAGE = "Le groupe a été retiré au professeur."
ADMIN_TICKET_NOT_FOUND_ERROR = "Ce ticket n'existe pas."
ADMIN_TICKET_RESOLVED_ERROR = "Ce ticket est déjà résolu."
ADMIN_TICKET_REPLY_ERROR = (
    "La réponse ne peut pas être vide ni dépasser {max_length} caractères."
)
ADMIN_TICKET_REPLIED_MESSAGE = (
    "Votre réponse a été envoyée à l'auteur du ticket. Le ticket reste actif "
    "tant que vous ne l'avez pas résolu."
)
ADMIN_TICKET_RESOLVED_MESSAGE = (
    "Le ticket est maintenant résolu : il n'accepte plus de réponse. Vous "
    "pouvez l'archiver."
)
ADMIN_TICKET_ARCHIVED_MESSAGE = (
    "Le ticket est maintenant archivé. Son historique est conservé ; vous "
    "pouvez le restaurer."
)
ADMIN_TICKET_ARCHIVE_NOT_RESOLVED_ERROR = (
    "Seul un ticket résolu peut être archivé."
)
ADMIN_TICKET_ALREADY_ARCHIVED_ERROR = "Ce ticket est déjà archivé."
ADMIN_TICKET_RESTORED_MESSAGE = (
    "Le ticket est de nouveau résolu : il n'est plus archivé. Son historique "
    "est conservé."
)
ADMIN_TICKET_NOT_ARCHIVED_ERROR = "Seul un ticket archivé peut être restauré."
ADMIN_PASSWORD_RESET_NOT_FOUND_ERROR = "Ce compte n'existe pas."
ADMIN_PASSWORD_RESET_NOT_RESETTABLE_ERROR = (
    "Seul le mot de passe d'un étudiant ou d'un professeur peut être "
    "réinitialisé ici."
)

# Certificats (A03) : refus affichés à la place du PDF.
CERTIFICATE_STORAGE_ERROR = (
    "Le certificat n'a pas pu être lu. Réessayez dans un instant, puis "
    "prévenez l'équipe technique si l'erreur persiste."
)
CERTIFICATE_RENDERING_ERROR = (
    "Le PDF du certificat n'a pas pu être généré. Prévenez l'équipe "
    "technique."
)

SUPPORT_TICKET_CREATED_MESSAGE = (
    "Votre demande d'assistance a bien été envoyée."
)
SUPPORT_TICKET_STORAGE_ERROR = (
    "Votre demande n'a pas pu être enregistrée : rien n'a été envoyé. "
    "Réessayez dans un instant."
)
