import { Material, Mesh, SkinnedMesh, Texture, type Object3D } from 'three';

/** Free GPU resources once even when several meshes share them. Keep decoded pixels for the cache. */
export function disposeObject(
  root: Object3D,
  discardImageData: boolean,
  preserve = new Set<Material>()
): void {
  const resources = new Set<{ dispose(): void }>();
  const images = new Set<ImageBitmap>();
  const keptTextures = new Set<Texture>();
  for (const material of preserve) {
    for (const value of Object.values(material))
      if (value instanceof Texture) keptTextures.add(value);
  }
  root.traverse((object) => {
    if (!(object instanceof Mesh)) return;
    resources.add(object.geometry);
    if (object instanceof SkinnedMesh) resources.add(object.skeleton);
    const materials = Array.isArray(object.material) ? object.material : [object.material];
    for (const material of materials) {
      if (preserve.has(material)) continue;
      resources.add(material);
      for (const value of Object.values(material)) {
        if (!(value instanceof Texture) || keptTextures.has(value)) continue;
        resources.add(value);
        if (
          discardImageData &&
          typeof ImageBitmap !== 'undefined' &&
          value.image instanceof ImageBitmap
        ) {
          images.add(value.image);
        }
      }
    }
  });
  for (const resource of resources) resource.dispose();
  for (const image of images) image.close();
}
