---
title: Mettre à jour
description: Comment passer à une nouvelle version de Glaise3D sans perdre la bibliothèque, où se trouve la copie de la base et comment revenir en arrière.
sidebar:
  order: 5
---

Votre bibliothèque (la base de données et les fichiers de chaque tâche) se trouve dans le volume
Docker `glaise3d_data`. Une nouvelle version ouvre la bibliothèque d'une version plus ancienne,
selon la règle de l'[ADR 0028](../../decisions/0028-a-library-is-upgraded-in-place-after-a-copy.md).

## Mettre à jour

1. Arrêtez l'application : `docker compose down`. Le volume reste.
2. Récupérez la nouvelle version : tirez les nouvelles images avec `docker compose pull` ou, si
   vous construisez depuis les sources, `git pull` puis `docker compose build`.
3. Démarrez : `docker compose up -d`.

## Ce qui arrive à la bibliothèque

Au démarrage, le plan de contrôle compare la bibliothèque à ce qu'il connaît.

- **Une bibliothèque plus ancienne** est d'abord copiée, puis migrée vers l'avant. La copie est un
  fichier nommé `glaise.db.before-step-N` à côté de la base, à la racine du volume. Les deux
  copies les plus récentes sont gardées. Une bibliothèque déjà à jour, ou neuve, n'est pas copiée.
  Si la copie échoue (disque plein, par exemple), rien n'est modifié et le journal en donne la
  raison.
- **Une bibliothèque plus récente** (écrite par une version ultérieure, puis ouverte par une plus
  ancienne) est refusée. L'application s'arrête avec un message qui dit que la bibliothèque en est
  à une étape que cette version ne connaît pas, et le fichier n'est pas touché. Réinstallez cette
  version, ou restaurez une copie.

La copie ne contient que la base : la liste des tâches, leurs paramètres et leurs résultats. Les
images, modèles et clips sont de simples fichiers dans `jobs/`, qu'une mise à jour ne déplace ni
ne supprime jamais.

## Revenir à la version précédente

À faire si une nouvelle version ne vous convient pas. Ce que vous avez fait avec elle après la
mise à jour disparaît de la base ; ses fichiers restent dans le volume sans être listés.

1. Arrêtez l'application : `docker compose down`.
2. Voyez les copies : `docker run --rm -v glaise3d_data:/data alpine ls -l /data`.
3. Mettez la copie à la place de la base. Cette commande supprime la base actuelle et les deux
   fichiers que SQLite garde à côté, puis copie la sauvegarde de l'étape 4 (changez le numéro
   pour la copie voulue) :

   ```sh
   docker run --rm -v glaise3d_data:/data alpine sh -c \
     'rm -f /data/glaise.db /data/glaise.db-wal /data/glaise.db-shm &&
      cp /data/glaise.db.before-step-4 /data/glaise.db'
   ```

4. Démarrez l'ancienne version : récupérez ses sources ou ses images, puis
   `docker compose up -d`.

## Faire une sauvegarde complète

Une sauvegarde complète est une copie de tout le volume, fichiers compris. Arrêtez d'abord
l'application pour que rien ne soit écrit pendant ce temps, et écrivez l'archive dans le dossier
courant :

```sh
docker compose down
docker run --rm -v glaise3d_data:/data:ro -v "$PWD":/backup alpine \
  tar czf /backup/glaise3d-backup.tar.gz -C /data .
```

Pour la restaurer dans un volume vide :

```sh
docker run --rm -v glaise3d_data:/data -v "$PWD":/backup alpine \
  tar xzf /backup/glaise3d-backup.tar.gz -C /data
```

Faites-la avant une mise à jour si la bibliothèque compte pour vous : la copie de la base ne
contient pas vos fichiers.
