---
title: Installation
description: Ce qu'il faut, comment lancer la démo ou les vrais workers, chaque réglage du fichier .env, ce que le premier démarrage télécharge et comment tout arrêter ou effacer.
sidebar:
  order: 2
---

Glaise3D tourne dans Docker ou, sous Linux, sans Docker depuis une archive ou une AppImage de
bureau. Il y a deux façons de le lancer : la **démo**, qui n'a pas besoin de GPU et montre toute
l'interface avec des résultats simulés, et les **vrais workers**, qui demandent un GPU NVIDIA et
téléchargent des modèles. Les deux servent l'application sur
<http://localhost:7900>.

> [!IMPORTANT]
> Chaque version publie ses images sur le GitHub Container Registry, et l'installation en une
> commande (`docker compose up` avec un `compose.yaml` téléchargé) les récupère. Cette voie est
> récente et peu testée. La construction depuis les sources, décrite juste à côté plus bas,
> fonctionne toujours.

## Ce qu'il vous faut

- **Docker avec Compose 2.24.4 ou plus récent** (`docker compose version` l'affiche). Les
  surcouches utilisent les balises `!reset` et `!override` des fichiers compose, que les versions
  plus anciennes refusent, et `task down` les lit même pour la démo. Rien d'autre n'est installé
  sur la machine : chaque outil tourne dans un conteneur.
- **Pour les vrais workers :** un GPU NVIDIA, son pilote et le NVIDIA Container Toolkit sur
  l'hôte. Les GPU visés et la mémoire dont chaque étape a besoin sont sur la
  [page matériel](../../guide/hardware.md) ; les chiffres ne sont pas répétés ici. Pour vérifier
  que Docker voit le GPU : `docker run --rm --gpus all ubuntu nvidia-smi` doit afficher la carte
  (le toolkit place `nvidia-smi` dans le conteneur). L'installation du toolkit est décrite dans
  le [guide de NVIDIA](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).
- **Facultatif :** [Task](https://taskfile.dev) (le binaire s'appelle `go-task` sur certaines
  distributions Linux) pour les commandes courtes quand on construit depuis les sources.

## La démo, sans GPU

La démo est le vrai plan de contrôle et la vraie interface, avec des workers simulés. Les images
et les modèles 3D sont des exemples. C'est le moyen le plus rapide de voir comment l'atelier
fonctionne.

Depuis les images publiées, un seul fichier suffit :

```sh
curl -O https://raw.githubusercontent.com/Acrend/Glaise3D/main/compose.yaml
docker compose up
```

Depuis les sources :

```sh
git clone https://github.com/Acrend/Glaise3D.git
cd Glaise3D
docker compose -f compose.yaml -f compose.build.yaml up --build
```

Avec Task, `task up` fait la même chose, et `task up:release` démarre les images publiées au
lieu de construire. La première construction prend quelques minutes. Ouvrez ensuite
<http://localhost:7900>.

### La démo sans Docker, sous Linux

Chaque release porte aussi la démo sous forme d'archive pour Linux en `x86_64` et en `aarch64`
(ARM) : le plan de contrôle, l'interface et les workers simulés, en binaires statiques qui
tournent sur n'importe quelle distribution. Rien d'autre n'est nécessaire, pas même Docker.

```sh
# Prenez l'archive de votre architecture (uname -m) sur la page des releases, puis :
sha256sum -c glaise3d-X.Y.Z-linux-x86_64.tar.gz.sha256
tar -xzf glaise3d-X.Y.Z-linux-x86_64.tar.gz
glaise3d-X.Y.Z-linux-x86_64/glaise-demo
```

Ouvrez ensuite <http://127.0.0.1:7900> ; Ctrl-C l'arrête. Sa bibliothèque est gardée dans
`~/.local/share/glaise3d-demo`, à part de la vraie. `glaise-demo` lit `GLAISE_LISTEN`,
`GLAISE_DATA_DIR` et `GLAISE_MOCK_SPEED`. Le plan de contrôle démarre lui-même les six workers
simulés, relance celui qui s'arrête, et garde le journal de chacun dans le dossier `logs` de
cette bibliothèque. Depuis les sources, `task package:linux` construit l'archive dans
`data/dist/` et `task test:archive` l'essaie.

L'archive démarre aussi les vrais workers, sans Docker, sur une carte NVIDIA avec le pilote 570
ou plus récent, un compilateur C (gcc) et les bibliothèques OpenGL d'un bureau :
`glaise3d-X.Y.Z-linux-x86_64/glaise-studio`. Sa bibliothèque est `~/.local/share/glaise3d`.
Aucun worker ne tourne au début : chacun a besoin de son moteur (Python, PyTorch, les
bibliothèques CUDA, plusieurs gigaoctets), installé une fois depuis la section **Moteurs** de la
fenêtre Modèles, qui le démarre ensuite ; les modèles se téléchargent depuis la même fenêtre,
comme avec les conteneurs. Les moteurs des workers de modèle 3D, de rig et d'animation ont aussi
besoin de pièces que chaque release publie pour sa version, à partir de la 1.2.0 ; une
construction depuis les sources n'a pas de release et les prend dans un dossier donné par
`GLAISE_ENGINE_PARTS`.

### La démo dans sa propre fenêtre, sous Linux

L'application de bureau est la même archive dans une fenêtre : pas de navigateur à ouvrir, pas
de terminal, et fermer la fenêtre arrête tout. Sur une machine qui a un pilote NVIDIA, elle
démarre les vrais workers, comme `glaise-studio`, avec la bibliothèque `~/.local/share/glaise3d` ;
ailleurs, elle démarre la démo. `--demo` (ou `GLAISE_DESKTOP_LAUNCH=demo`) demande la démo sur
n'importe quelle machine. C'est un seul fichier, une AppImage pour `x86_64`, qui contient la
fenêtre et, de l'archive ci-dessus, le plan de contrôle, le worker simulé, l'interface, uv et le
code des vrais workers. Chaque release la porte, à partir de la première après la 1.0.1 :

```sh
# Téléchargez Glaise3D-X.Y.Z-x86_64.AppImage et son .sha256 sur la page des releases, puis :
sha256sum -c Glaise3D-X.Y.Z-x86_64.AppImage.sha256
chmod +x Glaise3D-X.Y.Z-x86_64.AppImage
./Glaise3D-X.Y.Z-x86_64.AppImage
```

Un gestionnaire de fichiers la lance d'un double-clic une fois le fichier marqué exécutable.
Depuis les sources, `task package:linux package:appimage` la construit dans `data/dist/`.

- La fenêtre affiche l'interface du plan de contrôle qu'elle a démarré elle-même, sur
  `http://127.0.0.1:7900` ou, si ce port est pris, sur le premier port libre suivant, qu'elle
  garde ensuite : l'interface retient ses réglages par adresse.
- La bibliothèque est `~/.local/share/glaise3d` avec les vrais workers, et celle de la démo de
  l'archive, `~/.local/share/glaise3d-demo`, avec la démo (`GLAISE_DATA_DIR` en choisit une
  autre). Son dossier `logs` contient `window.log`,
  `glaise.log` et le journal de chaque worker. Quand le plan de contrôle ne démarre pas, ou
  s'arrête, la fenêtre le dit, affiche l'erreur sur laquelle le plan de contrôle s'est arrêté
  quand il en a écrit une (en anglais), et montre où sont ces journaux. Une bibliothèque sert un
  seul Glaise3D à la fois : démarrée pendant que la démo de l'archive tourne sur la même
  bibliothèque, la fenêtre dit qu'un autre Glaise3D tourne déjà.
- Un lien vers un autre site s'ouvre dans votre navigateur, et un fichier exporté est enregistré
  là où vous le dites.
- La lancer une seconde fois ramène la fenêtre existante au premier plan.
- Elle a besoin de FUSE 3, que les distributions de bureau installent, et pas de l'ancienne
  bibliothèque FUSE 2. Sans FUSE du tout (dans un conteneur), `--appimage-extract-and-run` la
  démarre depuis un dossier temporaire.
- Sur un système qui refuse les espaces de noms utilisateur dont le bac à sable de Chromium a
  besoin, la fenêtre démarre sans ce bac à sable plutôt que de ne pas démarrer, et l'écrit dans
  `window.log`. La fenêtre ne charge jamais que l'interface locale.
- Sans GPU que Chromium accepte, le viewer 3D dit qu'il ne peut pas afficher la 3D. Les tests
  de la fenêtre le font dessiner en logiciel en lançant le fichier avec
  `--ignore-gpu-blocklist --enable-unsafe-swiftshader` : deux options de Chromium prévues pour
  les tests, pas pour l'usage de tous les jours.

`task test:appimage` pilote la fenêtre sur un écran virtuel, puis démarre le fichier sur des
systèmes Ubuntu 22.04, 24.04 et 26.04, Debian 13 et Fedora 45 propres.

## Les vrais workers, avec un GPU NVIDIA

`compose.gpu.yaml` est une surcouche : elle remplace les workers simulés par les vrais (FLUX.2 klein
4B pour les images, TRELLIS.2 4B pour les modèles 3D, Qwen3.5 9B dans llama.cpp pour les relectures,
SkinTokens et UniRig pour les rigs, UniMate pour les animations, et le worker d'assemblage, qui n'a
besoin ni de modèle ni de GPU). Le worker d'image propose aussi, depuis la fenêtre Modèles, FLUX 3
Klein (FLUX Kommunity License, usage commercial sous conditions), Qwen-Image 2.1 Turbo (Qwen
Research License, usage commercial interdit : l'interface demande donc votre accord) et des versions
allégées de ces modèles. Elle réserve le GPU aux workers et leur donne un volume pour les modèles.

Depuis les images publiées, téléchargez la surcouche à côté de `compose.yaml` :

```sh
curl -O https://raw.githubusercontent.com/Acrend/Glaise3D/main/compose.yaml
curl -O https://raw.githubusercontent.com/Acrend/Glaise3D/main/compose.gpu.yaml
docker compose -f compose.yaml -f compose.gpu.yaml up
```

Depuis les sources, ajoutez les deux surcouches de construction :

```sh
docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
  -f compose.gpu.build.yaml up --build
```

`task up:gpu` fait la même chose, et `task up:release:gpu` démarre les images publiées. La
première construction depuis les sources compile les extensions CUDA de TRELLIS.2, dans le worker
3D ; les autres pièces natives (flash-attn, natten, llama.cpp) viennent des builds que publient
leurs auteurs. Un compilateur prend jusqu'à environ 4 Go de mémoire : `task up:gpu` règle donc la
construction sur la mémoire dont dispose Docker (avec Docker Desktop, celle que lui donnent ses
réglages) :

| Mémoire | Images | Fichiers compilés à la fois dans le worker 3D |
| --- | --- | --- |
| Moins de 8 Go | non construites : démarrez les images publiées | |
| 8 Go | l'une après l'autre | 1 |
| 16 Go | l'une après l'autre | 2 |
| 32 Go | l'une après l'autre | 4 |
| 60 Go ou plus | toutes à la fois | un par tranche de 8 Go de la moitié de la mémoire |

Soit un fichier par tranche de 8 Go, jamais plus que la machine n'a de processeurs.
`GLAISE_BUILD_MEMORY=8 task up:gpu` construit comme si la machine avait 8 Go, pour laisser de la
place aux autres programmes. La commande `docker compose` ci-dessus construit toutes les images à
la fois, en compilant un fichier à la fois. Mesuré à froid sur 8 Go et quatre processeurs, les
extensions de TRELLIS.2 prennent 20 minutes et chacune des autres images quelques minutes, plus les
téléchargements et l'écriture des images ; avec 16 Go, les extensions prennent 12 minutes. Les
constructions suivantes réutilisent le cache de Docker.

### nvdiffrast, pour la recherche et l'évaluation

Le worker 3D dessine ses textures avec son propre rasteriseur. Il peut aussi les dessiner avec
nvdiffrast, celui de NVIDIA, avec lequel TRELLIS.2 a été écrit. **Sa licence n'autorise que la
recherche et l'évaluation** : les images publiées ne le contiennent donc jamais. La fenêtre
Modèles le présente sous **Rasteriseur**, avec sa licence, et le télécharge (17 Mio) une fois
cette licence acceptée. Il sert aussitôt, sans rien redémarrer. Un modèle exporté avec
nvdiffrast, comme tout ce qui en est tiré, est marqué interdit à l'usage commercial. Les raisons
sont dans l'[ADR 0039](../../decisions/0039-nvdiffrast-may-be-added-by-who-builds-the-worker.md)
et l'[ADR 0057](../../decisions/0057-nvdiffrast-is-downloaded-like-a-model.md) (pages en anglais).

Un worker construit depuis les sources peut plutôt le recevoir compilé, en quelques minutes de
construction de plus ; le construire, c'est accepter la licence pour cet ordinateur, et il n'y a
alors rien à télécharger :

```sh
GLAISE_NVDIFFRAST=1 task up:gpu
```

Sur une machine sans internet, ou pour utiliser une copie du wheel, placez le fichier dans le
dossier des modèles et donnez son chemin dans le conteneur et son SHA-256 avec
`GLAISE_NVDIFFRAST_URL` et `GLAISE_NVDIFFRAST_SHA256` ; `task build:nvdiffrast-wheel` construit
le wheel depuis les sources.

Si un worker ne démarre pas parce que le GPU n'est pas accessible à Docker, voyez le
[dépannage](troubleshooting.md).

### Les quatre fichiers compose

| Fichier | Ce qu'il contient |
| --- | --- |
| `compose.yaml` | La démo : l'image de l'application, tirée du registre, et les workers simulés |
| `compose.gpu.yaml` | Surcouche : les vrais workers, tirés du registre, avec le GPU, le volume des modèles et le tmpfs dont ils ont besoin |
| `compose.build.yaml` | Surcouche : construit l'image de l'application, nommée `glaise3d:local` |
| `compose.gpu.build.yaml` | Surcouche : construit les six images de workers, nommées `glaise3d-worker-<nom>:local` |

Une construction locale ne prend jamais la place d'une image publiée dans le cache local. Les
raisons de cette organisation sont dans les [modes d'exécution](../../architecture/run-modes.md)
(page en anglais).

## Réglages : le fichier `.env`

Les réglages sont lus dans l'environnement ou dans un fichier `.env` à côté de `compose.yaml`.
Tous sont facultatifs.

| Réglage | Défaut | Ce qu'il fait |
| --- | --- | --- |
| `GLAISE_VERSION` | `latest` | La version des images à lancer, pour l'application et les workers. `latest` ne suit que les versions ordinaires : une préversion doit être nommée, par exemple `1.0.0-rc.1` |
| `GLAISE_REGISTRY` | `ghcr.io/acrend` | D'où viennent les images (pour un miroir, par exemple) |
| `GLAISE_PORT` | `7900` | Le port de cette machine sur lequel l'application est publiée |
| `GLAISE_BIND` | `127.0.0.1` | L'adresse sur laquelle elle est publiée : cette machine seulement par défaut. Voir [Accès à distance](remote-access.md) |
| `GLAISE_ACCESS_TOKEN` | aucun | Le jeton demandé depuis une autre machine, 16 caractères au moins. Obligatoire quand `GLAISE_BIND` n'est pas une adresse de bouclage |
| `GLAISE_ALLOWED_HOSTS` | aucun | D'autres noms de cette machine sous lesquels ouvrir l'application sans jeton, séparés par des virgules. `localhost` et `127.0.0.1` marchent toujours. Voir [Accès à distance](remote-access.md) |
| `GLAISE_VRAM_BUDGET_MB` | détecté | Un budget de mémoire vidéo, en Mio. À donner avec `GLAISE_RAM_BUDGET_MB`, ou laisser les deux vides pour la détection |
| `GLAISE_RAM_BUDGET_MB` | détecté | Un budget de mémoire système, en Mio. Même règle |
| `GLAISE_MOCK_SPEED` | `1` | Multiplie les durées simulées. Démo uniquement |
| `GLAISE_PROTOTYPE_LIBRARY` | aucun | Un dossier de cette machine qui contient une bibliothèque du prototype (son dossier `items`, son dossier de données ou son dépôt). L'interface propose alors de l'importer. Il est monté en lecture seule |
| `GLAISE_MODELS_DIR` | le volume `models` | Où sont rangés les modèles : un dossier de cette machine, où les workers doivent pouvoir écrire (voir [Un dossier de modèles à vous](#un-dossier-de-modèles-à-vous)). Vrais workers uniquement |
| `HF_TOKEN` | aucun | Un jeton Hugging Face, pour les modèles qui demandent un compte (voir plus bas) ; il peut aussi être saisi dans la fenêtre Modèles. Vrais workers uniquement |
| `GLAISE_DATA_VOLUME` | `glaise3d_data` | Le nom du volume qui contient la bibliothèque. Changez-le pour tenir un essai à l'écart de votre bibliothèque |

Le budget mémoire peut aussi se lire et se changer dans l'interface ; voyez le panneau mémoire
dans [Utiliser l'atelier](using-the-studio.md).

### Le jeton Hugging Face

TRELLIS.2 lit l'image avec DINOv3, que Meta ne donne qu'aux comptes qui ont accepté sa licence.
Acceptez-la sur la
[page du modèle](https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m), créez un
jeton en lecture dans vos réglages Hugging Face, puis donnez-le à l'application. Le plus simple
est la section **Compte Hugging Face** de la fenêtre Modèles : elle liste les modèles qui
demandent un accès, explique en trois étapes quoi faire, et garde le jeton sur cette machine,
dans le dossier de données de Glaise, jusqu'à ce que vous le retiriez. Les workers l'utilisent
aussitôt, sans redémarrage.

L'autre voie est l'environnement, utilisé quand rien n'est saisi dans la fenêtre :

```sh
HF_TOKEN=hf_... docker compose -f compose.yaml -f compose.gpu.yaml up
```

Le même jeton télécharge les deux autres modèles qui demandent un compte, une fois leurs conditions
acceptées par ce compte : FLUX 3 Klein, sur la [page du modèle de Black Forest
Labs](https://huggingface.co/black-forest-labs/flux-3-image-klein), et BRIA RMBG-2.0, sur la [page
du modèle de BRIA](https://huggingface.co/briaai/RMBG-2.0). BiRefNet est le détourage par défaut.
Pour utiliser les poids non commerciaux de RMBG-2.0, téléchargez-les depuis la fenêtre Modèles et
choisissez RMBG-2.0 comme modèle de détourage d'un modèle 3D (`cutout: rmbg-2.0` pour
`shape.generate`).

## Ce que le premier démarrage télécharge

La démo ne télécharge rien. Avec les vrais workers, chaque modèle est récupéré la première fois
qu'une tâche en a besoin, dans le volume `models` ; les démarrages suivants le réutilisent.

| Première utilisation de | Téléchargement | Modèle | Licence | Usage commercial |
| --- | --- | --- | --- | --- |
| Une image | environ 16 Go | FLUX.2 klein 4B (par défaut) | Apache-2.0 | autorisé |
| Un modèle 3D | environ 16 Go | TRELLIS.2 4B | MIT, avec DINOv3 sous la licence DINOv3 | sous conditions |
| Une relecture | environ 10 Go | Qwen3.5 9B (8 bits) | Apache-2.0 | autorisé |
| Un rig (par défaut) | 1,6 Go | SkinTokens | MIT | autorisé |
| Un rig avec UniRig | 5,8 Go | UniRig | MIT | autorisé |
| Une animation | environ 2 Go | UniMate | CC BY-NC 4.0 | interdit |

Cela fait environ 44 Go pour toute la chaîne avec SkinTokens. Les tailles des rigs sont celles des
fichiers que le worker récupère. Le juge propose aussi Gemma 4 12B (environ 13 Go à télécharger) et
Qwen3.8 27B (environ 21 Go). Leurs poids sont sous Apache-2.0. Choisissez-les là où une relecture
est demandée, ou gérez leurs fichiers dans la fenêtre Modèles. La première utilisation d'un cache
copié depuis le prototype demande un accès à Hugging Face pour vérifier les fichiers et noter que le
cache est complet. Les fichiers identiques sont réutilisés.

**UniMate interdit l'usage commercial**, et ce qu'il produit aussi. Il n'est donc jamais
téléchargé de lui-même : l'interface demande d'abord votre accord, sur un écran intitulé « Le
modèle d'animation doit d'abord être téléchargé », avec le bouton « Télécharger et animer ». Ce
qu'on peut faire d'un résultat est indiqué sur sa fiche d'identité, calculée d'après les
licences de tous les modèles qui y ont pris part.

La fenêtre Modèles de l'interface (l'icône de téléchargement en haut à droite) liste chaque
modèle avec sa licence, sa taille sur le disque, la présence de ses fichiers et s'il tient dans
le budget mémoire. Elle télécharge un modèle et supprime ses fichiers.

## Où se trouvent les choses

| Quoi | Où |
| --- | --- |
| La bibliothèque : la base de données et les fichiers de chaque tâche | Le volume Docker `glaise3d_data` (le nom de `GLAISE_DATA_VOLUME`) |
| Les modèles téléchargés | Le volume `models` du projet, ou le dossier de `GLAISE_MODELS_DIR` s'il est défini |

Avec le nom de projet par défaut, Docker Compose nomme le volume des modèles `glaise3d_models`.
Pour déplacer ou sauvegarder la bibliothèque, voyez [Mettre à jour](upgrading.md).

### Un dossier de modèles à vous

Les workers tournent sous l'utilisateur `glaise`, uid 10001, pas sous le vôtre. Un dossier nommé
par `GLAISE_MODELS_DIR` doit donc appartenir à cet utilisateur, sinon les téléchargements
échouent sur une erreur de permission. Créez-le avant le premier démarrage : un dossier absent est
créé par Docker et appartient à root.

```sh
sudo mkdir -p /srv/glaise3d-models
sudo chown -R 10001:10001 /srv/glaise3d-models
```

Sur un système avec SELinux en mode enforcing (Fedora, par exemple), les conteneurs ne peuvent
même pas lire le dossier tant qu'il n'est pas étiqueté pour eux :

```sh
sudo chcon -Rt container_file_t /srv/glaise3d-models
```

Le volume `models`, utilisé quand `GLAISE_MODELS_DIR` n'est pas défini, n'a besoin d'aucune de ces
deux étapes.

## Arrêter et effacer

- **Arrêter :** `docker compose down`, ou `task down`, qui arrête l'une ou l'autre variante. La
  bibliothèque et les modèles sont conservés.
- **Lire les journaux :** `docker compose logs`, ou `task logs` pour les suivre.
- **Effacer la bibliothèque :** arrêtez l'application, puis supprimez le volume que nomme
  `GLAISE_DATA_VOLUME`, `glaise3d_data` par défaut : `docker volume rm glaise3d_data`. Vérifiez le
  nom d'abord si vous l'avez changé, pour ne pas supprimer une autre bibliothèque.
- **Effacer les modèles :** supprimez un modèle depuis la fenêtre Modèles, ou arrêtez
  l'application et supprimez tout le volume avec `docker volume rm glaise3d_models`. Un dossier de
  `GLAISE_MODELS_DIR` n'est jamais supprimé par Docker : effacez-le vous-même.

> [!CAUTION]
> `docker compose down --volumes` supprime chaque volume que déclarent les fichiers qu'on lui
> donne. Avec `compose.yaml` seul, c'est la bibliothèque ; avec `-f compose.gpu.yaml` en plus,
> c'est aussi le volume des modèles, environ 44 Go à télécharger de nouveau. `task down` ne
> supprime jamais de volume.

L'effacement est définitif : aucune copie n'est gardée.

## Une bibliothèque du prototype et SELinux

Définissez `GLAISE_PROTOTYPE_LIBRARY` avant de démarrer et la bibliothèque de l'interface propose
de l'importer. Sur un système avec SELinux en mode enforcing, le conteneur ne peut pas lire tel
quel un dossier de votre répertoire personnel. Étiquetez le dossier pour les conteneurs
(`chcon -Rt container_file_t`), ou démarrez le plan de contrôle sans étiquettes
(`security_opt: ["label=disable"]` dans un `compose.override.yaml`). Voyez les
[modes d'exécution](../../architecture/run-modes.md).
