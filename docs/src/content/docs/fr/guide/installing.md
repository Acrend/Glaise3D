---
title: Installation
description: Ce qu'il faut, comment lancer la démo ou les vrais workers, chaque réglage du fichier .env, ce que le premier démarrage télécharge et comment tout arrêter ou effacer.
sidebar:
  order: 2
---

Glaise3D tourne dans Docker. Il y a deux façons de le lancer : la **démo**, qui n'a pas besoin de
GPU et montre toute l'interface avec des résultats simulés, et les **vrais workers**, qui
demandent un GPU NVIDIA et téléchargent des modèles. Les deux servent l'application sur
<http://localhost:7900>.

> [!IMPORTANT]
> Aucune image n'est encore publiée. L'installation en une commande (`docker compose up` avec un
> `compose.yaml` téléchargé) fonctionnera à partir de la première version candidate. D'ici là,
> construisez depuis les sources, comme indiqué plus bas.

## Ce qu'il vous faut

- **Docker avec Compose v2.** Rien d'autre n'est installé sur la machine : chaque outil tourne
  dans un conteneur.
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

Quand les images seront publiées, un seul fichier suffira :

```sh
curl -O https://raw.githubusercontent.com/Acrend/Glaise3D/main/compose.yaml
docker compose up
```

Depuis les sources (fonctionne aujourd'hui) :

```sh
git clone https://github.com/Acrend/Glaise3D.git
cd Glaise3D
docker compose -f compose.yaml -f compose.build.yaml up --build
```

Avec Task, `task up` fait la même chose, et `task up:release` démarre les images publiées au
lieu de construire. La première construction prend quelques minutes. Ouvrez ensuite
<http://localhost:7900>.

## Les vrais workers, avec un GPU NVIDIA

`compose.gpu.yaml` est une surcouche : elle remplace les workers simulés par les vrais (FLUX.2
klein 4B pour les images, TRELLIS.2 4B pour les modèles 3D, Qwen3.5 9B dans llama.cpp pour les
relectures, SkinTokens pour les rigs, UniMate pour les animations) et ajoute le worker
d'assemblage, qui n'a besoin ni de modèle ni de GPU. Elle réserve le GPU aux workers et leur
donne un volume pour les modèles.

Images publiées (quand elles le seront) :

```sh
docker compose -f compose.yaml -f compose.gpu.yaml up
```

Depuis les sources, ajoutez les deux surcouches de construction :

```sh
docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
  -f compose.gpu.build.yaml up --build
```

`task up:gpu` fait la même chose, et `task up:release:gpu` démarre les images publiées. La
première construction depuis les sources compile les extensions CUDA de TRELLIS.2, llama.cpp et
flash-attn : comptez environ vingt minutes.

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
| `GLAISE_VERSION` | la version à laquelle le fichier appartient | La version des images à lancer, pour l'application et les workers |
| `GLAISE_REGISTRY` | `ghcr.io/acrend` | D'où viennent les images (pour un miroir, par exemple) |
| `GLAISE_PORT` | `7900` | Le port de cette machine sur lequel l'application est publiée |
| `GLAISE_BIND` | `127.0.0.1` | L'adresse sur laquelle elle est publiée : cette machine seulement par défaut. Voir [Accès à distance](remote-access.md) |
| `GLAISE_ACCESS_TOKEN` | aucun | Le jeton demandé depuis une autre machine, 16 caractères au moins. Obligatoire quand `GLAISE_BIND` n'est pas une adresse de bouclage |
| `GLAISE_VRAM_BUDGET_MB` | détecté | Un budget de mémoire vidéo, en Mio. À donner avec `GLAISE_RAM_BUDGET_MB`, ou laisser les deux vides pour la détection |
| `GLAISE_RAM_BUDGET_MB` | détecté | Un budget de mémoire système, en Mio. Même règle |
| `GLAISE_MOCK_SPEED` | `1` | Multiplie les durées simulées. Démo uniquement |
| `GLAISE_PROTOTYPE_LIBRARY` | aucun | Un dossier de cette machine qui contient une bibliothèque du prototype (son dossier `items`, son dossier de données ou son dépôt). L'interface propose alors de l'importer. Il est monté en lecture seule |
| `GLAISE_MODELS_DIR` | le volume `models` | Où sont rangés les modèles : un dossier de cette machine. Vrais workers uniquement |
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

Le jeton sert à ce téléchargement et à rien d'autre.

## Ce que le premier démarrage télécharge

La démo ne télécharge rien. Avec les vrais workers, chaque modèle est récupéré la première fois
qu'une tâche en a besoin, dans le volume `models` ; les démarrages suivants le réutilisent.

| Première utilisation de | Téléchargement | Modèle | Licence | Usage commercial |
| --- | --- | --- | --- | --- |
| Une image | environ 16 Go | FLUX.2 klein 4B | Apache-2.0 | autorisé |
| Un modèle 3D | environ 16 Go | TRELLIS.2 4B | MIT, avec DINOv3 sous la licence DINOv3 | sous conditions |
| Une relecture | environ 10 Go | Qwen3.5 9B (8 bits) | Apache-2.0 | autorisé |
| Un rig | environ 2 Go | SkinTokens | MIT | autorisé |
| Une animation | environ 2 Go | UniMate | CC BY-NC 4.0 | interdit |

Cela fait environ 44 Go pour toute la chaîne. Les tailles de l'image, du modèle 3D, de la
relecture et du rig viennent de l'en-tête de `compose.gpu.yaml`, celle de l'animation du README.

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

## Arrêter et effacer

- **Arrêter :** `docker compose down`, ou `task down`, qui arrête l'une ou l'autre variante. La
  bibliothèque et les modèles sont conservés.
- **Lire les journaux :** `docker compose logs`, ou `task logs` pour les suivre.
- **Effacer la bibliothèque :** `docker compose down --volumes` supprime le volume de données.
  Le commentaire de `compose.gpu.yaml` dit que le volume des modèles vous appartient : supprimez-le
  à la main avec `docker volume rm` une fois l'application arrêtée, ou supprimez un modèle depuis
  la fenêtre Modèles.

L'effacement est définitif : aucune copie n'est gardée.

## Une bibliothèque du prototype et SELinux

Définissez `GLAISE_PROTOTYPE_LIBRARY` avant de démarrer et la bibliothèque de l'interface propose
de l'importer. Sur un système avec SELinux en mode enforcing, le conteneur ne peut pas lire tel
quel un dossier de votre répertoire personnel. Étiquetez le dossier pour les conteneurs
(`chcon -Rt container_file_t`), ou démarrez le plan de contrôle sans étiquettes
(`security_opt: ["label=disable"]` dans un `compose.override.yaml`). Voyez les
[modes d'exécution](../../architecture/run-modes.md).
