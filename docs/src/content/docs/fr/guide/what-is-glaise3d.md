---
title: Qu'est-ce que Glaise3D ?
description: Ce que fait Glaise3D, où en est le projet et les principes qu'il garde de son prototype.
sidebar:
  order: 1
---

Glaise3D transforme un texte ou une image de référence en modèle 3D texturé, puis le rigge et
l'anime. Chaque étape tourne sur votre propre ordinateur. La glaise, c'est l'argile du modeleur.

![L'interface du prototype en mode simulation : une vue 3D au centre, les outils d'édition à gauche, les versions, la fiche d'identité et la bibliothèque à droite](../../../../assets/prototype-model-view.png)

*L'interface du prototype, en mode simulation (sans carte graphique, modèle synthétique). La
réécriture est livrée en anglais, en français et en sept autres langues.*

## La chaîne

| Étape | Ce qui se passe | Modèles et outils utilisés par le prototype |
| --- | --- | --- |
| Image | Un prompt devient une image, ou vous apportez la vôtre | FLUX 3 Klein, Qwen-Image 2.1 Turbo, FLUX.2 klein 4B |
| Détourage | Le sujet est séparé de son fond | RMBG-2.0, BiRefNet, ISNet |
| 3D | L'image devient un maillage avec des textures PBR | TRELLIS.2-4B ou Pixal3D |
| Export | Nettoyage, remaillage, cuisson des textures, préréglages polyvalent, jeu et rig | Export maison ; GLB, OBJ, STL |
| Contrôle qualité | Des modèles de vision locaux notent l'image et le modèle, critère par critère | llama.cpp avec Qwen3.8 27B, Gemma 4 12B, Qwen3.5 9B |
| Rig | Un squelette et des poids de skinning sont calculés à partir du maillage | SkinTokens, UniRig |
| Animation | Une phrase devient un clip de deux secondes sur ce squelette | UniMate ; export GLB et FBX |
| Pièces et assemblage | Un personnage est découpé en parties générées séparément, puis réassemblé | Maison |

Les modèles changent vite. Dans la réécriture ils sont décrits comme des données (un registre avec
licence, taille et besoins en mémoire), pas écrits en dur dans le code.

## Où en est le projet

Un prototype existe. Il a été construit sur une seule machine équipée d'une RTX 5090, et son
historique couvre une semaine, du 28 novembre au 4 décembre 2026. Il fonctionne et il a beaucoup
appris : le [rapport des origines](../../history/origins.md) consigne ce qui a été construit,
mesuré, gardé et écarté.

Ce prototype porte aussi la marque de sa vitesse. Ce dépôt est la réécriture qui en fait un projet
que d'autres peuvent lancer, lire et faire évoluer. Sa première version, la 1.0.0, est sortie le
6 décembre 2026 ; la [page des releases](https://github.com/Acrend/Glaise3D/releases) liste les
suivantes.

| | Prototype | Réécriture |
| --- | --- | --- |
| Matériel | Construit pour une RTX 5090 | NVIDIA RTX séries 30, 40 et 50, avec des [paliers de mémoire](../../guide/hardware.md) |
| Code | Passerelle Python dans un fichier de 2 365 lignes, script d'interface de 2 351 lignes | De petits modules reliés par des contrats typés |
| Langue | Français uniquement, jusqu'aux noms des tâches | Code en anglais ; interface en anglais, en français et en sept autres langues |
| Lancement | Le flux Task et Docker de l'auteur | Ce flux pour les développeurs, plus `docker compose up`, une archive Linux et une AppImage de bureau pour tous les autres |
| Changements | Une personne, git en local | Pull requests, CI, releases déclenchées par un tag |

Le plan et ses jalons sont dans la [feuille de route](roadmap.md). Le raisonnement est dans la
[vue d'ensemble de l'architecture](../../architecture/overview.md) et dans les
[fiches de décision](../../decisions/index.md).

## Les principes gardés du prototype

- **Local d'abord.** Rien ne quitte la machine. Rien n'y est installé non plus : tout tourne dans
  des conteneurs ou, sans Docker, dans des dossiers du répertoire de données de l'utilisateur.
- **Une étape ne remplace jamais sa référence sans la battre.** Tout affinage (reprojection,
  remaillage, tête détaillée) est comparé au modèle dont il part, sur un banc d'essai fixe. S'il
  perd, la référence reste.
- **Le juge conseille, il n'écarte jamais.** Les modèles de vision notent les résultats et
  signalent les défauts ; la décision vous revient.
- **Les licences sont visibles.** Certains modèles interdisent l'usage commercial. L'application
  indique quels outils ont produit chaque fichier et ce que cela implique.
