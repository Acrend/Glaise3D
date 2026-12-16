---
title: Feuille de route
description: Où en est Glaise3D après la 1.2.0, ce qui est fusionné pour la prochaine release, et la suite.
sidebar:
  order: 2
---

La réécriture avance par fines tranches verticales : chaque changement laisse `main` dans un état
qui se lance, se teste en CI et se publie. La version d'une release est choisie par le propriétaire
au moment du tag ([releases](../../contributing/releases.md)).

## Où en est-on

Glaise3D a atteint la parité avec le prototype en **1.0.0** : une seule demande enchaîne une image,
son modèle 3D texturé, son rig et ses clips, sur le GPU NVIDIA de l'utilisateur. La [page de
parité](../../guide/parity.md) (en anglais) suit la liste du prototype ligne par ligne. Chaque
release depuis est une étape :

| Release | Date | Ce qu'elle a apporté |
| --- | --- | --- |
| **1.0.0** | 2026-12-06 | Toute la chaîne depuis une seule demande, portée par le plan de contrôle même page fermée ; des personnages découpés en morceaux puis fusionnés en un seul modèle ; la relecture de qualité par des modèles de vision locaux ; le choix du modèle de chaque rôle ([ADR 0029](../../decisions/0029-a-task-runs-with-one-of-several-models.md)) ; le budget mémoire lu sur la machine et les modèles gérés depuis l'interface ; l'import d'une bibliothèque du prototype ; des images précompilées, la mise à jour sur place et l'accès à distance par un jeton |
| **1.0.1** | 2026-12-07 | Durcissement : les workers ne répondent qu'au plan de contrôle ([ADR 0043](../../decisions/0043-a-worker-answers-only-the-control-plane.md)) et l'interface est servie avec une politique de sécurité du contenu ([ADR 0044](../../decisions/0044-the-interface-is-served-with-a-content-security-policy.md)) ; des exports plus légers, sans les parois que personne ne voit ([ADR 0038](../../decisions/0038-an-export-drops-the-walls-nobody-sees.md)), qui donnent deux fois le même fichier ([ADR 0046](../../decisions/0046-an-export-gives-the-same-file-twice.md)) ; un juge plus exigeant ; une cinquantaine de correctifs |
| **1.1.0** | 2026-12-09 | Un modèle repeint de tous les côtés par UltraTex ou MV-Adapter ([ADR 0049](../../decisions/0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md), [ADR 0054](../../decisions/0054-mv-adapter-repaints-a-model-beside-ultratex.md)) ; la tête d'un personnage redessinée ; des étapes de post-traitement lancées dans l'ordre choisi ([ADR 0060](../../decisions/0060-the-textures-of-a-model-are-post-processed-by-steps-run-in-the-order-chosen.md)) ; nvdiffrast téléchargé comme un modèle ([ADR 0057](../../decisions/0057-nvdiffrast-is-downloaded-like-a-model.md)) ; la démo dans une fenêtre de bureau sous Linux ([ADR 0058](../../decisions/0058-the-desktop-application-is-a-window-around-the-interface.md)) ; sept langues d'interface de plus ; le flux pour carte de 8 Go lancé sur une vraie carte |
| **1.2.0** | 2026-12-10 | Les vrais workers sans Docker sous Linux : le moteur de chaque worker installé depuis la fenêtre des modèles, `glaise serve --launch local`, et l'application de bureau qui les lance quand elle trouve un pilote NVIDIA ([ADR 0063](../../decisions/0063-an-engine-is-a-folder-installed-by-uv-from-the-locks-of-the-package.md)) ; une plus grande taille de peinture pour repeindre ; des paupières lissées sur une tête redessinée ; des versions plus légères de FLUX.2 klein 4B et de FLUX 3 Klein |

Les notes de chaque release, avec ce qui change à la mise à jour, sont sur la [page des
releases](https://github.com/Acrend/Glaise3D/releases).

## Fusionné pour la prochaine release

- **Les vêtements.** Une étape Textile découpe des vêtements, tirés d'une bibliothèque de patrons,
  au collisionneur d'un rig, les ajuste en couches et les simule sur un clip avec Blender, ou avec
  NeDO pour un essai rapide ([ADR
  0066](../../decisions/0066-clothes-are-cut-to-the-collider-of-a-rig-and-simulated-by-blender.md),
  [ADR 0067](../../decisions/0067-nedo-cloth-simulation.md)). Une simulation peut encore laisser un
  peu de contact entre le tissu et le corps.
- **Un maillage en quads de la tête**, à la demande et expérimental : ses arêtes suivent des
  dessins du modèle d'image, avec des boucles fermées autour des yeux, des narines, de la bouche et
  des oreilles, fait à côté du modèle et vérifié avant d'être rendu ([ADR
  0068](../../decisions/0068-the-quads-of-a-head-follow-drawings-of-the-image-model.md)).
  Ses anneaux sont placés sur le dessin et se déplacent à la main dans l'interface. Il n'a été
  validé que sur des visages humains.

## La suite

- **Les vrais workers sur un vrai bureau.** L'application de bureau en mode réel n'a tourné qu'en
  tests, et l'interface ne vérifie pas encore les bibliothèques de l'hôte dont le llama-server du
  juge a besoin (libgomp, libssl).
- **Les petites cartes.** Seuls les modèles d'image et de 3D sont mesurés sous un budget réduit, et
  une seule vraie carte de 8 Go a lancé le flux 8 Go ; le juge, le rig et l'animation n'ont pas
  tourné sous un budget ([matériel](../../guide/hardware.md)). Le flux 8 Go devrait
  atteindre la vitesse des mêmes modèles dans ComfyUI.
- **Le juge.** La relecture des images est utilisable ; celle des modèles 3D note encore trop haut.
- **Les exports.** Deux exports d'un même modèle ne donnent le même fichier que tant que le worker
  n'a pas redémarré : une partie de la chaîne 3D se règle une fois par processus.
- **La retopologie en quads du modèle entier.** Pas faite : l'étude de la tête ci-dessus est la
  piste.
- **Windows et macOS.** Linux vient d'abord ([ADR
  0037](../../decisions/0037-linux-packages-come-first-and-stay-small.md)). Sous Windows, les vrais
  workers tourneraient dans une distribution WSL 2 à eux ([ADR
  0059](../../decisions/0059-on-windows-the-real-workers-run-in-a-wsl-2-distribution-of-their-own.md),
  proposée) ; sur un Mac, le studio serait d'abord le client d'une machine à GPU. La page des
  [paquets natifs](../../architecture/native-packages.md) (en anglais) porte le plan.

Pistes regardées et pas commencées :

- **Des maillages plus denses sans dépliage UV.** Au-dessus de quatre millions de triangles,
  c'est le dépliage UV qui prend le temps (sept minutes d'un export de huit). Un maillage aussi
  dense peut porter ses couleurs sur ses sommets, sans aucun dépliage : une façon d'exporter la
  surface brute (10 à 24 millions de triangles) pour l'impression ou la sculpture.
- **Un affinage de la géométrie** avec
  [Direct3D-V3](https://github.com/DreamTechAI/Direct3D-V3) (code MIT), qui prend un maillage
  grossier comme le nôtre et rend un maillage de deux à cinq millions de triangles, sans
  textures. Mesuré sur une RTX 5090 en 1536, sur deux sujets : 65 et 130 secondes, 13 et 15 Go de
  VRAM. Sa surface est plus lisse et un visage sort plus net, mais le petit relief, rivets ou
  fourrure, est lissé : il est laissé de côté pour l'instant ([ADR
  0045](../../decisions/0045-ultratex-may-repaint-a-model-and-direct3d-v3-waits.md)).
- **Les textures WebP**, la dernière option avancée du prototype qui n'est pas revenue.

## Le chemin jusqu'à la 1.0.0

Les jalons ci-dessous ont été construits dans cet ordre sur une seule branche, et aucun n'a été
publié sous son propre numéro : ils sont arrivés ensemble aux utilisateurs avec la 1.0.0.

| Version | Résultat | Terminé quand |
| --- | --- | --- |
| **0.0.1** | Fondations : site de documentation, décisions d'architecture, rapport des origines, CI/CD, releases déclenchées par un tag | Le site est en ligne et un tag poussé par le propriétaire publie une release |
| **0.1.0** | Squelette qui marche : plan de contrôle, workers simulés et nouvelle coquille d'interface | `docker compose up` montre l'interface en mode démo sans GPU, et les tests navigateur tournent en CI |
| **0.2.0** | Premier vrai chemin : texte vers image via le SDK des workers ; vrais téléchargements de modèles | Une image est générée sur un GPU depuis la nouvelle pile |
| **0.3.0** | De l'image à la 3D, avec préréglages d'export et visionneuse ; extensions compilées une fois pour RTX 30, 40 et 50 | Un GLB texturé est produit et affiché sur au moins deux générations de GPU |
| **0.4.0** | Relecture de qualité par des modèles de vision locaux ; bibliothèque avec recherche, filtres et variantes | Un lot est généré, noté et parcouru |
| **0.5.0** | Rig et animation | Un personnage riggé et animé est exporté en GLB et FBX |
| **0.6.0** | Morceaux et assemblage | Un personnage est découpé, régénéré par morceau et réassemblé |
| **0.7.0** | Profils matériels et panneau mémoire | Le même build s'adapte aux [paliers de mémoire](../../guide/hardware.md) |
| **0.8.0** | Import d'une bibliothèque du prototype ; interface complète en anglais et en français | Une bibliothèque existante s'ouvre dans la nouvelle application |
| **0.9.x** | Versions candidates : images précompilées, chemin de mise à jour, documentation complète | Des testeurs extérieurs l'installent en une commande |
| **1.0.0** | Parité fonctionnelle avec le prototype, les deux modes de lancement documentés et testés | Chaque ligne de la liste de parité du [rapport des origines](../../history/origins.md) est couverte ou explicitement abandonnée |

## Comment les versions avancent

Les numéros de version sont choisis par le propriétaire à partir des pull requests fusionnées depuis
la dernière release, selon le [versionnage sémantique](https://semver.org/lang/fr/) : une nouvelle
capacité augmente le numéro mineur, un correctif le numéro de patch, et un changement incompatible
le numéro majeur. Les détails sont dans la page [releases](../../contributing/releases.md).
