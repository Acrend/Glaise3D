import { describe, expect, it } from 'vitest';
import type { ModelDescriptor, TaskDescriptor, WorkerInfo } from '../api/types';
import {
  choiceParams,
  modelRole,
  roleDefaults,
  roleOptions,
  selectableChoiceField,
  selectedId,
  withStepChoices,
  workerModelChoice,
  workerTasks
} from './choices';

function model(id: string, role?: string): ModelDescriptor {
  return {
    id,
    title: id,
    role,
    licence: { name: id, commercial_use: 'allowed' },
    memory: { ram_mb: 0, vram_mb: 0 },
    parked_ram_mb: 0,
    download_mb: 1
  };
}

function worker(models: ModelDescriptor[], task: Partial<TaskDescriptor> = {}): WorkerInfo {
  return {
    name: 'image',
    reachable: true,
    manifest: {
      name: 'image',
      simulated: true,
      protocol: { major: 1, minor: 3 },
      models,
      tasks: [
        {
          name: 'image.generate',
          title: 'Image',
          lane: 'gpu',
          params_schema: {},
          starts_creation: true,
          ...task
        }
      ]
    }
  };
}

const several = worker([model('a'), model('b')], { model: 'a', models: ['a', 'b'] });

describe('model choices', () => {
  it('gives the chip of a worker the models of its main task', () => {
    const image = worker([model('a'), model('b'), model('edit')], {
      model: 'a',
      models: ['a', 'b']
    });
    image.manifest!.tasks.unshift({
      name: 'image.edit',
      title: 'Edit',
      lane: 'gpu',
      model: 'edit',
      params_schema: {},
      starts_creation: false
    });
    const choice = workerModelChoice(image);
    expect(choice?.task.name).toBe('image.generate');
    expect(choice?.field).toEqual({ role: 'image', ids: ['a', 'b'], defaultId: 'a' });
    expect(workerModelChoice({ name: 'assembly', reachable: true })).toBeUndefined();
  });

  it('falls back to the default when the saved model is not declared any more', () => {
    const [context] = workerTasks([several]);
    expect(choiceParams(context, { image: 'b' })).toEqual({ model: 'b' });
    expect(choiceParams(context, { image: 'gone' })).toEqual({ model: 'a' });
    expect(choiceParams(context, {})).toEqual({ model: 'a' });
  });

  it('leaves the parameters of a fixed-model task alone', () => {
    const [context] = workerTasks([worker([model('a')], { model: 'a' })]);
    expect(choiceParams(context, { image: 'a' })).toEqual({});
    expect(choiceParams(undefined, {})).toEqual({});
  });

  it('uses the schema of each secondary choice and omits the default rasteriser', () => {
    const shape = worker([model('a'), model('nvdiffrast')], {
      name: 'shape.generate',
      model: 'a',
      params_schema: {
        properties: {
          cutout: { enum: ['birefnet', 'rmbg-2.0'], default: 'birefnet' },
          rasteriser: { enum: ['glaise', 'nvdiffrast'], default: 'glaise' }
        }
      }
    });
    const contexts = workerTasks([shape]);
    const [context] = contexts;
    expect(choiceParams(context, { cutout: 'rmbg-2.0', rasteriser: 'nvdiffrast' })).toEqual({
      cutout: 'rmbg-2.0',
      rasteriser: 'nvdiffrast'
    });
    expect(choiceParams(context, { rasteriser: 'glaise' })).toEqual({ cutout: 'birefnet' });
    expect(roleDefaults(contexts)).toEqual({
      shape: 'a',
      cutout: 'birefnet',
      rasteriser: 'glaise'
    });
    expect(roleOptions(contexts).get('cutout')).toEqual(new Set(['birefnet', 'rmbg-2.0']));
    expect(roleOptions(contexts).get('rasteriser')).toEqual(new Set(['glaise', 'nvdiffrast']));
    expect(selectableChoiceField(context, 'cutout')?.ids).toEqual(['birefnet', 'rmbg-2.0']);
    expect(selectableChoiceField(context, 'rasteriser')?.ids).toEqual(['glaise', 'nvdiffrast']);
    expect(modelRole(shape, model('nvdiffrast'))).toBe('rasteriser');
  });

  it('hides the rasteriser select and ignores an unavailable choice on a single-option worker', () => {
    const [context] = workerTasks([
      worker([model('a'), model('glaise', 'rasteriser')], {
        name: 'shape.export',
        model: 'a',
        params_schema: { properties: { rasteriser: { enum: ['glaise'], default: 'glaise' } } }
      })
    ]);
    expect(selectableChoiceField(context, 'rasteriser')).toBeUndefined();
    expect(choiceParams(context, { rasteriser: 'nvdiffrast' })).toEqual({});
  });

  it('names the role of a model, falling back to the kind of its task', () => {
    expect(modelRole(several, model('a', 'picture'))).toBe('picture');
    expect(modelRole(several, model('a'))).toBe('image');
  });

  it('selects the saved id only when it is allowed', () => {
    const field = { role: 'image', ids: ['a', 'b'], defaultId: 'a' };
    expect(selectedId(field, { image: 'b' })).toBe('b');
    expect(selectedId(field, { image: 'z' })).toBe('a');
    expect(selectedId(field, { constructor: 'b' })).toBe('a');
  });

  it('puts the choices under the step params without overriding explicit ones', () => {
    const steps = withStepChoices(
      [
        {
          task: 'image.generate',
          param: 'p',
          role: 'image',
          params: { model: 'own' },
          then: [{ task: 'shape.generate', param: 'p', params: {}, role: 'shape' }]
        }
      ],
      (task) => (task === 'shape.generate' ? { model: 's' } : { model: 'a', seed: 1 })
    );
    expect(steps[0]?.params).toEqual({ model: 'own', seed: 1 });
    expect(steps[0]?.then?.[0]?.params).toEqual({ model: 's' });
  });
});
