---
title: Feuille de route
description: Les jalons, des fondations de la 0.0.1 à la parité fonctionnelle avec le prototype en 1.0.0.
sidebar:
  order: 2
---

> [!NOTE]
> Les jalons jusqu'à la 0.9.x sont écrits. Ils ont été construits dans cet ordre sur une seule
> branche et aucun n'a été publié sous son propre numéro : la version d'une release est choisie par
> le propriétaire au moment du tag ([releases](../../contributing/releases.md)).

La réécriture avance par fines tranches verticales. Chaque jalon laisse `main` dans un état qui se
lance, se teste en CI et se publie.

**Où en est-on :** tous les jalons jusqu'à la 0.9.x sont écrits. Les paragraphes ci-dessous
racontent comment chacun a été atteint, dans l'ordre de construction. Les jalons 0.1.0 et 0.2.0 sont
venus d'abord, puis l'essentiel du 0.3.0. Le plan de contrôle, des workers simulés et le premier
écran de l'interface ont tourné de bout en bout, sous tests navigateur. Avec `task up:gpu`, les deux
premiers vrais workers ont remplacé les workers simulés : texte vers image avec FLUX.2 klein 4B, et
image vers modèle 3D texturé avec TRELLIS.2, avec deux préréglages d'export. L'interface affiche le
modèle dans une vue 3D (rotation à la souris, modes texturé, couleur, argile et fil de fer). On peut
apporter une image au lieu d'en générer une, et exporter à nouveau un modèle avec un autre
préréglage. Ce qui manque toujours au 0.3.0 : le worker 3D n'a tourné que sur une RTX 5090, et ses
extensions sont compilées à la construction de l'image au lieu d'être téléchargées sous forme de
wheels.

L'essentiel du 0.4.0 existe aussi. Une bibliothèque regroupe chaque image avec les modèles et les
exports qui en sont tirés, avec une recherche par texte, des filtres, le choix de l'ordre et la
suppression. Plusieurs images d'un même prompt se génèrent en un clic, et un troisième vrai worker
relit une image à la demande : un modèle de vision local (Qwen3.5 9B, via llama.cpp) la note critère
par critère et liste ses défauts. La note s'affiche avec l'image et dans la bibliothèque, qu'on peut
lire meilleure note d'abord et où un clic fait relire les images affichées qui n'ont pas encore de
note (douze au plus). Un modèle 3D se relit aussi : chaque export s'accompagne d'une planche de six
vues du modèle, en couleurs puis en argile, affichée sous le modèle et lue par le même modèle de
vision. Une note ne cache jamais rien. Deux autres modèles de vision ont été ajoutés depuis (Gemma 4
12B et Qwen3.8 27B), choisis là où une relecture est demandée. Les duels entre deux résultats sont
laissés de côté.

Le 0.5.0 est terminé. Un modèle 3D terminé peut être riggé : un quatrième vrai worker lance
SkinTokens, tire un à trois rigs, lisse leurs poids de skinning quand les mesures disent que cela
aide, garde le meilleur et l'enregistre en GLB et en FBX. La vue 3D montre le squelette. À partir
d'un rig, une phrase demande un clip d'animation, que la vue 3D joue : un cinquième vrai worker
lance UniMate, tire un à quatre mouvements, repose chacun au sol, le lisse, le coupe à son cycle
quand une boucle est demandée, et garde celui qui a le moins de défauts mesurés, en GLB et en
FBX. Son modèle interdit l'usage commercial : il n'est téléchargé que si l'utilisateur l'accepte,
sur un écran qui pose la question
([ADR 0021](../../decisions/0021-rig-and-animation-workers.md)). La fiche d'identité d'un résultat
dit maintenant ce qu'on peut en faire, d'après les licences de tous les modèles de sa lignée. Une
requête chaîne maintenant les étapes : une image, puis son modèle 3D, son rig et les cinq clips
usuels (attente, marche, course, saut, attaque), menés par le plan de contrôle même quand la page
est fermée
([ADR 0022](../../decisions/0022-a-chain-is-steps-carried-by-a-job.md)). Les clips d'un personnage
se téléchargent en un seul GLB, et un modèle 3D en OBJ ou STL, assemblés dans l'interface à partir
des fichiers écrits par les workers
([ADR 0023](../../decisions/0023-derived-files-are-built-in-the-interface.md)).

L'interface a été reconstruite sur la mise en page du prototype pendant le 0.5.0 : une vue 3D qui
remplit le centre et vit toute la session, un onglet par étape d'une création, des vignettes dans la
bibliothèque et l'historique, les variantes et les versions à côté du modèle, des jauges de VRAM et
de RAM, des thèmes de couleurs (vingt palettes aujourd'hui, une palette personnelle et trois
habillages), et une mise en page téléphone.

Les versions 0.6.0, 0.7.0 et 0.8.0 ont été écrites ensuite. Pour la 0.6.0 : une image est modifiée
par une consigne, ou devient la vue de face d'un personnage tiré d'une photo, avec son dos et ses
profils. Ce qui est tiré d'une image est une entrée de la bibliothèque à part entière, qui nomme sa
source ([ADR 0025](../../decisions/0025-a-creation-drawn-from-another-keeps-a-source.md)). Un
cadrage, choisi ou lu dans le prompt, complète le prompt d'une image. Un personnage est découpé en
pièces, chacune dessinée seule et dotée de son modèle 3D ; un sixième vrai worker, sur le
processeur, place les pièces d'après l'image et un modèle d'un seul bloc du personnage entier, puis
les fusionne en un seul modèle avec une seule texture, et un éditeur déplace, tourne, redimensionne
et retourne une pièce entre les deux. Un modèle 3D a un nombre de triangles choisi, une normal map
qui garde le relief perdu à la réduction, est tourné face à l'avant, et reçoit l'image source
projetée sur sa texture. Sur une RTX 5090, le parcours entier a tourné d'un prompt à un personnage
assemblé. Ce que la 0.6.0 laisse de côté : la retopologie en quads. Sa faiblesse connue : les pièces
sont dessinées par FLUX.2 klein 4B, et non par le modèle d'image sur lequel le prototype avait réglé
ses consignes. Le corps, la tête avec ses cheveux, la tête chauve, les cheveux, les jambes, le bras,
la main et le pied ont été essayés sur six personnages. Les cheveux, le torse et les jambes sont
sortis justes une fois leur demande rédigée comme une consigne. Ce qui reste faible : une chaussure
peut prendre la couleur des vêtements, une tête chauve perd sa barbe, et un corps peut garder un
chapeau.

Pour la 0.7.0 : le budget mémoire est lu sur la machine (la carte, ce qui y est libre, la RAM), peut
être choisi dans l'interface et est alors retenu. Un panneau ouvert depuis les jauges montre ce qui
occupe la mémoire et range ou décharge le modèle d'un worker au repos. Une fenêtre liste chaque
modèle avec sa licence, sa taille sur disque, la présence de ses fichiers et s'il tient dans le
budget, le télécharge et le supprime ([ADR
0024](../../decisions/0024-the-memory-budget-is-detected-and-models-are-managed-from-the-interface.md)).
Ce qu'elle laisse de côté : les modèles d'image et de 3D ont un mode réduit mesuré
([matériel](../../guide/hardware.md)) ; le juge, le rig et l'animation n'ont pas tourné sous un
budget, et aucune vraie carte de moins de 32 Go n'a rien fait tourner.

Pour la 0.8.0 : une bibliothèque du prototype est importée depuis l'interface. Chaque image,
modèle 3D, rig et clip devient un job terminé dont le fichier est copié
([ADR 0026](../../decisions/0026-a-prototype-library-is-imported-as-finished-jobs.md)) ; les 646
éléments d'une vraie bibliothèque sont passés. La bibliothèque se lit page par page, s'affiche en
grille ou en liste, se parcourt aux flèches du clavier et marque ce qui n'a jamais été ouvert.
Deux modèles d'une création se comparent côte à côte, caméras liées.

Pour la 0.9.x, les versions candidates, l'empaquetage est écrit. Un workflow réutilisable construit
les sept images (l'application et les six workers) et les publie sur le GitHub Container Registry
quand le propriétaire pousse un tag de version. `compose.yaml` et `compose.gpu.yaml` récupèrent
désormais ces images, et les constructions depuis les sources sont passées dans deux surcouches,
`compose.build.yaml` et `compose.gpu.build.yaml`, que le Taskfile utilise pour que le flux des
développeurs ne change pas. [Mettre à jour](upgrading.md), c'est indiquer une version plus récente :
la bibliothèque est copiée, puis mise à niveau sur place, et une bibliothèque écrite par une version
plus récente est refusée sans être touchée ([ADR
0028](../../decisions/0028-a-library-is-upgraded-in-place-after-a-copy.md)). L'application s'ouvre à
une autre machine avec un seul jeton, demandé par le plan de contrôle lui-même, qui refuse de
démarrer joignable sans jeton ([ADR
0027](../../decisions/0027-one-token-opens-the-application-to-another-machine.md)). Un guide
utilisateur couvre l'installation, l'atelier, l'accès à distance et le dépannage, en français et en
anglais. Un modèle 3D accepte jusqu'à quatre millions de triangles au lieu de 500 000, et les
réglages fins du prototype reviennent sous Avancé : taille de texture, lissage, netteté, carte métal
franche, pas et guidage de la géométrie. Le logo de l'application prend les couleurs de la palette.
L'installation depuis les images publiées est récente et peu testée.

Depuis, une tâche tourne avec un modèle parmi plusieurs, choisi à chaque demande ([ADR
0029](../../decisions/0029-a-task-runs-with-one-of-several-models.md)) : FLUX 3 Klein et
Qwen-Image 2.1 Turbo à côté de FLUX.2 klein 4B, avec des versions allégées des modèles d'image ;
Pixal3D à côté de TRELLIS.2, et RMBG-2.0 à côté de BiRefNet pour le détourage ([ADR
0030](../../decisions/0030-shape-cutout-choice.md)) ; UniRig à côté de SkinTokens ([ADR
0031](../../decisions/0031-unirig-in-the-rig-worker.md)). La fenêtre Modèles propose des
workflows qui règlent ces choix pour une taille de carte, et reçoit le jeton Hugging Face que
certains modèles demandent ([ADR
0032](../../decisions/0032-a-hugging-face-token-entered-in-the-interface.md)).

Le nettoyage d'un export est revenu aussi ([ADR
0038](../../decisions/0038-an-export-drops-the-walls-nobody-sees.md)) : les parois qu'aucune
caméra ne voit, qui prenaient la moitié des triangles et de la texture de chaque fichier, sont
retirées, les miettes partent sous une part choisie de la surface, et un modèle fait pour un rig
a ses ouvertures rebouchées. Un worker 3D construit depuis les sources peut aussi recevoir
nvdiffrast, choisi à chaque demande et compté dans la licence de ce qu'il produit ([ADR
0039](../../decisions/0039-nvdiffrast-may-be-added-by-who-builds-the-worker.md)).

Une série de durcissements et de corrections a suivi le 7 décembre. Un worker ne répond plus qu'au
plan de contrôle : il écoute sur l'adresse locale sauf indication contraire et refuse une requête
envoyée par une page web ([ADR 0043](../../decisions/0043-a-worker-answers-only-the-control-plane.md)),
et l'interface est servie avec une politique de sécurité du contenu et des en-têtes qui interdisent
de l'afficher dans un cadre ([ADR
0044](../../decisions/0044-the-interface-is-served-with-a-content-security-policy.md)). L'import
d'une bibliothèque du prototype ne suit plus les liens symboliques, et le flux d'événements se
termine avec sa session. Supprimer un modèle retire ses fichiers un par un et garde ceux qu'un autre
modèle lit encore. Un travail en attente échoue quand son worker reste injoignable au lieu
d'attendre sans fin. Le nombre d'images d'une invite se choisit de 1 à 16, et le modèle d'une étape
se choisit depuis sa puce dans l'en-tête. La même nuit a mesuré chaque modèle d'image et de 3D sur
une RTX 5090. Elle a trouvé que le juge par défaut donne 100
à la plupart des images, et que deux exports d'un même latent ne donnaient pas le même fichier. Les
corrections des deux attendent la relecture du propriétaire.

Un modèle 3D fini peut être repeint de tous les côtés par
[UltraTex](https://github.com/yiboz2001/UltraTex) : six vues peintes à partir de l'image source,
posées sur la texture du modèle, la couleur de base et, sur demande, le métal et la rugosité. Il
tourne dans le worker 3D, à partir de fichiers qui ne demandent aucun compte (12,1 Go au lieu des
35,5 Go du prototype), en une trentaine de secondes de peinture sur une RTX 5090. Son modèle
interdit l'usage commercial : il n'est téléchargé que depuis la fenêtre Modèles, une fois sa
licence acceptée ([ADR
0049](../../decisions/0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md), qui l'avance
d'après la 1.0 à la 1.0). [MV-Adapter](https://github.com/huanngzh/MV-Adapter), sur SDXL, est l'autre
choix : les couleurs seules, en une vingtaine de secondes de peinture, et ses résultats peuvent
servir à un usage commercial ([ADR
0054](../../decisions/0054-mv-adapter-repaints-a-model-beside-ultratex.md)).

La projection de l'image, la tête d'un personnage redessinée et cette peinture sont les trois
étapes du post-traitement d'un modèle : chacune s'active ou non avant de faire le modèle, elles
s'exécutent dans l'ordre choisi, chacune sur le résultat de la précédente, et chacune garde sa
propre version ([ADR
0060](../../decisions/0060-the-textures-of-a-model-are-post-processed-by-steps-run-in-the-order-chosen.md)).

nvdiffrast arrive de la même façon dans les images publiées : son wheel, compilé une fois pour le
worker 3D, se télécharge depuis la fenêtre Modèles quand l'utilisateur accepte sa licence, et les
images restent sans lui ([ADR 0057](../../decisions/0057-nvdiffrast-is-downloaded-like-a-model.md)).

| Version | Résultat | Terminé quand |
| --- | --- | --- |
| **0.0.1** | Fondations : site de documentation, fiches de décision, rapport des origines, CI/CD, releases déclenchées par un tag | Le site est en ligne et un tag poussé par le propriétaire publie une release |
| **0.1.0** | Squelette qui marche : plan de contrôle, workers simulés et coquille de la nouvelle interface | `docker compose up` affiche l'interface en mode démo sans carte graphique, et les tests navigateur tournent en CI |
| **0.2.0** | Premier vrai chemin : du texte à l'image par le SDK des workers ; vrais téléchargements de modèles | Une image est générée sur GPU par la nouvelle pile |
| **0.3.0** | De l'image à la 3D, avec préréglages d'export et visionneuse ; extensions compilées une fois pour RTX 30, 40 et 50 | Un GLB texturé est produit et affiché sur au moins deux générations de GPU |
| **0.4.0** | Contrôle qualité par des modèles de vision locaux ; bibliothèque avec recherche, filtres et variantes | Un lot est généré, noté et parcouru |
| **0.5.0** | Rig et animation | Un personnage riggé et animé est exporté en GLB et en FBX |
| **0.6.0** | Pièces et assemblage | Un personnage est découpé, régénéré pièce par pièce et réassemblé |
| **0.7.0** | Profils matériels et panneau mémoire | Le même build s'adapte aux [paliers de mémoire](../../guide/hardware.md) |
| **0.8.0** | Import d'une bibliothèque du prototype ; interface complète en français et en anglais | Une bibliothèque existante s'ouvre dans la nouvelle application |
| **0.9.x** | Versions candidates : images précompilées, chemin de mise à jour, documentation complète | Des testeurs extérieurs l'installent en une commande |
| **1.0.0** | Parité fonctionnelle avec le prototype, les deux modes de lancement documentés et testés | Chaque ligne de la liste de parité du [rapport des origines](../../history/origins.md) est couverte ou explicitement abandonnée |

La [page de parité](../../guide/parity.md) (en anglais) suit la liste ligne par ligne : ce qui est
fait, dans quelle version le reste est prévu, et ce qu'il est proposé de laisser hors de la 1.0.

Des paquets installables pour Linux, Windows et macOS : Linux vient d'abord, avant la 1.0.0 ([ADR
0037](../../decisions/0037-linux-packages-come-first-and-stay-small.md), qui remplace l'[ADR
0014](../../decisions/0014-desktop-packaging-stays-open.md)). Chaque release porte déjà la démo en
archive Linux qui tourne sans Docker, et la même démo se construit en application de bureau, une
fenêtre à elle dans une seule AppImage ([ADR
0058](../../decisions/0058-the-desktop-application-is-a-window-around-the-interface.md)). La page
des [paquets natifs](../../architecture/native-packages.md) (en anglais) planifie la suite : un
petit paquet (une AppImage d'abord) dont les moteurs, PyTorch et les bibliothèques CUDA,
s'installent depuis l'interface comme les modèles, et les pistes ouvertes pour Windows (WSL 2
d'abord) et macOS (un client d'une machine à GPU d'abord, puis ce que Metal sait faire tourner).

Pistes regardées et pas commencées :

- **Des maillages plus denses sans dépliage UV.** Au-dessus de quatre millions de triangles,
  c'est le dépliage UV qui prend le temps (sept minutes d'un export de huit). Un maillage aussi
  dense peut porter ses couleurs sur ses sommets, sans aucun dépliage : une façon d'exporter la
  surface brute (10 à 24 millions de triangles) pour l'impression ou la sculpture.
- **Un affinage de la géométrie** avec
  [Direct3D-V3](https://github.com/DreamTechAI/Direct3D-V3) (code MIT), qui prend un maillage
  grossier comme le nôtre et rend un maillage de deux à cinq millions de triangles, sans
  textures. Il prendrait la place de l'affinage du relief essayé par le prototype. Mesuré sur
  une RTX 5090 en 1536, sur deux sujets : 65 et 130 secondes, 13 et 15 Go de VRAM. Sa surface
  est plus lisse et un visage sort plus net, mais le petit relief, rivets ou fourrure, est
  lissé : il est laissé de côté pour l'instant
  ([ADR 0045](../../decisions/0045-ultratex-may-repaint-a-model-and-direct3d-v3-waits.md)).
- **Les textures WebP**, la dernière option avancée du prototype qui n'est pas revenue.

Commencé, à la demande et expérimental : **un maillage en quads de la tête** dont les arêtes
suivent des dessins du modèle d'image, avec des boucles fermées autour des yeux, des narines, de la
bouche et des oreilles, fait à côté du modèle et vérifié avant d'être rendu ([ADR
0068](../../decisions/0068-the-quads-of-a-head-follow-drawings-of-the-image-model.md)). Ses trois
tâches existent dans les workers d'image et de forme ; le worker simulé et l'interface viennent
ensuite. Le placement de ses anneaux est assisté : il n'a été validé que sur des visages humains.

## Comment les versions avancent

Les numéros de version sont choisis par le propriétaire à partir des pull requests fusionnées depuis
la dernière release, selon le [versionnage sémantique](https://semver.org/lang/fr/). Avant la 1.0.0,
une nouvelle capacité augmente le numéro mineur et un correctif le numéro de patch. Les détails sont
dans la page [releases](../../contributing/releases.md).
