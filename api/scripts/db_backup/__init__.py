"""Copie de nuit de la base vers un stockage S3, lancée dans le conteneur `db-backup`.

Paquet autonome (bibliothèque standard, boto3, binaires Postgres) : il n'importe rien de l'API, dont l'image n'a ni
pg_dump ni les clés du stockage. `python3 -m db_backup loop | run | check | list | restore --key K --to URL`.
"""
