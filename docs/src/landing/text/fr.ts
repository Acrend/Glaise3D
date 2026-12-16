import type { LandingText } from './en';

export const fr = {
  meta: {
    title: 'Glaise3D : de la phrase au personnage 3D animé, sur votre carte graphique',
    description:
      'Un studio IA local qui transforme un texte ou une image en modèle 3D texturé, articulé et animé sur votre carte graphique NVIDIA.',
  },
  nav: {
    home: 'Glaise3D, accueil',
    sections: 'Sections',
    pipeline: 'Étapes',
    features: 'Fonctions',
    budget: 'Votre GPU',
    licences: 'Licences',
    install: 'Installation',
    docs: 'Docs',
    github: 'Code source sur GitHub',
    language: 'English',
  },
  getGlaise: 'Obtenir Glaise',
  hero: {
    openSource: 'Open source',
    local: 'sur votre ordinateur',
    title: 'Sculptez vos idées.',
    accent: 'Sur votre GPU.',
    lead: 'Glaise transforme une phrase ou une image en modèle 3D texturé, puis l’affine, lui donne un squelette et l’anime. Un studio local et privé, de l’idée au personnage en mouvement.',
    seePipeline: 'Voir les étapes',
    privacy: 'Sans compte Glaise, sans cloud',
    gpu: '8 Go émulés sur RTX 5090 pour l’image et la 3D',
    platform: 'Docker · Linux · NVIDIA RTX',
    alt: 'Le studio Glaise avec un personnage texturé dans la vue 3D, entre les réglages d’export, sa carte d’identité et la bibliothèque',
    rig: { title: 'Squelette prêt', detail: 'environ 45 s sur une RTX 5090' },
    picture: { title: 'Image : usage commercial autorisé', detail: 'FLUX.2 klein 4B, Apache-2.0' },
    vram: { title: '3D en 1024', detail: 'pic de 5,1 Go de VRAM sur une carte émulée de 8 Go' },
  },
  facts: {
    privacy: { value: '0', unit: '', detail: 'texte ou création envoyé hors de votre ordinateur' },
    reference: { value: '32', unit: 'Go', detail: 'sur la RTX 5090 de référence' },
    pipeline: { value: '7', unit: 'étapes', detail: 'dont 4 enchaînées en une demande' },
    workers: { value: '6', unit: 'workers', detail: 'pour la chaîne complète' },
  },
  pipeline: {
    eyebrow: 'Toute la chaîne',
    title: 'D’une phrase',
    transition: 'à un',
    accent: 'personnage animé',
    lead: 'Des modèles aux poids ouverts tournent sur votre carte, chacun sous sa propre licence. Lancez une seule étape ou demandez l’image, le modèle 3D, le squelette et les clips d’un coup.',
    stages: {
      describe: {
        title: 'Décrire',
        detail:
          'Écrivez une phrase ou déposez une image. Glaise dessine une référence, montre un personnage de face et de dos ou retouche votre image.',
        caption: 'image · 1024 × 1024 · 3 s sur une RTX 5090',
        alt: 'Un chevalier roux généré, dans l’espace de travail Image',
      },
      sculpt: {
        title: 'Modeler',
        detail:
          'L’image devient un modèle 3D aux textures PBR qui restituent les couleurs, l’aspect métallique, la rugosité et les petits reliefs.',
        caption: '3D · grille 1024 · textures PBR',
        alt: 'Le chevalier en modèle 3D texturé dans la vue 3D',
      },
      refine: {
        title: 'Affiner',
        tag: 'maillage · texture',
        detail:
          'Faites de nouvelles versions sans repartir de zéro. Changez de préréglage d’export, choisissez de 2 000 à 4 millions de faces et des textures de 1K à 4K. Affinez le tout dans les réglages avancés.',
        caption: 'nouvelle version · préréglage Jeu · 60 000 faces, 2K',
        alt: 'Une deuxième version du chevalier, réexportée avec le réglage polyvalent',
      },
      review: {
        title: 'Évaluer',
        detail:
          'Un modèle de vision local note les images et les modèles 3D à votre demande. Il examine les modèles 3D sous six angles et signale les défauts.',
        caption: 'évaluation · six angles · note sur 100',
        alt: 'L’évaluation du modèle du chevalier : une note sur 100, cinq critères et les six vues',
      },
      assemble: {
        title: 'Assembler',
        tag: 'pièces et atlas',
        detail:
          'Créez les pièces d’un personnage séparément, placez-les dans l’éditeur et réunissez-les en un seul modèle avec une texture commune.',
        caption: 'assemblage · 3 pièces → 1 GLB · 1 atlas',
        alt: 'L’image du chevalier avec les pièces qui en sont tirées : cheveux, tête et corps',
      },
      rig: {
        title: 'Articuler',
        detail:
          'Avec le préréglage Jeu, obtenez un squelette et des poids de skinning en moins d’une minute sur une RTX 5090. Exportez en GLB ou FBX pour votre moteur ou pour Blender.',
        caption: 'rig · squelette et poids de skinning',
        alt: 'Le chevalier riggé, avec son squelette de 52 os visible dans la vue 3D',
      },
      animate: {
        title: 'Animer',
        detail:
          'Décrivez le mouvement, « avance puis salue », et lisez le clip dans la vue 3D. Comptez environ une demi-minute par clip sur une RTX 5090.',
        caption: 'animation · « avance puis salue »',
        alt: 'Le chevalier qui marche, avec la liste des clips et les commandes de lecture',
      },
    },
  },
  features: {
    eyebrow: 'Pensé pour la création',
    title: 'Un studio',
    accent: 'bien à vous',
    lead: 'Une vue 3D au centre, un onglet par étape et une bibliothèque qui garde vos créations.',
    viewer: {
      title: 'Voyez le modèle sous tous ses angles',
      detail: 'Texturé, Couleur, Argile ou Filaire : examinez le modèle avant de l’exporter.',
      modes: {
        textured: { title: 'Texturé', alt: 'Le chevalier en mode Texturé' },
        clay: { title: 'Argile', alt: 'Le chevalier en mode Argile' },
        colour: { title: 'Couleur', alt: 'Le chevalier en mode Couleur, sans effets de lumière' },
      },
    },
    input: {
      title: 'Un texte ou une image',
      detail: 'Partez de quelques mots, d’un croquis ou d’une photo en PNG, JPEG ou WebP.',
      prompts: [
        'une jeune chevalière rousse en armure de plates',
        'une théière en céramique, émaillée bleu nuit',
        'un petit golem de mousse au visage amical, pour un jeu',
        'une caisse futuriste à la peinture jaune écaillée',
      ],
    },
    exports: {
      title: 'Exportez pour vos outils',
      detail:
        'Choisissez un préréglage polyvalent, pour le jeu ou pour le rig, ou fixez votre nombre de faces de 2 000 à 4 millions.',
      allRound: 'Polyvalent · 500 000 · PBR 4K',
      game: 'Jeu · 60 000 · 2K',
    },
    quality: {
      title: 'Contrôle qualité, en local',
      detail:
        'Un modèle de vision examine vos résultats à la demande et signale les défauts. Générez jusqu’à quatre images à partir du même texte et gardez la meilleure.',
    },
    advanced: {
      title: 'Des réglages fins, à votre rythme',
      detail:
        'Choisissez un préréglage pour aller vite. Les réglages avancés donnent accès à la taille des textures, au lissage, à la netteté, aux étapes et au guidage de la géométrie.',
    },
    library: {
      title: 'Une bibliothèque qui garde tout',
      detail:
        'Retrouvez vos images, modèles, versions et clips avec leurs réglages. Recherchez, filtrez et reprenez les réglages d’une image en un clic.',
      alt: 'La bibliothèque des créations, avec sa grille de vignettes et ses filtres',
    },
    characters: {
      title: 'Des personnages qui bougent',
      detail:
        'Donnez un squelette à une créature, puis décrivez son mouvement. Le clip se lit dans la vue 3D et s’exporte avec le modèle.',
      alt: 'Le chevalier qui joue un clip dans la vue 3D',
    },
  },
  budget: {
    eyebrow: 'Petites cartes bienvenues',
    title: 'Taillé pour',
    accent: 'votre carte graphique',
    lead: 'Glaise détecte votre carte, calcule ce qui tient en mémoire et fait tourner les modèles à tour de rôle. Une petite carte peut ainsi exécuter la plupart des étapes, un modèle à la fois.',
    evidence:
      'Mesures sur une seule RTX 5090. Les petites cartes ont été émulées avec un budget de VRAM dans PyTorch, pour l’image et la 3D seulement. Aucune carte réelle de 8, 12 ou 16 Go n’a encore été testée. La 3D demande environ 37 Go de RAM.',
    detection: {
      title: 'Mémoire détectée',
      detail:
        'Glaise calcule le budget à partir de votre machine. Vous pouvez aussi fixer votre propre limite.',
    },
    lighter: {
      title: 'Des modèles d’image plus légers',
      detail:
        'Choisissez une version allégée du modèle d’image pour une petite carte. Le choix du modèle vous revient pour chaque rôle.',
    },
    turns: {
      title: 'Chacun son tour',
      detail:
        'Glaise met les modèles en veille, les décharge et les recharge pour faire de la place à chaque étape.',
    },
    heading: 'Émulation sur la machine de référence',
    label: 'Mémoire vidéo en gigaoctets',
    unit: 'Go',
    card: 'Carte de {vram} Go',
    reference: 'la machine de référence',
    needs: 'dès',
    jobs: {
      picture: 'Image, 1024 × 1024',
      model: 'Modèle 3D, jusqu’à 1024',
      detailedModel: 'Modèle 3D en 1536',
      rig: 'Rig : squelette et poids de skinning',
      animation: 'Animation à partir d’une phrase',
      judge: 'Évaluation locale',
      chain: 'Toute la chaîne, un modèle à la fois',
    },
    notes: {
      imageLayers: '{value} s, couches à tour de rôle',
      image: '{value} s',
      peak: 'pic de {value} Go',
      uncapped: 'environ {value} Go, mesure sans plafond',
      judge: 'modèle de vision {value}B',
      chain: 'avec {value} Go de RAM',
    },
  },
  comfort: {
    eyebrow: 'Au quotidien',
    title: 'Les petits détails',
    accent: 'qui comptent',
    downloads: {
      title: 'Les modèles à la demande',
      detail:
        'Glaise télécharge les modèles au besoin. La fenêtre Modèles indique leur taille et permet de gérer leurs fichiers.',
    },
    chain: {
      title: 'Une demande, quatre étapes',
      detail:
        'Demandez une image, son modèle 3D, son squelette et les cinq clips habituels d’un seul coup.',
    },
    gauges: {
      title: 'VRAM et RAM en direct',
      detail:
        'Depuis la barre du haut, voyez la mémoire occupée par chaque modèle, mettez-en un en veille ou libérez de la place.',
    },
    remote: {
      title: 'Le studio sur votre réseau local',
      detail:
        'Ouvrez le studio depuis un autre appareil du réseau local avec un jeton d’accès. En dehors d’un réseau de confiance, ajoutez un VPN ou TLS.',
    },
    versions: {
      title: 'Vos versions côte à côte',
      detail:
        'Créez une nouvelle version à côté de l’originale. Comparez-les et gardez celle que vous préférez.',
    },
    colours: {
      title: 'Vos couleurs',
      detail:
        'Choisissez une palette ou créez la vôtre. Tout le studio, jusqu’à son logo, prend vos couleurs.',
    },
    language: {
      title: 'Dans votre langue',
      detail:
        'En français et en anglais aujourd’hui. Pour ajouter une langue, un fichier et une ligne suffisent.',
    },
    upgrades: {
      title: 'Gardez votre bibliothèque',
      detail:
        'Récupérez les nouvelles images Docker et relancez le studio. Vos créations restent en place, et Glaise copie la base de données de la bibliothèque avant de la migrer.',
    },
  },
  licences: {
    eyebrow: 'Des licences claires',
    title: 'Sachez ce que vous',
    accent: 'pouvez publier',
    lead: 'Chaque modèle a sa propre licence. Glaise garde la trace des modèles qui ont servi à votre création et vous indique ce que vous pouvez en faire.',
    card: 'Fiche d’identité',
    creation: 'chevalier · version 1',
    image: 'Image',
    model: 'Modèle 3D',
    rig: 'Rig',
    animation: 'Animation',
    dino: 'MIT + licence DINOv3',
    conditions: 'sous conditions',
    nonCommercial: 'non commercial',
    verdict: 'Modèle 3D : usage commercial sous conditions (DINOv3)',
    clip: 'Le clip d’animation ne peut pas servir à un usage commercial.',
    identity: {
      title: 'Une fiche d’identité par résultat.',
      detail:
        'Elle indique son modèle, sa licence et ce que permet la licence la plus restrictive de la chaîne.',
    },
    consent: {
      title: 'Des restrictions annoncées.',
      detail: 'Un modèle réservé à un usage non commercial se télécharge avec votre accord.',
    },
    project: { title: 'Glaise est sous licence Apache-2.0.', detail: '' },
  },
  install: {
    eyebrow: 'Premiers pas',
    title: 'Démarrez',
    accent: 'avec Docker',
    lead: 'Essayez la démo ou lancez les vrais workers avec une carte NVIDIA. Ouvrez ensuite le studio dans votre navigateur.',
    release:
      'Ces commandes utilisent les images publiées. Vous pouvez aussi les construire depuis les sources.',
    source: 'Construire à partir des sources',
    token:
      'Le modèle 3D par défaut demande un jeton de lecture Hugging Face gratuit et l’autorisation d’accéder à DINOv3.',
    gpu: 'NVIDIA RTX séries 30, 40 et 50 (testé sur RTX 5090)',
    ram: '64 Go de RAM pour être à l’aise',
    storage: 'Environ 44 Go de modèles pour la chaîne par défaut',
    platform: 'Linux · WSL 2 non testé · macOS hors périmètre',
    desktop: 'Sans Docker sous Linux : chaque version porte aussi une archive et une AppImage de bureau.',
    demo: 'Démo',
    real: 'Vrais workers',
    demoComment: 'la démo : la vraie interface, des résultats simulés, sans carte graphique',
    realComment: 'carte NVIDIA, Linux, NVIDIA Container Toolkit',
    open: 'ouvrez',
    terminal: 'terminal',
    copy: 'Copier',
    copied: 'Copié',
    copyFailed: 'Sélectionnez le texte',
  },
  final: {
    title: 'Vos idées,',
    accent: 'dans l’argile',
    lead: 'Glaise est libre et gratuit, chez vous. Ajoutez-lui une étoile, essayez-le et créez.',
    github: 'Ajouter une étoile sur GitHub',
    docs: 'Lire la documentation',
  },
  footer: {
    label: 'Autres liens',
    docs: 'Documentation',
    roadmap: 'Feuille de route',
    hardware: 'Matériel',
    licence: 'Apache-2.0 · chaque modèle sous sa propre licence',
  },
} satisfies LandingText;
