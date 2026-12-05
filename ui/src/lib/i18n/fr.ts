import type { Messages } from './en';

// French catalogue. Typed against the English one: a missing or extra key does not compile.
export const fr: Messages = {
  appTitle: 'Atelier Glaise3D',

  // Header
  brandName: 'Glaise3D',
  demoBadge: 'Démo',
  demoExplanation:
    'Mode démo : les résultats sont simulés. Aucun modèle d’IA ne tourne, l’image et le modèle 3D sont des exemples.',
  workersLabel: 'Workers',
  workerUnreachable: 'injoignable',
  workerIdle: 'au repos',
  workerWorking: 'au travail',
  placementGpu: 'modèle sur le GPU',
  placementRam: 'modèle en RAM',
  placementNone: 'modèle non chargé',
  languageLabel: 'Langue',
  versionLabel: 'Version {version}',
  connectionLost: 'Connexion au serveur perdue. Nouvelle tentative…',

  // Create panel
  createTitle: 'Créer',
  promptLabel: 'Prompt',
  promptPlaceholder: 'Une théière en céramique émaillée bleu nuit, lumière de studio',
  sizeLegend: 'Format',
  sizeSquare: 'Carré, 1024 × 1024',
  sizePortrait: 'Portrait, 832 × 1216',
  sizeLandscape: 'Paysage, 1216 × 832',
  seedLabel: 'Graine (facultatif)',
  seedHint: 'Laisser vide pour une graine aléatoire, ou saisir un nombre entier de 0 à 4294967295.',
  seedInvalid: 'La graine doit être un nombre entier de 0 à 4294967295.',
  generateImage: 'Générer l’image',
  promptRequired: 'Saisissez un prompt pour générer une image.',
  noWorkerForTask:
    'Aucun worker ne propose cette tâche pour le moment. Vérifiez que les workers sont démarrés.',

  // Stage
  stageTitle: 'Résultat',
  stageEmptyTitle: 'Rien de sélectionné',
  stageEmpty:
    'Saisissez un prompt pour générer une image, ou choisissez un travail dans l’historique.',
  stateQueued: 'En attente',
  stateRunning: 'En cours',
  stateSucceeded: 'Terminé',
  stateFailed: 'Échec',
  stateCancelled: 'Annulé',
  stateInterrupted: 'Interrompu',
  queuedExplanation: 'Ce travail attend son tour : un seul travail GPU s’exécute à la fois.',
  progressLabel: 'Progression',
  stepCounter: 'Étape {step} sur {total}',
  cancel: 'Annuler',
  cancelling: 'Annulation…',
  imageAlt: 'Image générée pour : {prompt}',
  imageAltPlain: 'Image générée',
  makeModel: 'Créer le modèle 3D',
  resolutionLabel: 'Résolution',
  presetLabel: 'Export',
  presetAllRound: 'Polyvalent : 500k triangles, textures 4K',
  presetGame: 'Jeu : 60k triangles, textures 2K',
  noWorkerForModel: 'Aucun worker ne propose la génération de modèle 3D pour le moment.',
  modelReady: 'Modèle 3D prêt',
  fileSize: 'Taille du fichier',
  downloadModel: 'Télécharger le GLB',
  viewerTitle: 'Visionneuse du modèle',
  viewerLabel: 'Vue 3D du modèle. Glissez pour tourner, faites défiler pour zoomer.',
  viewerLoading: 'Chargement du modèle…',
  viewerNoWebgl:
    'Ce navigateur ne peut pas afficher la 3D. Vous pouvez tout de même télécharger le modèle.',
  viewerLoadFailed: 'Le modèle n’a pas pu être affiché. Vous pouvez tout de même le télécharger.',
  viewerHelp:
    'Glissez pour tourner, faites défiler pour zoomer, clic droit ou Maj et glisser pour déplacer.',
  viewModeGroup: 'Mode d’affichage',
  viewModeTextured: 'Texturé',
  viewModeColour: 'Couleur',
  viewModeClay: 'Argile',
  viewModeWireframe: 'Fil de fer',
  viewResetView: 'Recentrer la vue',
  factsTitle: 'Informations',
  failedText: 'Ce travail a échoué.',
  cancelledText: 'Ce travail a été annulé.',
  interruptedText: 'Le serveur s’est arrêté pendant l’exécution de ce travail.',
  noErrorDetails: 'Le serveur n’a donné aucun détail.',

  // Facts recorded with a result (`result.metadata`); other keys are shown as received
  metaSeed: 'Graine',
  metaResolution: 'Résolution',
  metaWidth: 'Largeur',
  metaHeight: 'Hauteur',
  metaFaces: 'Faces',
  metaVertices: 'Sommets',
  metaSourceImage: 'Image source',
  metaPreset: 'Export',
  metaTextureSize: 'Taille des textures',

  // Identity card
  detailsTitle: 'Fiche d’identité',
  detailsModel: 'Modèle',
  detailsLicence: 'Licence',
  detailsMeasure: 'Coût mesuré',
  measureDuration: 'Durée',
  measureVram: 'Pic de mémoire GPU',
  measureRam: 'Pic de RAM',
  commercialAllowed: 'Usage commercial : autorisé',
  commercialConditional: 'Usage commercial : sous conditions',
  commercialForbidden: 'Usage commercial : interdit',
  licenceLink: 'Lire la licence',
  modelUnknown: 'Le modèle utilisé pour ce travail n’est pas connu.',
  unitMebibyte: 'Mio',
  unitGibibyte: 'Gio',

  // History
  historyTitle: 'Historique',
  historyEmpty: 'Aucun travail pour le moment.',
  historyFromImage: 'À partir de l’image « {prompt} »',
  historyFromImagePlain: 'À partir d’une image',
  historyNoPrompt: 'Sans prompt',

  // Tasks
  taskImageGenerate: 'Image',
  taskShapeGenerate: 'Modèle 3D',

  // Errors shown to the user when a request fails
  errorLoad: 'Impossible de charger les données du serveur.',
  errorCreate: 'Impossible de créer le travail.',
  errorCancel: 'Impossible d’annuler le travail.'
};
