import { describe, expect, it } from 'vitest';
import {
  FACT_LABELS,
  eyesSmoothed,
  factText,
  reprojectionAccepted,
  shapeCleaningFacts,
  shapeSettingFacts,
  shownFacts
} from './facts';

describe('shownFacts', () => {
  it('leaves out the paths a job started from and keeps the order', () => {
    const metadata = {
      seed: 7,
      source_image: 'jobs/a/image.png',
      face_count: 10,
      source_latent: 'x',
      source_model: 'jobs/m/model.glb',
      source_rig: 'jobs/r/rig.glb'
    };
    expect(shownFacts(metadata).map(([key]) => key)).toEqual(['seed', 'face_count']);
  });

  it('is empty without metadata', () => {
    expect(shownFacts(undefined)).toEqual([]);
  });
});

describe('factText', () => {
  it('separates the thousands of a count, in the language of the interface', () => {
    expect(factText('face_count', 499998, 'en')).toBe('499,998');
    expect(factText('raw_face_count', 1234567, 'fr')).toMatch(/^1\s234\s567$/);
    expect(factText('hidden_face_count', 1234, 'en')).toBe('1,234');
    expect(factText('open_edge_count', 1234, 'fr')).toMatch(/^1\s234$/);
    expect(factText('texture_size', 1024, 'en')).toBe('1,024');
    expect(factText('sharpness', 0.35, 'fr')).toBe('0,35');
  });

  it('never separates a seed', () => {
    expect(factText('seed', 3887959146, 'en')).toBe('3887959146');
  });

  it('shows a coverage as a percentage', () => {
    expect(factText('uv_coverage', 0.558, 'en')).toBe('56%');
    expect(factText('loose_pieces', 0.0015, 'en')).toBe('0.15%');
    expect(factText('loose_pieces', 0.0015, 'fr')).toMatch(/^0,15\s%$/);
  });

  it('shows the length of a clip in seconds', () => {
    expect(factText('duration_s', 2, 'en')).toBe('2 s');
    expect(factText('duration_s', 2.54, 'en')).toBe('2.5 s');
  });

  it('shows anything else as it came', () => {
    expect(factText('preset', 'game', 'en')).toBe('game');
    expect(factText('face_count', 'many', 'en')).toBe('many');
    expect(factText('custom', { a: 1 }, 'en')).toBe('{"a":1}');
  });
});

describe('shapeSettingFacts', () => {
  const neutral = {
    preset: 'game',
    texture_size: 2048,
    smoothing: 0,
    sharpness: 0,
    crisp_metal: false,
    remove_hidden_walls: true,
    loose_pieces: 0.001,
    close_openings: false,
    rasteriser: 'glaise'
  };

  it('omits neutral settings and tolerates older results', () => {
    expect(shapeSettingFacts('shape.export', neutral, {})).toEqual([]);
    expect(shownFacts({ rasteriser: 'glaise' }, 'shape.export')).toEqual([]);
    expect(shapeSettingFacts('shape.generate', { preset: 'all_round' }, {})).toEqual([]);
    expect(shapeSettingFacts('shape.export', undefined, {})).toEqual([]);
  });

  it('shows the texture size when it was explicitly set or differs from the preset', () => {
    expect(shapeSettingFacts('shape.export', neutral, { texture_size: 2048 })).toEqual([
      ['texture_size', 2048]
    ]);
    expect(shapeSettingFacts('shape.generate', { ...neutral, texture_size: 1024 }, {})).toEqual([
      ['texture_size', 1024]
    ]);
    expect(shapeSettingFacts('shape.export', { texture_size: 2048 }, { preset: 'game' })).toEqual(
      []
    );
  });

  it('lists modified settings on the identity card and keeps other facts', () => {
    const metadata = {
      ...neutral,
      face_count: 60000,
      smoothing: 8,
      sharpness: 0.25,
      crisp_metal: true,
      remove_hidden_walls: false,
      loose_pieces: 0,
      close_openings: true,
      rasteriser: 'nvdiffrast'
    };
    expect(shapeSettingFacts('shape.export', metadata, {})).toEqual([
      ['smoothing', 8],
      ['sharpness', 0.25],
      ['crisp_metal', true],
      ['remove_hidden_walls', true],
      ['loose_pieces', 0],
      ['close_openings', true],
      ['rasteriser', 'nvdiffrast']
    ]);
    // Asked for, the closing that left open edges says no.
    expect(
      shapeSettingFacts('shape.export', { ...metadata, open_edge_count: 12 }, {})
    ).toContainEqual(['close_openings', false]);
    expect(shownFacts(metadata, 'shape.export')).toEqual([
      ['preset', 'game'],
      ['face_count', 60000]
    ]);
    expect(shapeSettingFacts('assembly.merge', metadata, {})).toEqual([]);
    expect(shownFacts({ texture_size: 2048 }, 'assembly.merge')).toEqual([['texture_size', 2048]]);
  });
});

// What the workers of this repository record with a result, task by task (values shortened).
const REPORTED: Record<string, Record<string, unknown>> = {
  'shape.generate': {
    seed: 7,
    resolution: 1024,
    preset: 'all_round',
    source_image: 'jobs/a/image.png',
    engine: 'pixal3d',
    camera: { camera_angle_x: 0.69, distance: 1.4, mesh_scale: 1 },
    raw_face_count: 1_200_000,
    requested_face_count: 500_000,
    decimation_silhouette_iou: 0.98,
    reprojection: { accepted: true, iou: 0.93, coverage: 0.41, mirrored: false },
    uv_coverage: 0.56,
    texture_size: 4096,
    smoothing: 0,
    sharpness: 0,
    crisp_metal: false,
    face_count: 499_998,
    vertex_count: 250_100,
    yaw_degrees: 12.5,
    remove_hidden_walls: true,
    loose_pieces: 0.001,
    close_openings: false,
    hidden_face_count: 700_000,
    open_edge_count: 84,
    closing_face_count: 0,
    rasteriser: 'glaise'
  },
  'assembly.place': { pieces: 4, method: 'head', seconds: 3.1 },
  'assembly.merge': {
    faces: 53_698,
    vertices: 48_104,
    pieces: 4,
    atlas: 2048,
    bands: [1024, 512, 512],
    seconds: 7.2
  },
  'image.generate': { seed: 7, steps: 4, width: 1024, height: 1024 },
  'image.review': { review: { mark: 7, verdict: 'keep', notes: ['clean'] } },
  'rig.generate': {
    bone_count: 52,
    tries: 3,
    scores: [0.7, 0.8, null],
    smoothing_passes: 2,
    seed: 7,
    measures: { spread: 0.2 }
  },
  'animation.generate': {
    duration_s: 2.5,
    loop: true,
    tries: 2,
    scores: [0.6, 0.9],
    seed: 7,
    measures: { foot_slide: 0.01 },
    retouches: { ground: true },
    bones_merged: 12
  }
};

describe('the facts the workers report', () => {
  it('each have words in the catalogues, or are left out of the card', () => {
    for (const [task, metadata] of Object.entries(REPORTED)) {
      const unlabelled = shownFacts(metadata, task)
        .map(([key]) => key)
        .filter((key) => !(key in FACT_LABELS));
      expect(unlabelled, task).toEqual([]);
    }
  });

  it('show a turn in degrees and the counts of an assembly with separators', () => {
    expect(factText('yaw_degrees', 12.5, 'en')).toBe('12.5°');
    expect(factText('faces', 53698, 'en')).toBe('53,698');
    expect(factText('atlas', 2048, 'en')).toBe('2,048');
  });

  it('say whether the picture was projected onto the texture', () => {
    expect(reprojectionAccepted({ accepted: true, iou: 0.9 })).toBe(true);
    expect(reprojectionAccepted({ accepted: false, skipped: 'turned_off' })).toBe(false);
    expect(reprojectionAccepted('odd')).toBeUndefined();
  });

  it('say whether the eyelids of a redrawn head were smoothed', () => {
    expect(eyesSmoothed({ smoothed: true, eyes: 2, passes: 42 })).toBe(true);
    expect(eyesSmoothed({ smoothed: false, skipped: 'no_face' })).toBe(false);
    expect(eyesSmoothed(3)).toBeUndefined();
  });
});

describe('shapeCleaningFacts', () => {
  it('shows reported counts, including zero open edges', () => {
    const metadata = {
      face_count: 60000,
      hidden_face_count: 90000,
      open_edge_count: 0,
      closing_face_count: 84
    };
    expect(shapeCleaningFacts('shape.export', metadata)).toEqual([
      ['hidden_face_count', 90000],
      ['open_edge_count', 0]
    ]);
    expect(shapeCleaningFacts('shape.generate', { open_edge_count: 84 })).toEqual([
      ['open_edge_count', 84]
    ]);
    expect(shapeCleaningFacts('shape.generate', {})).toEqual([]);
    expect(shapeCleaningFacts('assembly.merge', metadata)).toEqual([]);
    expect(shownFacts(metadata, 'shape.export')).toEqual([['face_count', 60000]]);
    expect(factText('open_edge_count', 0, 'en')).toBe('0');
  });
});

describe('the facts of a repaint', () => {
  const metadata = {
    seed: 5,
    source_model: 'jobs/m/model.glb',
    source_picture: 'jobs/p/image.png',
    materials: true,
    azimuth_degrees: 12.5,
    picture_iou: 0.934,
    coverage: 0.97,
    texture_size: 2048,
    face_count: 60000,
    reprojection: { accepted: true }
  };

  it('leaves out the paths and keeps the rest, each with a word', () => {
    const keys = shownFacts(metadata, 'shape.repaint').map(([key]) => key);
    expect(keys).toEqual([
      'seed',
      'materials',
      'azimuth_degrees',
      'picture_iou',
      'coverage',
      'texture_size',
      'face_count',
      'reprojection'
    ]);
    for (const key of keys) expect(FACT_LABELS[key], key).toBeDefined();
  });

  it('shows the shares as percentages and the angle in degrees', () => {
    expect(factText('coverage', 0.97, 'en')).toBe('97%');
    expect(factText('picture_iou', 0.934, 'en')).toBe('93%');
    expect(factText('azimuth_degrees', 12.5, 'en')).toMatch(/^12\.5\s?°$/);
    expect(factText('texture_size', 2048, 'en')).toBe('2,048');
  });
});
