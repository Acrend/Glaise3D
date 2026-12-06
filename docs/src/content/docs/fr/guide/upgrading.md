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

Utilisez les mêmes fichiers compose qu'à l'installation : sans `-f compose.gpu.yaml`, Docker
récupère et démarre les workers simulés, et une machine avec GPU retombe sans prévenir sur la
démo. Chaque façon ci-dessous garde la bibliothèque et les modèles téléchargés.

**Depuis les sources**, dans votre copie du dépôt, avec Task :

```sh
task down
git pull
task up        # ou : task up:gpu, pour les vrais workers
```

Sans Task, utilisez les fichiers de l'[installation](installing.md) pour les deux étapes, par
exemple avec les vrais workers :

```sh
docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
  -f compose.gpu.build.yaml down
git pull
docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
  -f compose.gpu.build.yaml up --build -d
```

Pour la démo, retirez les deux fichiers GPU. `docker compose build` seul ne construit rien :
`compose.yaml` ne contient aucune construction, seules les surcouches en ont.

**Depuis les images publiées**, dans le dossier de vos fichiers compose. Prenez les fichiers
compose de la version visée, pas ceux de `main` : une version peut les changer, par exemple en
ajoutant un worker. Ici la version est `1.2.3` ; retirez `compose.gpu.yaml` pour la démo.

```sh
docker compose -f compose.yaml -f compose.gpu.yaml down
export GLAISE_VERSION=1.2.3
curl -O https://raw.githubusercontent.com/Acrend/Glaise3D/v$GLAISE_VERSION/compose.yaml
curl -O https://raw.githubusercontent.com/Acrend/Glaise3D/v$GLAISE_VERSION/compose.gpu.yaml
docker compose -f compose.yaml -f compose.gpu.yaml pull
docker compose -f compose.yaml -f compose.gpu.yaml up -d
```

Une valeur exportée dans le shell l'emporte sur celle de `.env`. Écrivez aussi
`GLAISE_VERSION=1.2.3` dans `.env`, pour que le prochain démarrage, depuis un autre shell, lance la
même version.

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

4. Démarrez l'ancienne version, ici `1.2.0`. Depuis les sources, récupérez son tag
   (`git checkout v1.2.0`), puis démarrez-la comme pour la mise à jour ci-dessus : `task up` ou
   `task up:gpu`, ou la commande `docker compose ... up --build -d`. Depuis les images publiées,
   suivez la mise à jour ci-dessus avec `GLAISE_VERSION=1.2.0` : ses fichiers compose, ses
   images et la même valeur dans `.env`. Une version plus récente encore exportée dans le shell
   l'emporterait sur `.env` et ouvrirait la bibliothèque restaurée avec la version plus récente.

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
