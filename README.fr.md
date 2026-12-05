# Glaise3D

[![CI](https://github.com/Acrend/Glaise3D/actions/workflows/ci.yml/badge.svg)](https://github.com/Acrend/Glaise3D/actions/workflows/ci.yml)
[![Documentation](https://img.shields.io/badge/docs-acrend.github.io%2FGlaise3D-e0703a)](https://acrend.github.io/Glaise3D/fr/)
[![Licence : Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue)](LICENSE)

**D'une phrase ou d'une image à un modèle 3D texturé, riggé et animé, sur votre propre carte
graphique.**

Glaise3D est un studio d'IA local. Il enchaîne génération d'image, passage de l'image à la 3D,
préréglages d'export, contrôle qualité par des modèles de vision locaux, rig et animation, et rien
ne quitte votre machine. La glaise, c'est l'argile du modeleur.

[Read in English](README.md) · [Documentation](https://acrend.github.io/Glaise3D/fr/) ·
[Feuille de route](docs/src/content/docs/fr/guide/roadmap.md)

> [!IMPORTANT]
> **Pré-alpha.** Un prototype fonctionnel existe ; ce dépôt en est la réécriture complète. Ce qui
> tourne aujourd'hui, sur un GPU NVIDIA, c'est le premier vrai parcours dans le nouveau plan de
> contrôle et la nouvelle interface : une phrase devient une image (FLUX.2 klein 4B, Apache-2.0)
> et l'image un modèle 3D texturé (TRELLIS.2, MIT), affiché dans une vue 3D et gardé dans une
> première bibliothèque ; un modèle de vision local (Qwen3.5 9B, Apache-2.0) relit une image ou
> un modèle 3D à la demande, et un modèle 3D reçoit un squelette et ses poids de skinning
> (SkinTokens, MIT), puis un clip à partir d'une phrase (UniMate, CC BY-NC 4.0 : pas d'usage
> commercial, téléchargé seulement si vous l'acceptez), enregistrés en GLB et en FBX. Une seule
> demande peut tout enchaîner, du prompt au personnage avec ses cinq clips usuels. Une image se
> modifie, un personnage se tire d'une photo, se découpe en pièces et se réassemble en un seul
> modèle ; le budget mémoire est lu sur la machine, et une bibliothèque du prototype s'importe.
> Sans GPU, toute l'application tourne en **démo** avec des workers simulés.

![L'interface du prototype en mode simulation : une vue 3D au centre, les outils d'édition à gauche, les versions, la fiche d'identité et la bibliothèque à droite](docs/src/assets/prototype-model-view.png)

*L'interface du prototype, en mode simulation. La réécriture sera livrée en français et en
anglais.*

## Essayer la démo

Il faut Docker avec Compose v2, et aucun GPU. Un seul fichier suffit : il récupère l'image publiée
sur le GitHub Container Registry.

```sh
curl -O https://raw.githubusercontent.com/Acrend/Glaise3D/main/compose.yaml
docker compose up
```

Cela fonctionne à partir de la première version candidate : aucune image n'est encore publiée. En
attendant, construisez depuis les sources :

```sh
git clone https://github.com/Acrend/Glaise3D.git
cd Glaise3D
docker compose -f compose.yaml -f compose.build.yaml up --build   # ou, avec Task : task up
```

Ouvrez ensuite <http://localhost:7900>. Une construction depuis les sources prend quelques minutes
la première fois. Vous obtenez la vraie file de tâches, la vraie gestion de la mémoire et la vraie
interface ; les images et les modèles 3D sont des substituts produits par des workers simulés.

### Avec un GPU NVIDIA

Une fois le pilote NVIDIA et le container toolkit installés, ajoutez la surcouche qui remplace les
workers simulés par les vrais. Téléchargez `compose.gpu.yaml` à côté de `compose.yaml`, de la même
façon, puis :

```sh
docker compose -f compose.yaml -f compose.gpu.yaml up
```

Depuis les sources, ajoutez les deux surcouches de construction (`task up:gpu` fait la même
chose) :

```sh
docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
  -f compose.gpu.build.yaml up --build
```

La première construction depuis les sources compile des extensions GPU, ce qui prend une vingtaine
de minutes. La première image et le premier modèle 3D téléchargent chacun environ 16 Go de fichiers
de modèle dans un volume Docker, la première relecture environ 10 Go et le premier rig environ
2 Go ; les lancements suivants les réutilisent. Le modèle d'animation (environ 2 Go) n'est
récupéré qu'après votre accord sur sa licence, dans l'interface.

Le modèle 3D lit l'image avec DINOv3, que Meta ne donne qu'aux comptes qui ont accepté sa licence.
Acceptez-la sur la
[page du modèle](https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m), créez un jeton
de lecture dans vos réglages Hugging Face, et lancez l'application avec :

```sh
HF_TOKEN=hf_... docker compose -f compose.yaml -f compose.gpu.yaml up
```

Le jeton ne sert qu'à ce téléchargement. Sur une RTX 5090, un modèle prend environ une minute sur
une grille de 1024 et deux sur une grille de 1536, avec 9 et 16 Go de VRAM.

## Ce que ça fait

| Étape | Ce qui se passe |
| --- | --- |
| Image | Un prompt devient une image, ou vous apportez la vôtre |
| 3D | L'image devient un maillage avec des textures PBR |
| Export | Nettoyage, remaillage, cuisson des textures ; préréglages polyvalent, jeu et rig |
| Contrôle qualité | Des modèles de vision locaux notent le résultat, critère par critère |
| Rig et animation | Un squelette est calculé, puis une phrase devient un clip d'animation |
| Pièces et assemblage | Un personnage est découpé en parties, générées séparément puis réassemblées |

Chaque modèle et chaque outil a sa propre licence, et certaines interdisent l'usage commercial.
Glaise3D les suit et vous dit ce qu'un export vous permet de faire.

## Où en est le projet

Le prototype fait tourner toute la chaîne sur une machine équipée d'une RTX 5090. La réécriture
en fait un projet que d'autres peuvent lancer, lire et faire évoluer :

- **Matériel :** NVIDIA RTX séries 30, 40 et 50, avec des
  [paliers de mémoire](docs/src/content/docs/guide/hardware.md) jusqu'à 8 Go de VRAM (strict
  minimum, sans garantie).
- **Deux façons de le lancer :** le flux de développement (Task, Docker Compose, Playwright), et
  un simple `docker compose up` pour tous les autres.
- **Du code lisible :** un plan de contrôle en Rust, des workers de modèles en Python et une
  interface en TypeScript, reliés par des contrats typés. Ces choix sont
  [proposés et argumentés](docs/src/content/docs/decisions/index.md), pas définitifs.
- **Plus tard :** des paquets installables pour Linux, Windows et macOS.

| Version | Résultat |
| --- | --- |
| **0.0.1** | Fondations : documentation, décisions, CI/CD, releases automatisées |
| **0.1.0** | Squelette qui marche : passerelle, workers simulés, nouvelle interface, sans GPU |
| **0.2.0 à 0.8.0** | La chaîne, une étape à la fois, puis profils matériels et import de bibliothèque |
| **1.0.0** | Parité fonctionnelle avec le prototype, les deux modes de lancement documentés et testés |

## Documentation

La documentation technique est rédigée en anglais, la langue de travail du dépôt.

- [Qu'est-ce que Glaise3D ?](docs/src/content/docs/fr/guide/what-is-glaise3d.md)
- [Feuille de route](docs/src/content/docs/fr/guide/roadmap.md)
- [Vue d'ensemble de l'architecture](docs/src/content/docs/architecture/overview.md) (en anglais)
- [Fiches de décision](docs/src/content/docs/decisions/index.md) : les choix techniques et leurs
  raisons (en anglais)
- [Origines](docs/src/content/docs/history/origins.md) : ce que le prototype a construit, mesuré
  et appris (en anglais)

## Y travailler

Tout tourne dans des conteneurs. Il faut Docker avec Compose v2 et
[Task](https://taskfile.dev/installation/) (nommé `go-task` sur certaines distributions Linux).

```sh
task            # liste des tâches
task up         # construit et lance la démo sur http://localhost:7900
task up:gpu     # la même chose avec les vrais modèles (GPU NVIDIA, environ 44 Go à télécharger)
task up:release # lance les images publiées au lieu de construire (aussi : up:release:gpu)
task docs:dev   # site de documentation avec rechargement à chaud
task ci         # tout ce que lance la CI : linters, tests unitaires et d'intégration, tests navigateur
```

Lisez [CONTRIBUTING.md](CONTRIBUTING.md) avant d'ouvrir une pull request. Les contributions
(code, commits, tickets) se font en anglais. Humains et agents suivent les mêmes règles, écrites
une seule fois dans [AGENTS.md](AGENTS.md).

## Licence

Le code et la documentation sont publiés sous [licence Apache 2.0](LICENSE). Les modèles et outils
que Glaise3D pilote gardent leurs propres licences.
