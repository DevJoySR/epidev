"""Commandes `flask` de gestion : base, comptes, notifications et ouvertures de cours."""

import logging
import sqlite3
from contextlib import closing
from pathlib import Path

import click
from flask import Flask, current_app
from flask.cli import with_appcontext
from werkzeug.security import generate_password_hash

from backend.password_policy import check_new_password
from backend.services.administration import (
    AdminActionError,
    announce_due_openings,
)
from backend.services.notification_delivery import (
    deliver_pending_notifications,
)
from common.data_query import load_query
from common.database import create_schema, get_connection

logger = logging.getLogger(__name__)

ADMIN_LEVEL = 2
STUDENT_LEVEL = 0


def _require_strong_password(password: str) -> None:
    """Refuse un mot de passe qui ne respecte pas la politique du projet.

    C'est la règle de `check_new_password` (longueur, lettre et chiffre),
    la même que pour le mot de passe choisi à la première connexion : un
    compte créé en ligne de commande n'est pas moins protégé qu'un autre.
    Le mot de passe n'est jamais journalisé ni affiché.

    Args:
        password: Mot de passe saisi ou lu dans l'environnement.

    Returns:
        None

    Raises:
        click.ClickException: Si le mot de passe est refusé.
    """
    error = check_new_password(password, password)
    if error is None:
        logger.debug("Password accepted by the password policy")
    else:
        logger.warning("Account not created: password rules not met")
        raise click.ClickException(error)


@click.command("init-db")
@with_appcontext
def init_db() -> None:
    """Crée les tables de la base de données.

    Lit le chemin de la base dans la configuration de l'application,
    puis applique le schéma avec `create_schema`. Relancer la commande
    est sans danger : les tables déjà créées ne sont pas modifiées.

    Returns:
        None

    Raises:
        sqlite3.Error: Si le schéma ne peut pas être appliqué.
        OSError: Si le fichier de schéma est introuvable ou illisible.
    """
    db_path = Path(current_app.config["DATABASE"])
    create_schema(db_path)
    click.echo("Base de données initialisée.")
    logger.info("init-db command done")


@click.command("create-admin")
@click.option("--email", envvar="ADMIN_EMAIL", prompt="E-mail")
@click.option("--first-name", envvar="ADMIN_FIRST_NAME", prompt="Prénom")
@click.option("--last-name", envvar="ADMIN_LAST_NAME", prompt="Nom")
@click.password_option(envvar="ADMIN_PASSWORD", prompt="Mot de passe")
@with_appcontext
def create_admin(
    email: str,
    first_name: str,
    last_name: str,
    password: str,
) -> None:
    """Crée le premier compte administrateur.

    Les comptes ne se créent que par import CSV, mais il faut déjà un
    administrateur pour importer : cette commande crée le premier. Les
    valeurs viennent des variables `ADMIN_*` du `.env` quand elles sont
    définies, sinon elles sont saisies au clavier.

    Args:
        email: Adresse e-mail de l'administrateur.
        first_name: Prénom de l'administrateur.
        last_name: Nom de l'administrateur.
        password: Mot de passe en clair, haché avant d'être enregistré.

    Returns:
        None

    Raises:
        click.ClickException: Si le mot de passe ne respecte pas la
            politique de mot de passe, si l'adresse e-mail existe déjà ou
            si la base n'est pas initialisée.
    """
    _require_strong_password(password)
    db_path = Path(current_app.config["DATABASE"])
    with closing(get_connection(db_path)) as connection:
        sql = load_query("users/insert_user")
        with connection:
            try:
                connection.execute(sql, {
                    "email": email.strip().lower(),
                    "first_name": first_name,
                    "last_name": last_name,
                    "password_hash": generate_password_hash(password),
                    "level": ADMIN_LEVEL,
                    "group_id": None,
                })
            except sqlite3.IntegrityError as err:
                logger.error("Admin not created: %s", err)
                raise click.ClickException(
                    "Cette adresse e-mail existe déjà."
                ) from err
            except sqlite3.OperationalError as err:
                logger.error("Admin not created: %s", err)
                raise click.ClickException(
                    "La base n'est pas initialisée : lancer d'abord "
                    "`flask --app src/wsgi init-db`."
                ) from err

    logger.info("Admin account created")
    click.echo("Compte administrateur créé.")


@click.command("create-student")
@click.option("--email", prompt="E-mail")
@click.option("--first-name", default="Lou-Ann", show_default=True)
@click.option("--last-name", default="Pelissier", show_default=True)
@click.password_option(prompt="Mot de passe")
@with_appcontext
def create_student(
    email: str,
    first_name: str,
    last_name: str,
    password: str,
) -> None:
    """Crée un compte étudiant sans groupe associé.

    Args:
        email: Adresse e-mail de l'étudiant.
        first_name: Prénom de l'étudiant.
        last_name: Nom de l'étudiant.
        password: Mot de passe en clair, haché avant son enregistrement.

    Returns:
        None

    Raises:
        click.ClickException: Si le mot de passe ne respecte pas la
            politique de mot de passe, si l'adresse e-mail existe déjà ou
            si la base n'est pas initialisée.
    """
    _require_strong_password(password)
    db_path = Path(current_app.config["DATABASE"])

    with closing(get_connection(db_path)) as connection:
        sql = load_query("users/insert_user")

        with connection:
            try:
                connection.execute(sql, {
                    "email": email.strip().lower(),
                    "first_name": first_name,
                    "last_name": last_name,
                    "password_hash": generate_password_hash(password),
                    "level": STUDENT_LEVEL,
                    "group_id": None,
                })
            except sqlite3.IntegrityError as err:
                logger.error("Student not created: %s", err)
                raise click.ClickException(
                    "Cette adresse e-mail existe déjà."
                ) from err
            except sqlite3.OperationalError as err:
                logger.error("Student not created: %s", err)
                raise click.ClickException(
                    "La base n'est pas initialisée : lancer d'abord "
                    "`flask --app src/wsgi init-db`."
                ) from err

    logger.info("Student account created")
    click.echo("Compte étudiant créé.")


@click.command("deliver-notifications")
@with_appcontext
def deliver_notifications() -> None:
    """Indique que l'envoi externe des notifications est désactivé.

    La commande reste disponible pour une tâche planifiée existante, qui ne
    doit pas échouer : elle ne transmet rien vers Teams, même si
    `TEAMS_WEBHOOK_URL` est renseignée, car toutes les notifications sont
    individuelles (voir `deliver_pending_notifications`).

    Returns:
        None
    """
    delivered_count = deliver_pending_notifications()
    click.echo(
        f"{delivered_count} notification envoyée : l'envoi vers Teams est "
        "désactivé, les notifications restent visibles dans EpiDev."
    )
    logger.info("Teams notification delivery command completed")


@click.command("announce-openings")
@with_appcontext
def announce_openings() -> None:
    """Annonce aux élèves les cours qui viennent de s'ouvrir à leur groupe.

    Un cours publié dont la date d'ouverture est passée crée une seule
    notification « nouveau cours » par élève du groupe. Une tâche planifiée
    peut appeler cette commande régulièrement : la relancer est sans danger.

    Returns:
        None

    Raises:
        click.ClickException: Si la base refuse la lecture ou l'écriture.
    """
    try:
        announced_count = announce_due_openings()
    except AdminActionError as err:
        logger.error("Course openings could not be announced")
        raise click.ClickException(
            "Les ouvertures de cours n'ont pas pu être annoncées."
        ) from err
    click.echo(f"{announced_count} ouverture(s) de cours annoncée(s).")
    logger.info("announce-openings command done")


def register_commands(app: Flask) -> None:
    """Ajoute les commandes de gestion de la base à la commande `flask`.

    Args:
        app: Application Flask à laquelle ajouter les commandes.

    Returns:
        None
    """
    app.cli.add_command(init_db)
    app.cli.add_command(create_admin)
    app.cli.add_command(create_student)
    app.cli.add_command(deliver_notifications)
    app.cli.add_command(announce_openings)
    logger.debug("CLI command registered")