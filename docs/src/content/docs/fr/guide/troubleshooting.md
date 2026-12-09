---
title: Dépannage
description: Les pannes qu'un premier utilisateur rencontre - le GPU, la mémoire, les modèles absents, les workers, le port, la construction longue, l'import et les refus de démarrer - ce qu'elles signifient et que faire.
sidebar:
  order: 6
---

## Commencez par les journaux

Depuis le dossier de `compose.yaml` :

```sh
docker compose logs
```

Ajoutez un nom de service pour en lire un seul (`glaise` est le plan de contrôle ; les workers
sont `image`, `shape`, `judge`, `rig`, `animation` et `assembly`), par exemple
`docker compose logs shape`. `task logs` les suit. Joignez les lignes utiles à un rapport de
bogue.

## Docker ne voit pas le GPU

**Ce que vous voyez :** avec les vrais workers, un conteneur de worker ne démarre pas ou s'arrête
aussitôt, ou apparaît injoignable dans l'interface.

**Pourquoi :** `compose.gpu.yaml` demande le GPU à Docker. Cela suppose le pilote NVIDIA et le
NVIDIA Container Toolkit sur l'hôte.

**Que faire :** lisez `docker compose logs` pour le worker, et vérifiez le pilote et le toolkit
avec la [page matériel](../../guide/hardware.md) et l'[installation](installing.md). Sans GPU,
utilisez la démo.

## Une tâche échoue avec « out of memory », ou un modèle « ne tient pas »

**Ce que vous voyez :** une tâche échoue avec l'erreur `out_of_memory` et un message de la forme
« the model needs 20480 MB of VRAM and 24576 MB of RAM, the budget is 16384 MB and 65536 MB »
(ces messages sont en anglais). Quand le modèle a un mode réduit, le message ajoute « in reduced
mode; full mode needs … MB of VRAM and … MB of RAM ». Dans l'interface, la fenêtre Modèles marque
le modèle « Modèle trop grand pour le budget mémoire », et un enchaînement dit « Un modèle de
cette chaîne dépasse le budget mémoire. »

**Pourquoi :** le plan de contrôle planifie la mémoire avant de lancer une tâche, pour qu'une
tâche vouée à l'échec ne démarre pas. Le modèle demande plus que le budget, qui est détecté
d'après la carte et la RAM de la machine, sauf si vous le fixez.

**Que faire :**

- Ouvrez le panneau **Mémoire** (depuis les jauges). Il montre le budget, avec son origine
  (Détecté, Configuré, Choisi), et ce qui occupe la mémoire. **Garer en RAM** ou **Décharger** le
  modèle d'un worker au repos.
- Fermez les autres programmes qui occupent de la mémoire vidéo, puis regardez à nouveau le
  panneau : le budget est détecté d'après ce qui est libre.
- Si le budget détecté est trop prudent, augmentez la **Limite pour Glaise** dans le panneau, au
  curseur ou par la valeur exacte ; **Automatique** annule. Les deux mêmes valeurs se règlent avec
  `GLAISE_VRAM_BUDGET_MB` et `GLAISE_RAM_BUDGET_MB`, les deux ou aucune.
- Certaines tâches demandent plus que d'autres avec le même modèle : en mode réduit, TRELLIS.2
  demande 9400 Mio de VRAM pour générer sur une grille de 1536, là où 512 et 1024 demandent
  5800 Mio. Choisissez une grille plus petite, et la tâche peut tenir.
- Un modèle qui demande plus que ce que la carte a ne peut pas tourner. Ce dont chaque étape a
  besoin, et ce qui reste à essayer sous 32 Go de VRAM, est sur la
  [page matériel](../../guide/hardware.md).

## Un modèle manque, ou attend votre accord

**Ce que vous voyez :** une tâche échoue avec l'erreur `model_missing` et le message « The files
of … are not on this machine. Start the task again with `download` set to true to fetch them. »
(en anglais). Pour le modèle d'animation, l'interface affiche « Le modèle d'animation doit
d'abord être téléchargé » avec le bouton « Télécharger et animer ».

**Pourquoi :** une tâche n'a pas le droit de télécharger un modèle sans permission. UniMate
interdit l'usage commercial : il n'est téléchargé que si vous êtes d'accord.

**Que faire :** dans l'écran d'animation, appuyez sur « Télécharger et animer », ou ouvrez la
fenêtre Modèles et appuyez sur **Télécharger** pour le modèle. Un téléchargement peut échouer
(« Le téléchargement a échoué. ») ou être annulé : relancez-le. Quand le message dit qu'un
dépôt « does not hold » un fichier parce qu'il « changed since this version of the application
was written », relancer n'y fera rien : les fichiers ont changé de place chez leur auteur, et
seule une version plus récente de Glaise3D les lit, voyez la [mise à jour](upgrading.md).
TRELLIS.2 a aussi besoin d'un jeton Hugging Face une fois la licence de DINOv3 acceptée :
saisissez-le dans la fenêtre Modèles (« Ajouter votre jeton Hugging Face » sous un téléchargement
refusé) ou définissez `HF_TOKEN`, voyez l'[installation](installing.md).

## Un worker apparaît injoignable

**Ce que vous voyez :** la pastille d'un worker en haut dit « injoignable », l'interface dit
« Connexion au serveur perdue. Nouvelle tentative… » quand c'est le serveur lui-même, ou une
tâche échoue parce que son worker n'a pas répondu ou n'a pas pris ses réglages (« its worker
stopped answering », « its worker refuses its settings » ou « the worker was probably restarted »
dans l'API, en anglais).

**Pourquoi :** le plan de contrôle interroge ses workers, avec un délai de grâce de trente
secondes par défaut (`GLAISE_WORKER_GRACE_S`). Une tâche en cours échoue quand son worker s'est tu
plus longtemps. Une tâche en attente échoue quand son worker s'est tu, ou est resté inactif en
refusant le budget de mémoire et le jeton Hugging Face qu'il lui envoie, plus longtemps : sinon
elle retiendrait les tâches derrière elle, qui avancent alors. Le journal du plan de contrôle
(`docker compose logs glaise`) dit pourquoi un worker a refusé ses réglages.

**Que faire :** attendez un instant, puis `docker compose logs <worker>` pour voir s'il a planté
(par exemple faute de mémoire) et `docker compose ps` pour voir s'il tourne. Relancez la tâche
qui a échoué.

## Le port est pris

**Ce que vous voyez :** Docker refuse de démarrer l'application parce que le port est déjà
utilisé.

**Pourquoi :** autre chose sur la machine utilise le port 7900.

**Que faire :** réglez un autre port dans `.env`, par exemple `GLAISE_PORT=7901`, redémarrez et
ouvrez ce port. L'application n'est publiée que sur `127.0.0.1`.

## La première construction est longue

Construire depuis les sources compile les extensions CUDA de TRELLIS.2. La durée dépend de la
mémoire de la machine, qui fixe combien de fichiers sont compilés à la fois ; voyez
l'[installation](installing.md). Sur une machine de 8 Go et quatre processeurs, comptez environ
une demi-heure ; moins avec davantage de l'un ou de l'autre. La construction de la démo prend quelques
minutes. Les suivantes réutilisent le cache de Docker. Les premières tâches téléchargent aussi des
modèles, jusqu'à environ 44 Go. Les images publiées évitent la construction.

## La construction manque de mémoire

**Ce que vous voyez :** `task up:gpu` s'arrête sur `Killed`, `signal: killed`, `exit code 137` ou
`out of memory`, ou la machine ne répond plus pendant la construction.

**Pourquoi :** un compilateur prend jusqu'à environ 4 Go, et autre chose occupe une partie de la
mémoire : d'autres programmes, ou une limite fixée dans Docker Desktop.

**Que faire :** construisez comme si la machine avait moins de mémoire, ce qui compile moins de
fichiers à la fois : `GLAISE_BUILD_MEMORY=8 task up:gpu`. Avec Docker Desktop, donnez plus de
mémoire à Docker dans ses réglages. Sous 8 Go, démarrez plutôt les images publiées :
`task up:release:gpu`.

## La bibliothèque du prototype n'est pas proposée à l'import

**Ce que vous voyez :** l'interface n'affiche pas **Importer une bibliothèque du prototype**.

**Pourquoi :** le plan de contrôle n'a trouvé aucune bibliothèque. Il cherche, dans le dossier
nommé par `GLAISE_PROTOTYPE_LIBRARY`, un dossier qui contient un dossier par élément, chacun avec
un `meta.json` : le dossier lui-même, ou ses dossiers `items`, `outputs/items` ou
`data/outputs/items`. Il n'affiche l'import que s'il en trouve un. Les liens symboliques de la
bibliothèque ne sont jamais suivis : un dossier d'élément, un `meta.json` ou un fichier qui est un
lien est laissé de côté, pour qu'une bibliothèque ne puisse pas faire entrer dans vos créations un
fichier pris ailleurs sur la machine.

**Que faire :** réglez `GLAISE_PROTOTYPE_LIBRARY` dans `.env` sur le dépôt, le dossier de données
ou le dossier `items` du prototype, puis redémarrez. Si les éléments ou leurs fichiers sont des
liens, remplacez chacun par le fichier qu'il désigne, après avoir vérifié que ce fichier fait
partie de la bibliothèque. Sur un système avec SELinux en mode
enforcing, le conteneur ne peut pas lire tel quel un dossier de votre répertoire personnel :
étiquetez le dossier (`chcon -Rt container_file_t`) ou désactivez les étiquettes pour le plan de
contrôle, comme décrit dans l'[installation](installing.md).

## L'application refuse de démarrer

**Une bibliothèque écrite par une version plus récente.** Le plan de contrôle s'arrête avec
« this library was written by a newer version of Glaise3D (it is at step …, this version knows
…): install that version or restore a copy » (en anglais). La bibliothèque n'est pas touchée.
Réinstallez la version plus récente, ou restaurez une copie de la base : voyez
[Mettre à jour](upgrading.md).

**Joignable sans jeton.** Si vous avez ouvert l'application au réseau sans jeton, le plan de
contrôle refuse de démarrer et dit pourquoi. Définissez `GLAISE_ACCESS_TOKEN` ou revenez à
l'adresse de bouclage : voyez [Accès à distance](remote-access.md).

**Un autre Glaise3D utilise déjà la bibliothèque.** Le plan de contrôle s'arrête avec « another
Glaise3D is already running on the library … » (en anglais). Deux plans de contrôle sur une même
bibliothèque feraient chacun tourner leur file sur les mêmes jobs : le second refuse donc de
démarrer. Cela arrive quand la démo de l'archive Linux est lancée deux fois, car elle garde une
seule bibliothèque (`~/.local/share/glaise3d-demo`). Arrêtez le premier, ou donnez au second sa
propre bibliothèque avec `GLAISE_DATA_DIR`. Un plan de contrôle qui a été tué ne retient rien :
le démarrage suivant fonctionne.

## Toujours bloqué

Ouvrez un ticket sur le [dépôt](https://github.com/Acrend/Glaise3D) avec la version (affichée
dans l'en-tête de l'interface), ce que vous avez fait, et les lignes de `docker compose logs`
autour de l'échec.
