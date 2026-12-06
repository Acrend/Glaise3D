import { fileUrl } from '../api/client';
import type { Job } from '../api/types';
import { usualClip } from '../jobs/chain';
import { animationOf, jobFileName, jobPrompt, modelOf } from '../jobs/inspect';
import { animationDraftOf } from '../jobs/params';
import { mergeClips } from './glb';
import { fileSlug } from './mesh';

export function creationName(picture?: Job): string {
  if (!picture) return fileSlug('');
  return fileSlug(jobPrompt(picture) ?? jobFileName(picture)?.replace(/\.[^.]+$/, '') ?? '');
}

export function clipName(clip: Job): string {
  const { prompt } = animationDraftOf(clip.params);
  return usualClip(prompt)?.key ?? fileSlug(prompt, 'clip');
}

export async function fetchFile(path: string): Promise<ArrayBuffer> {
  const response = await fetch(fileUrl(path));
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.arrayBuffer();
}

export function downloadFile(bytes: Uint8Array, name: string, type: string): void {
  const blob = new Blob([new Uint8Array(bytes)], { type });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  // Give the browser time to consume the URL after dispatching the click.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function downloadClips(clips: Job[], picture?: Job): Promise<void> {
  const files = await Promise.all(
    clips.map(async (clip) => {
      const file = animationOf(clip);
      if (!file) throw new Error('Missing clip file');
      return { bytes: new Uint8Array(await fetchFile(file.path)), name: clipName(clip) };
    })
  );
  downloadFile(mergeClips(files), `${creationName(picture)}-clips.glb`, 'model/gltf-binary');
}

export function exportName(model: Job, picture?: Job): string {
  const preset =
    model.result?.metadata.preset ?? (model.params as { preset?: unknown } | null)?.preset;
  return `${creationName(picture)}-${fileSlug(typeof preset === 'string' ? preset : 'all_round')}`;
}

export async function fetchModel(model: Job): Promise<ArrayBuffer> {
  const file = modelOf(model);
  if (!file) throw new Error('Missing model file');
  return fetchFile(file.path);
}
