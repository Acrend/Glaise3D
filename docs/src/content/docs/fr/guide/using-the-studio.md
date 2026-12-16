---
title: Utiliser l'atelier
description: Un parcours d'une phrase à un personnage animé - images, modèles 3D, relectures, rigs, animations, pièces, bibliothèque et panneau mémoire.
sidebar:
  order: 3
---

Cette page suit l'ordre dans lequel on rencontre les choses dans l'interface. Les noms des
boutons et des champs sont ceux que l'interface affiche en français. La démo les montre tous,
avec des résultats simulés ; voyez [Installation](installing.md).

> [!NOTE]
> Tout ce qui suit existe, mais tout n'est pas aussi solide. La
> [feuille de route](roadmap.md) et la [page de parité](../../guide/parity.md) disent ce qui est
> faible. En particulier, les pièces d'un personnage sont dessinées par FLUX.2 klein 4B et n'ont
> été essayées que sur six personnages : une chaussure peut prendre la couleur des vêtements, une
> tête chauve perd sa barbe, et une pièce ratée se refait seule.

## L'écran

La visionneuse 3D occupe le centre et reste pour toute la session. Un onglet par étape (image,
modèle 3D, rig et animation) la surmonte, et la bibliothèque, avec ses vignettes, est à côté.
L'en-tête contient le bouton **Générer**, les workers avec leur état (au repos, au travail,
injoignable), les jauges de mémoire, la fenêtre Modèles, la palette de couleurs, le menu des
langues et la version. La pastille d'un worker nomme le modèle choisi pour sa tâche principale :
faire une image pour le worker d'image, un modèle 3D pour le worker 3D. Un clic dessus liste les
modèles de cette tâche, avec leur licence et s'ils sont téléchargés, et en choisit un. Les autres
tâches d'un worker, comme retoucher une image ou dessiner une pièce, gardent leur propre choix dans
la fenêtre Modèles, où l'on choisit aussi sur un téléphone. Tant qu'aucune création n'est ouverte,
la visionneuse dit « De l'idée à l'objet ».

L'interface parle anglais, français, allemand, espagnol, italien, russe, arabe (de droite à
gauche), chinois et japonais. L'anglais et le français sont toujours complets ; les autres langues
sont traduites par passes, et un message qui leur manque s'affiche en anglais. Quand une langue en
manque plus que quelques-uns, le menu la marque **partiel**. Un drapeau accompagne le nom de chaque
langue, dans le menu et sur son bouton : on retrouve le menu même après avoir choisi une langue
qu'on ne sait pas lire.

## Générer une image

Appuyez sur **Générer**. La fenêtre propose deux sources : **Depuis un texte** et **Depuis une
image**.

Avec **Depuis un texte**, écrivez un **Prompt**. Réglages facultatifs :

- **Graine (facultatif)** : un nombre entier de 0 à 4294967295. Laissée vide, la graine est
  aléatoire.
- **Nombre d'images** : plusieurs images d'un même prompt, pour garder la meilleure : n'importe
  quel nombre entier de 1 à 16, saisi ou ajusté avec **−** et **+**. Avec une graine, elles
  prennent les graines suivantes.
- **Format** : Auto (portrait si personnage), Carré, Portrait 2:3 ou Paysage.
- **Définition** : Standard (~1 Mpx) ou Haute (plus lent).

Le **Cadrage adapté à la 3D** dit comment le sujet est dessiné : seul, entier, sur un fond
neutre, sous une lumière douce. Choisissez **Auto** (selon prompt), **Objet** (vue 3/4),
**Personnage** (face, pose A), **Créature** (corps entier) ou **Libre** (prompt seul). Si le
prompt montre un objet tenu, la fenêtre avertit qu'il se soude à la main en 3D et gêne le rig :
mieux vaut un personnage aux mains vides et l'objet généré à part, avec le cadrage Objet.

Avec **Depuis une image** (le bloc **Votre image**), choisissez un fichier PNG, JPEG
ou WebP de 64 Mo au maximum, ou déposez-le sur le panneau.

Le résultat apparaît dans la visionneuse, avec sa progression, et dans la bibliothèque. Un seul
travail GPU s'exécute à la fois : les autres sont **En attente**, et vous pouvez **Annuler** un
travail.

## Faire relire une image

**Faire relire cette image** demande au modèle de vision de lire l'image. Vous obtenez une **Note
d'ensemble** sur 100, un verdict (Bon, À regarder, Faible), une liste de **Défauts** avec leur
gravité (Bloquant, Majeur, Mineur) et une note sur 10 pour chacun des **Critères** : Anatomie,
Structure de l'objet, Netteté et artefacts, Fidélité à la demande, Exploitable en 3D.

Une relecture est l'avis d'un modèle de vision. Il peut se tromper, et rien n'est caché ni
écarté à cause de lui. La note est affichée avec l'image et dans la bibliothèque. **Lire la
relecture** la rouvre, et **La faire relire à nouveau** en demande une nouvelle.

## Modifier une image par une consigne

**Modifier cette image** prend une **Consigne** : dites ce qu'il faut changer. Les suggestions
sont « Enlève les cheveux », « Enlève le chapeau », « Enlève ce qu'il tient, mains vides »,
« Enlève la cape » et « Bras écartés du corps, pose en A ». L'image modifiée apparaît comme une
nouvelle création dans la bibliothèque, et elle dit de quelle image elle est **Tirée**.

## Un personnage à partir d'une photo

**En tirer un personnage** transforme n'importe quelle photo en jeu d'images dont la 3D a besoin.
Dites de qui il s'agit sous **De qui s'agit-il ?** (facultatif si l'image ne montre qu'un
personnage ; suggestions : « la femme de gauche », « le personnage au premier plan »…), et le
personnage est redessiné seul, en pied et de face, puis de dos et de profil.

- **Images à produire** : Face, Dos, Profil gauche, Profil droit. Dos et profils sont dessinés
  d'après la face.
- **Pose** : Bras écartés (pose en A), Bras à l'horizontale (pose en T) ou Pose de la photo.
- **Garder ce qu'il tient** : décoché, les mains sont vides, ce qui est plus simple à modeler et
  à animer.

**Composer le jeu d'images** lance le travail.

## Le modèle 3D

**Créer le modèle 3D** transforme une image en modèle texturé. Sous une image de la scène, il
ouvre le panneau **Générer** sur cette image, avec seulement les réglages du modèle 3D et le rig
et les animations qui peuvent le suivre ; le panneau d'édition propose le même formulaire. Les
options :

- **Maillage et textures livrés** : trois gros boutons qui règlent d'un coup tout ce qui suit.
  *Polyvalent* donne 500k faces et des textures 4K ; *Jeu / rendu temps réel* donne 60k faces et des
  textures 2K ; *Rig / animation* est l'export jeu à 50k faces. **Enregistrer comme préréglage**
  garde vos propres réglages sous un nom, à côté d'eux.
- **Finesse de la géométrie** : Rapide (512), Standard (1024) ou Maximale (1536).
- **Export** : le réglage d'export du fichier, Polyvalent ou Jeu.
- **Modèle** et **Détourage** : quel modèle fait la forme (TRELLIS.2 ou Pixal3D) et lequel détoure
  le sujet de l'image (BiRefNet ou RMBG-2.0). Un modèle dont les fichiers manquent est marqué
  « À télécharger ». Chaque choix montre sa licence.
- **Cuisson** : ce qui dessine les textures, les vues du modèle et la projection de l'image : le
  rasteriseur du worker ou nvdiffrast, chacun avec sa licence. nvdiffrast est réservé à la
  recherche et à l'évaluation : il se télécharge depuis la fenêtre Modèles une fois sa licence
  acceptée ([Installation](installing.md)), et un modèle fait avec lui est marqué interdit à
  l'usage commercial.
- **Post-traitement** : ce qui est fait aux textures une fois le modèle créé. Trois étapes,
  chacune avec son interrupteur. **2D · devant**, activée par défaut, plaque l'image avec le
  moteur de cuisson sur ce qu'elle voit : une face nette en quelques secondes, le dos tel que le
  modèle 3D l'a deviné. **Tête · redessinée**, pour un personnage : un script découpe la tête, la
  dessine seule du point de vue de l'image, le modèle d'image choisi la redessine nette, puis
  elle est replaquée sur le modèle, qui ne bouge pas ; **Force du redessin de la tête** règle ce
  qui est redessiné. Le visage est bien plus net ; l'arrière de la tête garde ses couleurs. Trois
  tâches de plus
  ([ADR 0055](../../decisions/0055-the-picture-is-laid-onto-the-head-only-after-the-head-is-drawn-again.md)).
  **Lisser les paupières**, activé par défaut, lisse d'abord le relief que le modèle 3D a donné
  aux cils, là où un détecteur de visage trouve les yeux sur l'image redessinée : les cils peints
  ne tombent plus à côté. Rien ne bouge devant le nez (un bord de chapeau, une visière) ni au
  cou. Les faits de la version disent si c'est fait
  ([ADR 0062](../../decisions/0062-the-eyelids-of-a-redrawn-head-are-smoothed-before-it-is-laid.md)).
  **3D · tous les côtés** repeint le modèle à partir de six vues : une repeinture (plus bas),
  réglée ici avec son **Peintre**, **Métal et rugosité aussi** et sa **Finesse de la peinture**.
  Tant que les fichiers du peintre manquent, le formulaire renvoie à la fenêtre **Modèles**. Les
  trois interrupteurs éteints, le modèle garde les seules couleurs du modèle 3D.

  Les étapes activées s'exécutent de haut en bas, et les flèches d'une ligne la montent ou la
  descendent. Chaque étape travaille sur le modèle écrit par la précédente et garde sa propre
  version : un ordre s'essaie, puis se compare. Là où deux étapes touchent la même surface, la
  dernière recouvre la première : avec 3D puis 2D, l'image recouvre la peinture là où elle fait face
  au modèle et rapproche des siennes les couleurs des autres côtés ; avec 2D puis 3D, la peinture
  recouvre la projection, et le modèle projeté reste la version d'avant. Du plus large au plus fin
  (3D, puis 2D, puis la tête) est un bon ordre de départ. Une projection 2D placée en premier se
  fait avec le modèle lui-même, sans étape en plus ; ailleurs, c'est une étape de quelques secondes
  ([ADR 0060](../../decisions/0060-the-textures-of-a-model-are-post-processed-by-steps-run-in-the-order-chosen.md)).
  Les pièces d'un personnage ne proposent que la projection 2D.
- **Nombre de faces** : un bouton par niveau (Rig, Jeu, Polyvalent, Élevé, Très élevé, Maximum), ou
  **Nombre exact de faces**, jusqu'à 4 000 000. Au-dessus des 500 000 du réglage Polyvalent, le
  maillage garde davantage du vrai relief (utile pour l'impression, la sculpture ou les vues
  rapprochées), le fichier grossit (environ 115 Mo pour 2 millions de faces, 190 Mo pour 4 millions)
  et l'export est plus long : environ 40 secondes pour 1 million, 2 minutes pour 2 millions et 6 à 8
  minutes pour 4 millions sur une RTX 5090.
- **Soin de la géométrie** : Standard (12 étapes) ou Soigné (25 étapes), qui affine les formes et
  allonge le calcul.
- **Normal map** : garde le relief fin sur un maillage allégé.
- **Redresser et poser au sol** : le modèle est aligné sur les axes, son origine entre les
  pieds.
- **Avancé**, replié par défaut, contient les réglages fins. Sous **Nettoyage** : **Retirer les
  parois cachées**, actif par défaut, retire les triangles qu'aucune caméra ne voit (la peau
  intérieure du modèle, ce que les vêtements recouvrent), environ la moitié du maillage, que la
  surface visible récupère ; **Miettes** retire les morceaux détachés plus petits qu'une part
  de la surface ; **Reboucher les ouvertures** rebouche toutes les ouvertures restantes, pour
  un rig ou une impression (le préréglage **Rig** l'active). **Taille de texture** (1 024,
  2 048 ou 4 096) remplace celle du préréglage. **Lissage** enlève le grain des voxels ; trop
  fort, il efface les petits détails. **Netteté de la texture** accentue les couleurs. **Carte
  métal franche** sert aux sujets stylisés qui brillent comme du chrome. **Pas de géométrie**
  et **Guidage de la géométrie** changent l'échantillonnage de la forme (les valeurs du modèle
  sont 12 et 7,5) : plus de pas affinent les formes et allongent le calcul en proportion. Vider
  **Lissage**, **Pas de géométrie** ou **Guidage de la géométrie** revient à la valeur du modèle.
  **Réinitialiser** les remet tous à zéro, et la fiche d'identité d'un modèle montre ceux avec
  lesquels il a été fait. Sa carte **Informations** donne les faces demandées et obtenues, la
  rotation appliquée pour le redresser, et si l'image a été projetée sur la texture.

Chaque nouveau modèle 3D d'une création est une variante (V1, V2…). **Nouvelle variante 3D** ouvre
**Éditer** sur le formulaire qui en fait une, le focus sur son premier choix, **Finesse de la
géométrie**. **Exporter à nouveau** reconstruit le fichier à partir de la même génération, avec un
autre réglage d'export ou un autre post-traitement. Tant que le worker 3D tourne, les mêmes réglages
donnent le même fichier : deux exports ne diffèrent que par ce que change le réglage modifié ; après
un redémarrage du worker, le fichier et son nombre de triangles peuvent changer. L'étape 3D repeint
le modèle à partir de son image, de tous les côtés : une nouvelle version, de même forme, aux
textures neuves, rangée après le modèle sous le nom **Repeint**. Le dos et les côtés sortent aussi
nets que la face, là où le modèle 3D les devinait. Deux modèles le font, au choix comme **Peintre**.
UltraTex, par défaut, peint les couleurs et, sauf si **Métal et rugosité aussi** est décoché, le
métal et la rugosité ; il interdit l'usage commercial, et ne se télécharge que depuis la fenêtre
**Modèles**, où sa licence s'accepte d'abord. MV-Adapter ne peint que les couleurs, et ce qu'il
produit peut servir à un usage commercial dans les limites d'usage de la licence de SDXL. Chacune
des six vues montre le modèle entier : le côté d'une vue limite donc la netteté de la texture.
**Finesse de la peinture** les peint plus grandes (UltraTex en 1024, 1536 ou 2048 pixels, MV-Adapter
en 768 ou 1024), pour une texture plus nette et plus de VRAM, que chaque choix affiche ; un choix
qui dépasse le budget mémoire change le bouton en **Modèle trop grand pour le budget mémoire**. Le
résultat de l'étape est la peinture seule ; l'étape 2D placée après elle la recouvre de l'image là
où celle-ci fait face au modèle, dans une version à part nommée **Projection 2D**. Une tête
redessinée s'appelle **Tête redessinée**. Les **Faits** de la version repeinte donnent l'accord de
l'image avec le modèle et la part de la texture que couvrent les six vues peintes. Une version sans
génération derrière elle (une repeinture, une projection, une tête redessinée, un personnage
assemblé) a plutôt une carte **Repeindre le modèle**, avec son peintre, son propre moteur de
cuisson, sa **Finesse de la peinture** et **Projeter aussi l'image par-dessus**. La visionneuse
tourne à la souris (glissez pour tourner, faites défiler pour zoomer, clic droit ou Maj et glisser
pour déplacer) et montre le modèle **Texturé**, en **Couleur**, en **Argile** ou en **Fil de fer** ;
elle peut aussi montrer la grille au sol et le squelette.

La fiche d'identité du résultat indique le modèle qui l'a produit, sa licence, le coût mesuré
(durée, pic de mémoire GPU, pic de RAM) et si l'usage commercial est autorisé. Cette dernière
réponse compte chaque modèle et chaque outil de la lignée, détourage et rasteriseur compris, et
nomme celui qui la restreint.

Le bouton de licence au-dessus de la visionneuse donne le verdict de toute la chaîne (le modèle
le plus contraignant parmi ceux qui ont fabriqué le résultat). Cliquez dessus pour savoir ce que
vous pouvez faire ou non du résultat, ce que les licences vous imposent (un seuil de revenu, une
redevance au-delà, une mention, des usages interdits), les moyens de lever la contrainte et, pour
chaque modèle qui l'a fabriqué, ce que sa licence permet, si le modèle lui-même peut être
redistribué, et le jour où son texte a été relu. Un clic ailleurs, ou
Échap, le referme. C'est un rappel, pas un avis juridique : le texte de chaque licence fait foi.

### Étude de la topologie de la tête (expérimental)

Un modèle 3D terminé d'un personnage humain peut recevoir une **Étude de la topologie de la tête**,
depuis sa carte du panneau **Modifier** (onglet modèle 3D), marquée **Expérimental**. L'étude
construit un maillage modifiable de la tête seule, en quads seulement, dont les arêtes suivent des
dessins que le modèle d'image fait sur des rendus de la tête, avec des boucles autour des yeux, des
narines, de la bouche et des oreilles ; elle s'arrête au cou. Trois travaux la font : la tête est
préparée (découpée, rendue sous neuf vues), dessinée par le modèle d'image choisi sur la carte, puis
construite en quads, ajustée au modèle et vérifiée. Le modèle lui-même n'est jamais modifié :
l'étude est un résultat à part, listé sous le modèle dans **Études de la topologie de la tête**, et
une étude qui échoue dit pourquoi, dans une phrase qui nomme l'étape et la vue, tandis que le modèle
reste tel quel.

L'étude montre le maillage en quads avec les arêtes de ses polygones (un quad ne montre jamais de
diagonale) et ses boucles vérifiées en orange, que **Boucles** masque ou montre. Ses faits donnent
le nombre de quads et de sommets, les contrôles du maillage (quads seulement, un seul bord ouvert au
cou, d'un seul tenant, variété, aucune face qui en traverse une autre, aucun quad replié), les
sommets irréguliers, l'écart au modèle au 95e centile en millièmes de sa hauteur et, pour chaque
anneau, l'assurance de l'étude et le nombre de boucles obtenues. Les dessins des contours montrent
la fenêtre de chaque anneau, en orange, en gris pour un anneau désactivé. **Télécharger l'OBJ**
enregistre le maillage.

Un anneau dont le dessin est faux peut être désactivé, et un anneau que l'étude a écarté peut être
activé. **Ajuster** ouvre la fenêtre d'un anneau sur son dessin : faites-la glisser pour la déplacer,
tirez ses poignées pour la redimensionner ou la tourner, ou donnez des valeurs exactes sous
l'anneau ; la bouche peut être lue sur la face détaillée ou sur les contours. **Reconstruire**
construit alors le maillage de nouveau à partir des mêmes dessins, sur le processeur, sans nouveau
dessin, et l'étude liste chaque construction.

Quand une fenêtre sort de la tête, que deux fenêtres se chevauchent ou que le maillage échoue aux
contrôles, la construction est marquée **Refusée** : aucun maillage n'est gardé, l'étude dit pourquoi
et s'ouvre sur les fenêtres à corriger. **Redessiner** fait d'autres dessins de la même tête, puis
une nouvelle construction. La démo simule l'étude avec une tête ronde. L'[ADR
0068](../../decisions/0068-the-quads-of-a-head-follow-drawings-of-the-image-model.md) (en anglais)
consigne le fonctionnement de l'étude et ses limites.

## Faire relire un modèle 3D

**Faire relire ce modèle 3D** travaille sur une planche : chaque export vient avec six vues du
modèle (« Sous six angles », avec ses couleurs puis en argile). Le même modèle de vision note la
**Géométrie**, la **Cohérence sous tous les angles**, les **Textures** et la **Fidélité à
l'image**, et liste des défauts, comme pour une image. Il conseille ; il n'écarte jamais rien.

## Rig et animations

Un rig donne au modèle un squelette et les poids de peau qui l'y attachent, pour qu'il puisse
être mis en pose et animé. Un modèle se rigue depuis l'onglet **Rig et animation**, qui s'ouvre
sur le modèle dès qu'il existe : **Rigger ce modèle**, dans le panneau d'édition de cet onglet, en
demande un. Un modèle sans rig montre aussi **Créer le rig et les animations** dans son onglet
modèle 3D : il ouvre le panneau **Générer** avec seulement les réglages du rig et les animations
habituelles qui peuvent le suivre. Un rig donne de meilleurs
résultats sur un modèle léger et fermé : quand le modèle est plus lourd ou a des ouvertures, par
lesquelles les poids de peau débordent, l'interface vous demande d'exporter d'abord le modèle à
nouveau avec le préréglage **Rig**, qui le limite à 50 000 faces et rebouche ses ouvertures. Un
modèle qui ne peut pas être exporté à nouveau (un personnage assemblé, un modèle importé) reçoit
seulement l'avertissement qu'il est lourd. **Essais** dit combien de rigs sont dessinés ; plus
d'essais prennent plus de temps, et le meilleur est gardé.

Sur un rig, **Animer** prend un **Mouvement** décrit en une phrase (« avance, puis fait un signe
de la main »), une option **Boucle** et un nombre d'essais, et fabrique un clip pour ce
squelette. **Animations usuelles** en fait cinq d'un coup : Au repos, Marche, Course, Saut et
Attaque. Le lecteur a Lecture et Pause et une position dans l'animation. Sous la liste des
animations de l'onglet **Rig et animation**, **Demander des animations sur mesure** ouvre une
liste de mouvements : une phrase par champ, **Ajouter une animation** pour une autre, la croix pour
en retirer une, puis **Animer** demande une animation du rig courant par mouvement.

Le modèle d'animation, UniMate, interdit l'usage commercial. S'il n'est pas sur l'ordinateur,
l'interface affiche « Le modèle d'animation doit d'abord être téléchargé » et le bouton
« Télécharger et animer ». Le télécharger est votre choix ; voyez [Installation](installing.md).

## Animation de textile

Sélectionne un rig puis ouvre **Animation de textile** pour accéder à sa **Bibliothèque de
vêtements**. Clique sur l’icône **Haut du corps**, **Bas du corps**, **Tête** ou **Dos** pour
afficher les pièces de cette zone en mosaïque. Chaque vignette montre le vêtement porté sur le rig.
Une nouvelle capture remplace l’ancienne quand une nouvelle coupe est prête.

Clique sur **Nouveau vêtement** dans la zone souhaitée et décris la pièce, par exemple une
jupe plissée écossaise. Les coupes disponibles dépendent de la zone. Si la description
correspond à une autre zone, le formulaire te propose de l’ouvrir dans la bonne catégorie.
Une robe ou un manteau figure dans **Haut du corps** et peut aussi couvrir le bas du corps.

Dans **Coupe**, choisis une coupe de base ou l’un des 51 patrons classés par famille.
Tu y trouveras des T-shirts ras du cou et col V, une marinière,
une chemise de poète, une robe sirène, un jean bootcut et une jupe de tennis. La description
peut aussi suggérer un patron. Le corsage remonte à la nuque. Les manches cloche s’élargissent
vers le poignet, le pantalon pattes d’éléphant et la robe sirène à partir du genou. Ces coupes
3D s’adaptent au rig et ne comprennent pas de marges de couture. La colonne vertébrale sert
d’axe aux deux manches. L’encolure suit le cou sans entailler les épaules hautes. Utilise
**Couper à nouveau** pour appliquer ces corrections aux vêtements existants.

Tu peux modifier la coupe en conservant la matière
et les panneaux personnalisés. Le maillage est plus espacé sur le tissu qui tombe et plus fin
aux épaules et sur les plis. Utilise **Couper à nouveau** pour alléger un vêtement existant.

La coupe apparaît sur le rig au repos pendant que tu ajustes la **Longueur**, l’**Ampleur**,
les **Plis**, les manches ou l’**Aisance**. L’aperçu montre la silhouette du vêtement et de ses
panneaux personnalisés. Les coutures, la rigidité et le poids prennent effet lors de la coupe
ou de la simulation. Valide le formulaire pour générer l’apparence avec FLUX 3 Klein et
TRELLIS.2, puis couper et colorer le vêtement à la taille du rig. Le crayon rouvre les
réglages et **Couper à nouveau** réutilise l’apparence du vêtement existant.

Après la coupe, le worker essaye le vêtement sous son propre poids. Selon la coupe, le tissu
repose sur les épaules, la ceinture, l’encolure ou le sommet de la tête. Les attaches tiennent
les panneaux personnalisés. Un ensemble de panneaux sans attache est suspendu par son bord supérieur.
Les pièces rigides gardent leur forme. L’aperçu final montre ce drapé, qui sert aussi de départ
à la simulation du clip.

Clique sur une vignette pour enfiler ou retirer la pièce. Tu peux en essayer plusieurs à la
fois, y compris le brouillon en cours de création. Le personnage reste en pose de repos et
tu peux tourner autour de lui. La vue **Fil de fer** affiche le maillage du personnage et des
vêtements qu’il porte. **Enregistrer la tenue** conserve une sélection nommée pour ce rig dans
ce navigateur.

Dans **Matière**, choisis le coton, la soie, le denim ou la laine pour régler ensemble la
rugosité, le lustre, la raideur et le poids. **Réglages fins** permet de modifier ces quatre
valeurs sans changer la coupe. Ces préréglages sont des points de départ.

Avec le worker d’animation NVIDIA, **Méthode de simulation** propose **Blender · CPU** (par
défaut) et **NeDO · GPU NVIDIA**. Le choix s’applique à l’essai sous la brise et aux clips
sélectionnés. Le premier calcul NeDO peut prendre plus de temps pendant la compilation des
noyaux GPU. L’historique indique la méthode utilisée pour chaque résultat. Tu peux changer
de méthode sans redécouper les vêtements.

**Essai sous la brise** simule jusqu’à 12 pièces portées sur le personnage immobile, même sans
clip. Ouvre l’**Historique** pour revoir un essai, puis **Revenir à l’essayage** pour reprendre
les ajustements.

Dans **Appliquer aux animations**, la sélection suit la tenue portée jusqu’à ce que tu coches
ou décoches un vêtement. **Utiliser la tenue actuelle** rétablit ce lien. Choisis les clips
et règle la **Stabilisation** entre 4 et 60 images. Le tissu rejoint la première pose pendant
cette durée, puis s’y stabilise pendant la même durée. **Simuler le tissu** lance une
simulation par clip sélectionné. Ouvre un résultat pour le lire ou le télécharger.

Les pièces ajustées comme les chemises et les pantalons peuvent plisser et bouger entre
leurs attaches. Le worker limite progressivement les grands écarts par rapport au corps en
mouvement. Pour actualiser un clip, relance la simulation avec le vêtement enregistré.
Tu peux conserver la découpe existante.

Si le tissu remonte pendant l’essayage, le worker déplie la zone à partir du patron initial
avant de superposer les couches. Cela fonctionne aussi avec les anciens vêtements qui
contiennent ce patron.

Avant la simulation, chaque vêtement au-dessus de la couche 0 s’ajuste aux vêtements des couches
inférieures. Le calcul utilise les normales de leurs surfaces pour laisser de la place aux plis.
Les vêtements d’une même couche ne modifient pas la pose initiale les uns des autres.
Blender utilise les vêtements intérieurs comme surfaces de collision pour les couches supérieures. NeDO
calcule les contacts entre toutes les pièces simultanément. Voir l’[ADR 0066](../../decisions/0066-clothes-are-cut-to-the-collider-of-a-rig-and-simulated-by-blender.md).

### Panneaux personnalisés

Dans **Panneaux personnalisés**, dessine les sommets de chaque panneau dans l’ordre du contour.
Le milieu horizontal correspond au devant du personnage. Ajuste les coordonnées, coche les
attaches ou fixe tout le panneau. Une couture relie deux bords identifiés par le numéro du
panneau et celui de son premier sommet. Exporte le patron JSON pour le réutiliser sur un autre
rig compatible.

## Téléchargements

| Bouton | Ce que vous obtenez |
| --- | --- |
| **Télécharger le GLB** | Le modèle 3D (ou le modèle rigué et animé) en GLB |
| **Télécharger le FBX** | La même chose en FBX |
| **OBJ (zip)** et **STL** | Le modèle 3D en OBJ dans un zip, ou en STL |
| **Toutes les animations dans un GLB** | Toutes les animations d'un personnage dans un seul fichier |
| **Télécharger l'image** | L'image |

L'OBJ, le STL et le GLB regroupé sont construits dans l'interface à partir des fichiers que les
workers ont écrits.

## Séparer un personnage en pièces et les assembler

**Séparer en pièces** redessine le corps, la tête et les cheveux d'après l'image et les modèle
séparément ; le visage et les mains ont toute la finesse. Choisissez un jeu de **Pièces** :

- **Corps et tête** : deux pièces, la tête garde ses cheveux et ce qu'elle porte. Le plus sûr.
- **Mannequin en 3 pièces** : corps, tête chauve et cheveux à part. Pour une tête nue et sans
  barbe : chapeau, casque ou barbe seraient perdus.
- **Sept pièces** : tête, cheveux, torse, jambes, bras, main, pied. Plus de détail, plus de
  placement : la tête, les cheveux, le torse et les jambes sont empilés selon les proportions
  usuelles, et les bras, les mains et les pieds sont posés à côté du personnage pour que vous
  les placiez dans l'éditeur.

Vous pouvez **Ajouter une pièce…** (un vêtement ou un accessoire, que vous nommez dans
**Désignation**, par exemple « la cape rouge à capuche »), **Retirer cette pièce**, ou **Refaire**
une pièce. **Faire aussi les modèles 3D** fait aussi un modèle 3D léger du personnage entier,
d'après lequel les pièces sont placées. **Séparer** lance le travail.

**Assembler** place les pièces, puis ouvre l'éditeur. Vous pouvez regarder ailleurs pendant le
placement : l'éditeur s'ouvre quand vous revenez au personnage, et **Reprendre l’assemblage** le
rouvre plus tard. Choisissez une pièce, puis déplacez les poignées ou saisissez sa **Position**, sa
**Rotation** et sa **Taille** (les outils sont **Déplacer**, **Tourner** et **Taille**, avec
**Miroir**, **Poser au sol**, **Remettre à zéro**, **Tout voir**, et les vues **Profil** et
**Dessus**). Il faut au moins deux pièces en 3D. **Fusionner en un modèle** les fusionne en un seul
modèle, avec une seule texture. Le résultat porte la mention **Assemblé**.

## La bibliothèque

La **Bibliothèque** garde chaque création : une image avec les modèles, rigs et animations qui en
sont tirés.

- **Rechercher** : un mot du prompt ou du nom du fichier.
- Deux filtres : **Images** (Toute origine, Générées, Apportées par vous) et **Modèles 3D** (Avec ou
  sans, Avec un modèle 3D, Sans modèle 3D).
- **Ordre** : Dernière activité d'abord, Plus récentes d'abord, Plus anciennes d'abord, Meilleure
  note d'abord.
- **Afficher en grille** ou **Afficher en liste**, et **Agrandir la bibliothèque** ou **Réduire la
  bibliothèque**.
- **Faire relire les images sans note** relit les images affichées qui n'en ont pas encore
  (douze au plus).
- **Supprimer la création** supprime un résultat et ses fichiers ; la question liste les
  résultats qui en sont tirés et qui partent avec. Elle est refusée tant qu'un travail qui en
  est tiré, ou qui lit ses fichiers (une retouche de l'image, une pièce en cours d'assemblage,
  une relecture prévue dans une chaîne), attend ou tourne : annulez ce travail ou laissez-le
  finir d'abord.

**Comparer** montre deux modèles d'une création côte à côte, caméras liées (**Modèle de gauche**
et **Modèle de droite**) ; **Quitter** revient en arrière.

### Importer une bibliothèque du prototype

Si vous définissez `GLAISE_PROTOTYPE_LIBRARY` (voyez [Installation](installing.md)), l'interface
montre **Importer une bibliothèque du prototype** avec le nombre d'éléments et combien sont déjà
ici. **Importer** copie des éléments, **Arrêter** et **Reprendre** mettent en pause, et
**Éléments ignorés** liste ce qui n'a pas pu être lu. Les éléments arrivent comme des travaux
terminés, marqués « Importé du prototype ». Les fichiers du prototype ne sont que lus. Un modèle
3D importé ne peut pas être exporté à nouveau.

## La mémoire

En haut, les jauges montrent la **VRAM** et la **RAM**. Le panneau **Mémoire** (depuis les jauges)
montre pour chacune ce que Glaise occupe, ce que les autres programmes occupent et ce qui est laissé
au système. **Limite pour Glaise** est le budget : un curseur et une valeur exacte, en Go, avec son
origine à côté (**Détecté**, **Configuré**, **Choisi**). Une valeur tapée dans le champ exact est
enregistrée avec Entrée ou en quittant le champ ; traverser le champ sans rien taper ne change rien.
**Automatique** revient au budget détecté et relit la machine ; pendant qu'une tâche tourne, la
lecture attend qu'elle soit finie et le budget précédent reste en vigueur d'ici là. Le panneau liste
aussi ce qui occupe la mémoire, avec
**Garer en RAM** (le modèle d'un worker au repos attend en RAM) et **Décharger** pour chacun.

La fenêtre **Modèles** liste chaque modèle avec sa licence, sa taille sur le disque, ses fichiers
(Absent, Partiel, Complet, Téléchargement en cours) et s'il tient (« Tient en mémoire
complète », « Tient en mode réduit »). Un modèle qui dépasse le budget est marqué « Modèle trop
grand pour le budget mémoire ». Elle propose **Télécharger** et **Supprimer les fichiers**. Une
version allégée lit souvent des fichiers de son modèle complet : un transformer quantifié de
FLUX 3 Klein garde son encodeur et son prompt upsampler. Ces fichiers comptent dans sa taille sur
le disque, et seul ce qui manque est affiché comme restant à télécharger : une version dont le
modèle complet est installé ne demande que son propre fichier. **Supprimer les fichiers** agit fichier
par fichier : un fichier reste tant qu'un autre modèle installé le lit. L'encodeur du modèle
complet reste donc tant qu'une version allégée s'en sert, et une version qui ne lit que des
fichiers de son modèle complet peut les supprimer une fois ceux du modèle complet supprimés. Une
version qui lit exactement les fichiers d'une autre, comme FLUX.2 klein 4B NF4, qui quantifie les
poids de FLUX.2 klein 4B au chargement, les partage tous : supprimer les fichiers de l'une les
retire aussi à l'autre.
Ce qui tient sur quelle carte est sur la [page matériel](../../guide/hardware.md).

En haut de la fenêtre Modèles, **Workflows** regroupe les modèles d'une chaîne entière : la chaîne
par défaut, une chaîne calée sur l'image avec Pixal3D, une chaîne ouverte de modèles qui autorisent
l'usage commercial, une pour une carte de 8 Go (FLUX 3 Klein et TRELLIS.2 en INT8, pour 8 Go de VRAM
et 32 Go de RAM : le prompt n'est pas réécrit et les modèles 3D sont faits en 512 ou 1024), et
d'autres.
Chaque carte dit ce qui est installé et ce qui reste à télécharger, et **Utiliser ce workflow**
règle d'un coup le modèle de chaque étape. Une étape peut encore recevoir un autre modèle là où elle
est demandée : la liste **Modèle** se trouve à côté du bouton d'une image, d'un modèle 3D, d'une
relecture, d'un rig ou d'une animation. La section **Compte Hugging Face** reçoit le jeton que
certains modèles demandent ([installation](installing.md#le-jeton-hugging-face)).

Quand Glaise3D fait tourner ses workers sans Docker, la fenêtre Modèles liste aussi leurs
**Moteurs** : ce sur quoi chaque worker tourne (Python, PyTorch, les bibliothèques CUDA),
installé une fois depuis internet, plusieurs gigaoctets chacun. **Installer** en récupère un et
démarre son worker ; **Mettre à jour** apparaît quand une nouvelle version de Glaise3D a changé ce
que contient un moteur ; **Supprimer** arrête le worker et rend l'espace disque, en gardant ses
modèles. Une étape dont le moteur manque le dit sous son bouton et propose de l'installer là. Les
moteurs qui utilisent la carte graphique demandent le pilote NVIDIA 570 ou plus récent ; avec un
pilote plus ancien, la fenêtre le dit et ne les propose pas.

Le bouton **Palette de couleurs** ouvre les apparences : trois habillages (Atelier, Planche,
Galet) pour les formes et les titres, vingt palettes pour les couleurs, et **Personnalisée**, une
palette à vous faite de cinq couleurs, qui se partage sous forme de texte.

## Une seule demande pour tout

Dans la fenêtre Générer, la section **Ensuite** enchaîne les étapes suivantes derrière l'image :
un modèle 3D, son squelette, et les **Animations usuelles** juste après (avec **Essais du rig** et
**Essais par animation**). L'interrupteur **Animations sur mesure** ajoute vos propres mouvements
à l'enchaînement, un champ par mouvement, avec ou sans les animations usuelles ; la carte Rig
propose le même interrupteur. Comme le rig utilise le réglage Jeu, l'enchaînement le signale. Le
plan de contrôle exécute l'enchaînement, même si vous fermez la page.
