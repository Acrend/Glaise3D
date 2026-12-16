# Glaise3D

[![CI](https://github.com/Acrend/Glaise3D/actions/workflows/ci.yml/badge.svg)](https://github.com/Acrend/Glaise3D/actions/workflows/ci.yml)
[![Documentation](https://img.shields.io/badge/docs-acrend.github.io%2FGlaise3D-e0703a)](https://acrend.github.io/Glaise3D/fr/)
[![Licence : Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue)](LICENSE)

Glaise3D est un studio local qui transforme un prompt ou une image en modèle 3D texturé, puis le
rigge et l'anime, sur votre propre carte graphique NVIDIA. Rien ne quitte votre machine.

[Read in English](README.md) · [Documentation](https://acrend.github.io/Glaise3D/fr/) ·
[Feuille de route](docs/src/content/docs/fr/guide/roadmap.md)

> [!IMPORTANT]
> Chaque version publie ses images sur le GitHub Container Registry, une archive Linux et une
> AppImage de bureau qui font tourner les vrais workers sans Docker
> ([installation](docs/src/content/docs/fr/guide/installing.md)). L'installation depuis ces
> fichiers est récente et peu testée ; la construction depuis les sources, ci-dessous, fonctionne
> toujours.

## Ce qu'il fait

- Transforme un prompt en image, ou prend votre propre image.
- Transforme l'image en modèle 3D texturé, affiché dans une visionneuse.
- Donne au modèle un squelette et ses poids de skinning, puis crée des clips depuis une phrase.
- Relit une image ou un modèle 3D avec un modèle de vision local.
- Modifie une image, dessine un personnage, le découpe en pièces et les réassemble.
- Laisse choisir le modèle de chaque rôle, avec des versions allégées et des workflows prêts.
- Détecte le budget mémoire de la machine et charge, parque et supprime les modèles pour vous.
- Tourne entièrement sans GPU en mode démo, avec des workers simulés.

## Prérequis

- Docker avec Compose 2.24.4 ou plus récent, et [Task](https://taskfile.dev/installation/)
  (`go-task` sur certaines distributions Linux).
- Pour les vrais workers : un GPU NVIDIA et son runtime de conteneurs.
- Environ 44 Go de premiers téléchargements pour la chaîne par défaut.

## Démarrage rapide

```sh
git clone https://github.com/Acrend/Glaise3D.git
cd Glaise3D
task up       # la démo, avec des workers simulés
task up:gpu   # les vrais workers (première construction : environ une demi-heure, 8 Go de mémoire ou plus)
```

Ouvrez ensuite <http://localhost:7900>. `task` liste toutes les autres tâches.

## Modèles et licences

Le code est publié sous licence Apache 2.0. Chaque modèle garde sa propre licence, que
l'interface affiche. UniMate et RMBG-2.0 interdisent l'usage commercial : ils ne sont téléchargés
que sur demande. Certains modèles demandent un jeton Hugging Face, que vous saisissez dans la
fenêtre Modèles.

## Documentation

- [Qu'est-ce que Glaise3D ?](docs/src/content/docs/fr/guide/what-is-glaise3d.md)
- [Installation](docs/src/content/docs/fr/guide/installing.md) et
  [utiliser le studio](docs/src/content/docs/fr/guide/using-the-studio.md)
- [Dépannage](docs/src/content/docs/fr/guide/troubleshooting.md)
- [Matériel](docs/src/content/docs/guide/hardware.md) et
  [vue d'ensemble de l'architecture](docs/src/content/docs/architecture/overview.md) (en anglais)
- [Décisions d'architecture](docs/src/content/docs/decisions/index.md) (en anglais)

## Contribuer

Lisez [CONTRIBUTING.md](CONTRIBUTING.md) avant d'ouvrir une pull request. Les humains et les
agents de code suivent les règles de [AGENTS.md](AGENTS.md). Signalez les problèmes de sécurité
comme décrit dans [SECURITY.md](SECURITY.md). Le code est sous [licence Apache 2.0](LICENSE).
