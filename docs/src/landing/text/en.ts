export const en = {
  meta: {
    title: 'Glaise3D: from a sentence to an animated 3D character, on your own GPU',
    description:
      'A local-first AI studio that turns text or an image into a textured, rigged and animated 3D model on your NVIDIA GPU.',
  },
  nav: {
    home: 'Glaise3D, home',
    sections: 'Sections',
    pipeline: 'Pipeline',
    features: 'Features',
    budget: 'Your GPU',
    licences: 'Licences',
    install: 'Install',
    docs: 'Docs',
    github: 'Source on GitHub',
    language: 'Français',
  },
  getGlaise: 'Get Glaise',
  hero: {
    openSource: 'Open source',
    local: 'runs on your machine',
    title: 'Shape anything.',
    accent: 'On your own GPU.',
    lead: 'Glaise turns a sentence or a picture into a textured 3D model, then refines it, rigs it and animates it. A whole studio, local and private, from prompt to moving character.',
    seePipeline: 'See how it works',
    privacy: 'No Glaise account, no cloud',
    gpu: '8 GB emulated for pictures and 3D on an RTX 5090',
    platform: 'Docker · Linux · NVIDIA RTX',
    alt: 'The Glaise studio with a textured character in the 3D viewer, between the export settings, its identity card and the library',
    rig: { title: 'Rig ready', detail: 'about 45 s on an RTX 5090' },
    picture: { title: 'Picture: commercial use allowed', detail: 'FLUX.2 klein 4B, Apache-2.0' },
    vram: { title: '3D at 1024', detail: '5.1 GB VRAM peak with an emulated 8 GB card' },
  },
  facts: {
    privacy: { value: '0', unit: '', detail: 'prompts or creations leave your machine' },
    reference: { value: '32', unit: 'GB', detail: 'on the RTX 5090 reference card' },
    pipeline: { value: '7', unit: 'stages', detail: '4 chained from one request' },
    workers: { value: '6', unit: 'workers', detail: 'for the real pipeline' },
  },
  pipeline: {
    eyebrow: 'The whole chain',
    title: 'From a sentence',
    transition: 'to a',
    accent: 'moving character',
    lead: 'Open-weight models run on your own card, each under its own licence. Use one stage at a time, or ask for the picture, the model, the rig and the clips at once.',
    stages: {
      describe: {
        title: 'Describe',
        detail:
          'Write a sentence or drop a picture. Glaise draws a clean reference, shows a character from the front and back, or edits an image you bring.',
        caption: 'image · 1024 × 1024 · 3 s on an RTX 5090',
        alt: 'A generated red-haired knight in the image workspace',
      },
      sculpt: {
        title: 'Sculpt',
        detail:
          'Turn the picture into a 3D model with physically based textures for colour, metalness, roughness and fine relief.',
        caption: '3D · 1024 grid · PBR textures',
        alt: 'The knight as a textured 3D model in the viewer',
      },
      refine: {
        title: 'Refine',
        tag: 'mesh · texture',
        detail:
          'Make new versions without starting over. Choose another export preset, set the face count from 2,000 to 4 million, pick 1K to 4K textures and tune the settings under Advanced.',
        caption: 'new version · game preset · 60k faces, 2K',
        alt: 'A second version of the knight, exported again with the all-round setting',
      },
      review: {
        title: 'Review',
        detail:
          'A local vision model marks pictures and 3D models on request. It checks 3D models from six views and points out defects.',
        caption: 'review · six views · mark out of 100',
        alt: 'The review of the knight model: a mark out of 100, five criteria and the six views',
      },
      assemble: {
        title: 'Assemble',
        tag: 'parts & atlas',
        detail:
          'Make a character’s parts separately, place them in the editor and merge them into one model with a shared texture.',
        caption: 'assembly · 3 parts → 1 GLB · 1 atlas',
        alt: 'The knight picture with the hair, head and body pieces drawn from it',
      },
      rig: {
        title: 'Rig',
        detail:
          'A skeleton and skin weights in under a minute on an RTX 5090 with the game preset. Export as GLB or FBX for your engine or for Blender.',
        caption: 'rig · skeleton + skin weights',
        alt: 'The rigged knight with its skeleton of 52 bones visible in the viewer',
      },
      animate: {
        title: 'Animate',
        detail:
          'Say what it should do, “walks forward then waves”, and play the clip in the viewer. A clip takes about half a minute on an RTX 5090.',
        caption: 'animation · “walks, then waves”',
        alt: 'The knight walking, with the list of clips and the playback controls',
      },
    },
  },
  features: {
    eyebrow: 'Made for creators',
    title: 'A studio,',
    accent: 'all yours',
    lead: 'One viewer in the centre, a tab per stage, and a library that remembers everything you made.',
    viewer: {
      title: 'Look at it any way you like',
      detail:
        'Textured, Colour, Clay or Wireframe. Inspect the model in the viewer before you export it.',
      modes: {
        textured: { title: 'Textured', alt: 'The knight in Textured mode' },
        clay: { title: 'Clay', alt: 'The knight in Clay mode' },
        colour: { title: 'Colour', alt: 'The knight in Colour mode, without lighting effects' },
      },
    },
    input: {
      title: 'Text or image in',
      detail: 'Start from words, a sketch or a photo in PNG, JPEG or WebP.',
      prompts: [
        'a young knight in plate armour, red hair',
        'a ceramic teapot, glazed midnight blue',
        'a small mossy golem, friendly, game asset',
        'a sci-fi crate with worn yellow paint',
      ],
    },
    exports: {
      title: 'Exports that fit your tool',
      detail:
        'Presets for all-round use, games and rigging, or any face count from 2,000 to 4 million.',
      allRound: 'All-round · 500k · 4K PBR',
      game: 'Game · 60k · 2K',
    },
    quality: {
      title: 'Quality, judged locally',
      detail:
        'A local vision model reviews what you ask it to and points out defects. Draw up to four pictures of a prompt and keep the best.',
    },
    advanced: {
      title: 'Fine control, when you want it',
      detail:
        'Pick a preset to get started. Open Advanced for texture size, smoothing, sharpness, geometry steps and guidance.',
    },
    library: {
      title: 'A library that remembers',
      detail:
        'Find pictures, models, versions and clips, with the settings that made them. Search, filter and reuse your image settings in one click.',
      alt: 'The library of creations with its thumbnail grid and filters',
    },
    characters: {
      title: 'Characters that move',
      detail:
        'Rig a creature, then direct it in plain words. The clip plays in the viewer and exports with the model.',
      alt: 'The knight playing a clip in the 3D viewer',
    },
  },
  budget: {
    eyebrow: 'Small budgets welcome',
    title: 'Built to scale down',
    accent: 'to your GPU',
    lead: 'Glaise reads your card, plans what fits and makes the models take turns. A smaller card can run most of the chain one model at a time.',
    evidence:
      'Measured on one RTX 5090. Smaller cards were emulated with a PyTorch VRAM budget for pictures and 3D only. No real 8, 12 or 16 GB card has run it yet. 3D needs about 37 GB of system RAM.',
    detection: {
      title: 'Your memory, detected',
      detail: 'Glaise reads the budget from your machine. You can set your own cap.',
    },
    lighter: {
      title: 'Lighter image models',
      detail:
        'Choose a lighter version of the image model for a small card. You choose the model for each role.',
    },
    turns: {
      title: 'Models that take turns',
      detail: 'Glaise parks, unloads and reloads models as needed to make room for each stage.',
    },
    heading: 'Emulated on the reference machine',
    label: 'VRAM in gigabytes',
    unit: 'GB',
    card: '{vram} GB card',
    reference: 'the reference machine',
    needs: 'needs',
    jobs: {
      picture: 'Picture, 1024 × 1024',
      model: '3D model, up to 1024',
      detailedModel: '3D model, 1536',
      rig: 'Rig: skeleton and skin weights',
      animation: 'Animation from a sentence',
      judge: 'Local quality judge',
      chain: 'Whole chain, models taking turns',
    },
    notes: {
      imageLayers: '{value} s, layers take turns',
      image: '{value} s',
      peak: '{value} GB peak',
      uncapped: 'about {value} GB, not run under a budget',
      judge: '{value}B vision model',
      chain: 'with {value} GB RAM',
    },
  },
  comfort: {
    eyebrow: 'Quality of life',
    title: 'The small things,',
    accent: 'done right',
    downloads: {
      title: 'Models on demand',
      detail:
        'Glaise fetches models as you need them. The Models window shows their size and lets you manage their files.',
    },
    chain: {
      title: 'One request, four stages',
      detail: 'Ask for a picture, its model, its rig and the five usual clips in one go.',
    },
    gauges: {
      title: 'Live VRAM and RAM gauges',
      detail: 'See what each model holds, park one or free memory, all from the header.',
    },
    remote: {
      title: 'The studio on your home network',
      detail:
        'Use it from another device on your home network, behind an access token. Beyond a network you trust, add a VPN or TLS.',
    },
    versions: {
      title: 'Versions side by side',
      detail: 'Make a new version alongside the original. Compare them and keep the best.',
    },
    colours: {
      title: 'Your colours',
      detail: 'Pick a palette or make your own. The whole studio and its logo follow it.',
    },
    language: {
      title: 'In your language',
      detail: 'English and French today. Adding a language takes one file and one line.',
    },
    upgrades: {
      title: 'Keep your library on upgrade',
      detail:
        'Pull the new images and start again. Your creations stay in place, and Glaise copies the library database before migrating it.',
    },
  },
  licences: {
    eyebrow: 'Clear licences',
    title: 'Know what you',
    accent: 'can ship',
    lead: 'Every model has its own licence. Glaise tracks the models that went into your creation and tells you what you can use the result for.',
    card: 'Identity card',
    creation: 'knight · version 1',
    image: 'Image',
    model: '3D model',
    rig: 'Rig',
    animation: 'Animation',
    dino: 'MIT + DINOv3 licence',
    conditions: 'conditions',
    nonCommercial: 'non-commercial',
    verdict: 'Model: commercial use under conditions (DINOv3)',
    clip: 'The animation clip cannot be used commercially.',
    identity: {
      title: 'An identity card per result.',
      detail: 'See its model, its licence and what the strictest model in its lineage allows.',
    },
    consent: {
      title: 'Nothing restricted by surprise.',
      detail: 'A non-commercial model downloads only after you agree.',
    },
    project: { title: 'Glaise itself is Apache-2.0.', detail: '' },
  },
  install: {
    eyebrow: 'Get started',
    title: 'Up and running',
    accent: 'with Docker',
    lead: 'Try the demo, or use real workers with an NVIDIA GPU. Then open the studio in your browser.',
    release:
      'These commands use the published images. You can also build them from the sources.',
    source: 'Building from the sources',
    token:
      'The default 3D model needs a free Hugging Face read token and access to DINOv3, which is gated.',
    gpu: 'NVIDIA RTX 30, 40, 50 (tested on an RTX 5090)',
    ram: '64 GB RAM comfortable',
    storage: '~44 GB of models for the default chain',
    platform: 'Linux · WSL 2 untested · no macOS',
    desktop: 'Without Docker on Linux: each release also carries an archive and a desktop AppImage.',
    demo: 'Demo',
    real: 'Real workers',
    demoComment: 'the demo: the real interface with simulated results, no GPU needed',
    realComment: 'NVIDIA GPU, Linux, the NVIDIA Container Toolkit',
    open: 'open',
    terminal: 'terminal',
    copy: 'Copy',
    copied: 'Copied',
    copyFailed: 'Select and copy',
  },
  final: {
    title: 'Your ideas,',
    accent: 'in clay',
    lead: 'Glaise is free, open source and yours to run. Star it, try it, make something.',
    github: 'Star on GitHub',
    docs: 'Read the docs',
  },
  footer: {
    label: 'More links',
    docs: 'Documentation',
    roadmap: 'Roadmap',
    hardware: 'Hardware',
    licence: 'Apache-2.0 · models under their own licences',
  },
};

export type LandingText = typeof en;
